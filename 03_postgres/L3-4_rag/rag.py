"""RAG の取得の部分。メタデータ（分類・更新日）で絞ってから、質問に意味の近い塊を取り出し、モデルに渡す文脈を組む。

  python rag.py "<質問>"                                    絞らずに、近い順に3件
  python rag.py "<質問>" --category <分類> --since <日付>     分類と更新日で絞ってから、近い順に3件

環境変数: PGHOST、AOAI_ENDPOINT、AOAI_DEPLOYMENT（既定 text-embedding-3-small）
"""
import argparse
import os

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


def retrieve(question, category=None, since=None, limit=3):
    vector = str(openai.embeddings.create(model=DEPLOYMENT, input=question).data[0].embedding)
    conditions, params = [], []
    if category:
        conditions.append("category = %s")
        params.append(category)
    if since:
        conditions.append("updated_at >= %s")
        params.append(since)
    where = "WHERE " + " AND ".join(conditions) if conditions else ""
    sql = (
        f"SELECT title, updated_at, body, embedding <=> %s AS distance "
        f"FROM chunks {where} ORDER BY distance LIMIT %s"
    )
    with connect() as conn:
        return conn.execute(sql, [vector, *params, limit]).fetchall()


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("question")
    parser.add_argument("--category")
    parser.add_argument("--since")
    args = parser.parse_args()

    rows = retrieve(args.question, args.category, args.since)
    print("取り出した塊:")
    for title, updated_at, _, distance in rows:
        print(f"  {distance:.3f}  {updated_at}  {title}")
    print("\nモデルに渡す文脈:")
    for number, (title, updated_at, body, _) in enumerate(rows, start=1):
        print(f"  [{number}] {title}（更新日 {updated_at}）{body}")


if __name__ == "__main__":
    main()
