"""アプリのロール ai200dev で接続し、文書の塊を入れる表を作って、行を入れて読む。

  python schema.py create              表 chunks と、分類・更新日時のインデックスを作る
  python schema.py load                文書の塊（../data/chunks.json）を入れる（埋め込みはまだ入れない）
  python schema.py find <分類>         ある分類の塊を、新しい順に読む

環境変数: PGHOST（サーバーの名前）
接続は Microsoft Entra ID。ユーザー名は ai200dev、パスワードには Entra ID のトークンが入る。
"""
import json
import os
import sys
from pathlib import Path

from azure.identity import DefaultAzureCredential
from azure_postgresql_auth.psycopg3 import EntraConnection

DATA = Path(__file__).resolve().parent.parent / "data" / "chunks.json"


def connect():
    return EntraConnection.connect(
        host=os.environ["PGHOST"], dbname="docsdb", user="ai200dev", sslmode="require",
        credential=DefaultAzureCredential(), autocommit=True,
    )


def create():
    with connect() as conn:
        conn.execute("""
            CREATE TABLE chunks (
                id         bigserial PRIMARY KEY,
                title      text NOT NULL,
                category   text NOT NULL,
                updated_at date NOT NULL,
                body       text NOT NULL,
                embedding  vector(1536)
            )""")
        conn.execute("CREATE INDEX chunks_category_updated ON chunks (category, updated_at)")
        print("表 chunks の列:")
        for name, dtype in conn.execute(
            "SELECT attname, format_type(atttypid, atttypmod) FROM pg_attribute "
            "WHERE attrelid = 'chunks'::regclass AND attnum > 0 AND NOT attisdropped ORDER BY attnum"):
            print(f"  {name:<11} {dtype}")
        print("インデックス:")
        for (definition,) in conn.execute("SELECT indexdef FROM pg_indexes WHERE tablename = 'chunks' ORDER BY indexname"):
            print(f"  {definition}")


def load():
    chunks = json.loads(DATA.read_text(encoding="utf-8"))
    with connect() as conn:
        with conn.cursor() as cur:
            cur.executemany(
                "INSERT INTO chunks (title, category, updated_at, body) VALUES (%s, %s, %s, %s)",
                [(c["title"], c["category"], c["updated_at"], c["body"]) for c in chunks],
            )
        count = conn.execute("SELECT count(*) FROM chunks").fetchone()[0]
        print(f"{len(chunks)} 件を入れました（表の行数 {count}）")


def find(category):
    with connect() as conn:
        rows = conn.execute(
            "SELECT title, updated_at FROM chunks WHERE category = %s ORDER BY updated_at DESC",
            (category,),
        ).fetchall()
    for title, updated_at in rows:
        print(f"{updated_at}  {title}")
    print(f"{len(rows)} 件")


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "find":
        find(sys.argv[2])
    else:
        {"create": create, "load": load}[command]()
