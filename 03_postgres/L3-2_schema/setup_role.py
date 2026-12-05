"""Entra 管理者として接続し、アプリが使うロールと拡張を用意する。

  python setup_role.py role         ロール ai200dev を作り、docsdb の public スキーマに表を作る権限を付ける
  python setup_role.py extension    docsdb で拡張 vector を有効にする（CREATE EXTENSION）

環境変数: PGHOST（サーバーの名前）、MY_OBJECT_ID（自分の Entra ID のオブジェクト ID）
ユーザー名は渡さない。azure-postgresql-auth がトークンから読み、パスワードにはトークンを入れる。
"""
import os
import sys

from azure.identity import DefaultAzureCredential
from azure_postgresql_auth.psycopg3 import EntraConnection

APP_ROLE = "ai200dev"
credential = DefaultAzureCredential()


def connect_as_admin(dbname):
    return EntraConnection.connect(
        host=os.environ["PGHOST"], dbname=dbname, sslmode="require",
        credential=credential, autocommit=True,
    )


def role():
    with connect_as_admin("postgres") as conn:
        row = conn.execute(
            "SELECT * FROM pgaadauth_create_principal_with_oid(%s, %s, 'user', false, false)",
            (APP_ROLE, os.environ["MY_OBJECT_ID"]),
        ).fetchone()
        print(row[0])
    with connect_as_admin("docsdb") as conn:
        conn.execute(f"GRANT USAGE, CREATE ON SCHEMA public TO {APP_ROLE}")
        print(f"docsdb の public スキーマで、{APP_ROLE} が表を作れるようにしました")


def extension():
    with connect_as_admin("docsdb") as conn:
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        version = conn.execute("SELECT extversion FROM pg_extension WHERE extname = 'vector'").fetchone()[0]
        print(f"拡張 vector を有効にしました（バージョン {version}）")


if __name__ == "__main__":
    {"role": role, "extension": extension}[sys.argv[1]]()
