"""L4-2 Azure Managed Redis で、キャッシュ・有効期限・無効化を試す。

FAQ の正本（データベースの代わり）は ../data/faq.json。読むたびに 1 秒待たせて、遅いデータベースに見立てる。
キャッシュは Azure Managed Redis。キーは faq:<id>、値は JSON、有効期限（TTL）つきで入れる（cache-aside）。

使い方:
  python cache.py get <id>                 キャッシュを先に見る。無ければ正本から読んで、TTL つきで入れる
  python cache.py ttl <id>                 キーの残りの有効期限（秒）を見る
  python cache.py update <id> <答え>       正本を書き換え、キャッシュのキーを消す（無効化）
  python cache.py update <id> <答え> --keep  正本だけ書き換え、キャッシュは残す（古い値が返るのを見る）
  python cache.py reset                    正本を元に戻し、faq: のキーをすべて消す
環境変数: REDIS_HOST（ホスト名）。ポートは 10000、TLS で接続する。
"""
import json
import os
import shutil
import sys
import time
from pathlib import Path

import redis
from redis_entraid.cred_provider import create_from_default_azure_credential

TTL = 60  # 秒
DATA = Path(__file__).resolve().parent.parent / "data"
SOURCE = DATA / "faq.json"           # 配った正本（書き換えない）
DB = Path(__file__).resolve().parent / "faq-db.json"   # 書き換える正本の写し


def connect():
    # Entra ID のトークンで接続する。トークンの取得と更新は credential_provider が行う
    credential_provider = create_from_default_azure_credential(("https://redis.azure.com/.default",))
    return redis.Redis(host=os.environ["REDIS_HOST"], port=10000, ssl=True,
                       decode_responses=True, credential_provider=credential_provider)


def read_db(faq_id):
    """遅いデータベースに見立てて、1 秒待ってから正本を読む。"""
    if not DB.exists():
        shutil.copy(SOURCE, DB)
    time.sleep(1)
    for item in json.loads(DB.read_text(encoding="utf-8")):
        if item["id"] == faq_id:
            return item
    return None


def write_db(faq_id, answer):
    if not DB.exists():
        shutil.copy(SOURCE, DB)
    items = json.loads(DB.read_text(encoding="utf-8"))
    for item in items:
        if item["id"] == faq_id:
            item["answer"] = answer
    DB.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def get(r, faq_id):
    key = f"faq:{faq_id}"
    r.ping()                                   # 接続とトークンの取得を先に済ませ、時間に入れない
    start = time.perf_counter()
    cached = r.get(key)                        # 1. まずキャッシュを見る
    if cached is not None:
        item, where = json.loads(cached), "キャッシュ（HIT）"
    else:
        item = read_db(faq_id)                 # 2. 無ければ正本から読む
        if item is None:
            print(f"{faq_id} はありません")
            return
        r.set(key, json.dumps(item, ensure_ascii=False), ex=TTL)   # 3. TTL つきで入れる
        where = "正本（MISS）"
    ms = (time.perf_counter() - start) * 1000
    print(f"{where} {ms:.0f} ms")
    print(f"  Q: {item['question']}")
    print(f"  A: {item['answer']}")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    r = connect()
    if cmd == "get":
        get(r, sys.argv[2])
    elif cmd == "ttl":
        print(f"faq:{sys.argv[2]} の残り: {r.ttl(f'faq:{sys.argv[2]}')} 秒（-2 はキーが無い）")
    elif cmd == "update":
        faq_id, answer = sys.argv[2], sys.argv[3]
        write_db(faq_id, answer)               # 1. 正本を書き換える
        print(f"正本の {faq_id} を書き換えました")
        if "--keep" not in sys.argv:
            n = r.delete(f"faq:{faq_id}")      # 2. 書けたら、キャッシュのキーを消す（無効化）
            print(f"キャッシュのキー faq:{faq_id} を消しました（{n} 件）")
    elif cmd == "reset":
        if DB.exists():
            DB.unlink()
        keys = list(r.scan_iter("faq:*"))
        n = r.delete(*keys) if keys else 0
        print(f"正本を元に戻し、キャッシュのキーを {n} 件消しました")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
