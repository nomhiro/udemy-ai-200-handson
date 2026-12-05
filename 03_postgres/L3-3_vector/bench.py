"""乱数のベクトルを入れた表 bench で、インデックスの有無による実行計画と時間の違いを見る。

  python bench.py load <行数>        表 bench を作り直し、1536 次元の乱数のベクトルを入れる
  python bench.py plan [cosine|l2]   近い順に5件を探すクエリの実行計画を出す（既定 cosine）
  python bench.py index              コサイン距離（vector_cosine_ops）の HNSW インデックスを作る
  python bench.py drop               表 bench を消す

環境変数: PGHOST（サーバーの名前）
"""
import os
import sys
import time

from azure.identity import DefaultAzureCredential
from azure_postgresql_auth.psycopg3 import EntraConnection

OPERATORS = {"cosine": "<=>", "l2": "<->"}


def connect():
    return EntraConnection.connect(
        host=os.environ["PGHOST"], dbname="docsdb", user="ai200dev", sslmode="require",
        credential=DefaultAzureCredential(), autocommit=True,
    )


def load(rows):
    with connect() as conn:
        conn.execute("DROP TABLE IF EXISTS bench")
        conn.execute("CREATE TABLE bench (id bigserial PRIMARY KEY, embedding vector(1536))")
        start = time.time()
        conn.execute(
            "INSERT INTO bench (embedding) "
            "SELECT (SELECT array_agg(random())::vector(1536) FROM generate_series(1, 1536) WHERE g > 0) "
            "FROM generate_series(1, %s) AS g",
            (rows,),
        )
        conn.execute("ANALYZE bench")
        print(f"{rows} 行を入れました（{time.time() - start:.1f} 秒）")


def plan(op):
    query = (
        f"SELECT id FROM bench "
        f"ORDER BY embedding {OPERATORS[op]} (SELECT embedding FROM bench WHERE id = 1) LIMIT 5"
    )
    with connect() as conn:
        lines = [row[0] for row in conn.execute("EXPLAIN ANALYZE " + query)]
    print(f"演算子 {OPERATORS[op]} の実行計画:")
    for line in lines:
        text = line.strip().removeprefix("->").strip().split("  (cost")[0]
        if ("Scan" in text and "bench_pkey" not in text) or text.startswith("Execution Time"):
            print("  " + text)


def index():
    with connect() as conn:
        start = time.time()
        conn.execute("CREATE INDEX bench_embedding_idx ON bench USING hnsw (embedding vector_cosine_ops)")
        print(f"HNSW のインデックスを作りました（{time.time() - start:.1f} 秒）")


def drop():
    with connect() as conn:
        conn.execute("DROP TABLE IF EXISTS bench")
        print("表 bench を消しました")


if __name__ == "__main__":
    command = sys.argv[1]
    if command == "load":
        load(int(sys.argv[2]))
    elif command == "plan":
        plan(sys.argv[2] if len(sys.argv) > 2 else "cosine")
    elif command == "index":
        index()
    else:
        drop()
