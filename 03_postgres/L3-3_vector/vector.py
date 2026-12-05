"""文書の塊に埋め込みを入れて、質問に意味の近い塊を取り出す。

  python vector.py embed             埋め込みがまだ無い塊を、1件ずつ埋め込んで入れる（題名と本文をつないで埋め込む）
  python vector.py search "<質問>"   質問を埋め込み、コサイン距離の近い順に3件を出す

環境変数:
  PGHOST            サーバーの名前
  AOAI_ENDPOINT     Azure OpenAI の接続先（末尾は /openai/v1/）
  AOAI_DEPLOYMENT   埋め込みモデルのデプロイ名（既定 text-embedding-3-small）
"""
import os
import sys

from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from azure_postgresql_auth.psycopg3 import EntraConnection
from openai import OpenAI

credential = DefaultAzureCredential()
openai = OpenAI(
    base_url=os.environ["AOAI_ENDPOINT"],
    api_key=get_bearer_token_provider(credential, "https://ai.azure.com/.default"),
)
DEPLOYMENT = os.environ.get("AOAI_DEPLOYMENT", "text-embedding-3-small")


def connect():
    return EntraConnection.connect(
        host=os.environ["PGHOST"], dbname="docsdb", user="ai200dev", sslmode="require",
        credential=credential, autocommit=True,
    )


def embed_text(text):
    """テキストを埋め込み、pgvector が読める '[0.1,0.2,...]' の形の文字列にする。"""
    vector = openai.embeddings.create(model=DEPLOYMENT, input=text).data[0].embedding
    return str(vector)


def embed():
    with connect() as conn:
        rows = conn.execute("SELECT id, title, body FROM chunks WHERE embedding IS NULL ORDER BY id").fetchall()
        for chunk_id, title, body in rows:
            conn.execute("UPDATE chunks SET embedding = %s WHERE id = %s", (embed_text(f"{title}。{body}"), chunk_id))
            print(f"{chunk_id:>3}  {title}")
        dims = conn.execute("SELECT vector_dims(embedding) FROM chunks LIMIT 1").fetchone()[0]
        print(f"{len(rows)} 件に埋め込みを入れました（次元 {dims}）")


def search(question):
    with connect() as conn:
        rows = conn.execute(
            "SELECT title, updated_at, embedding <=> %s AS distance "
            "FROM chunks ORDER BY distance LIMIT 3",
            (embed_text(question),),
        ).fetchall()
    for title, updated_at, distance in rows:
        print(f"{distance:.3f}  {updated_at}  {title}")


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "search":
        search(sys.argv[2])
    else:
        embed()
