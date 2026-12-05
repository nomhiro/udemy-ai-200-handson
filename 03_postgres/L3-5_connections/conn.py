"""接続のしかたで、待ち時間と、同時に開ける接続の数がどう変わるかを見る。

  python conn.py single <回数>          1回ごとに接続を開いて閉じ、1回あたりの時間を出す
  python conn.py pool <回数>            接続プールの接続を使い回し、1回あたりの時間を出す
  python conn.py many <本数> [ポート]    同時に何本の接続を開けるかを試す（既定 5432。PgBouncer は 6432）

環境変数: PGHOST（サーバーの名前）
"""
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from azure.identity import DefaultAzureCredential
from azure_postgresql_auth.psycopg3 import EntraConnection
from psycopg_pool import ConnectionPool

credential = DefaultAzureCredential()
HOST = os.environ["PGHOST"]


def connect(port=5432, password=None):
    return EntraConnection.connect(
        host=HOST, port=port, dbname="docsdb", user="ai200dev", password=password, sslmode="require",
        credential=credential, connect_timeout=30,
    )


def report(label, times, elapsed):
    print(f"{label}: {times} 回で {elapsed:.1f} 秒（1回あたり {elapsed / times * 1000:.0f} ミリ秒）")


def single(times):
    start = time.time()
    for _ in range(times):
        with connect() as conn:
            conn.execute("SELECT 1").fetchone()
    report("毎回接続する", times, time.time() - start)


def pool(times):
    with ConnectionPool(
        f"host={HOST} dbname=docsdb sslmode=require",
        connection_class=EntraConnection, kwargs={"credential": credential, "user": "ai200dev"},
        min_size=1, max_size=5,
    ) as connection_pool:
        connection_pool.wait()
        start = time.time()
        for _ in range(times):
            with connection_pool.connection() as conn:
                conn.execute("SELECT 1").fetchone()
        elapsed = time.time() - start
    report("プールで使い回す", times, elapsed)


def many(count, port):
    # 同時に何十本も開くので、トークンは先に1回だけ取り、どの接続にも同じものを入れる
    # （接続ごとに取ると、Azure CLI が同時に何十回も動いて、トークンの取得が失敗する）
    token = credential.get_token("https://ossrdbms-aad.database.windows.net/.default").token

    def open_one(_):
        try:
            return connect(port, token), None
        except Exception as error:
            return None, str(error).split("FATAL:")[-1].strip()

    with ThreadPoolExecutor(max_workers=20) as executor:
        results = list(executor.map(open_one, range(count)))
    opened = [conn for conn, _ in results if conn]
    errors = sorted({error for _, error in results if error})
    print(f"ポート {port}: {count} 本のうち {len(opened)} 本を開けました")
    for error in errors:
        print(f"  エラー: {error}")
    if opened:
        server_side = opened[0].execute(
            "SELECT count(*) FROM pg_stat_activity WHERE usename = 'ai200dev'").fetchone()[0]
        print(f"  サーバー側の ai200dev の接続: {server_side} 本")
    for conn in opened:
        conn.close()


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "single":
        single(int(sys.argv[2]))
    elif command == "pool":
        pool(int(sys.argv[2]))
    else:
        many(int(sys.argv[2]), int(sys.argv[3]) if len(sys.argv) > 3 else 5432)
