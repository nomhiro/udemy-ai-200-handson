"""L2-6 変更フィードで新しいメッセージを受け取り、埋め込みを付けて messages-vec に書く。

使い方:
  python feed.py watch                       messages の変更フィードを読み続ける（Ctrl+C で止める）
  python feed.py add <id> <userId> "<本文>"   messages に新しいメッセージを1件書く（別のターミナルで）
  python feed.py reset                       チェックポイント（checkpoint.txt）を消す

しくみ:
  - Python の SDK には変更フィード プロセッサが無いので、プル モデル（query_items_change_feed）で読む
  - どこまで読んだかは、継続トークンを checkpoint.txt に自分で保存する（プロセッサならリース コンテナーが持つ）
  - 受け取ったメッセージは、埋め込みを付けて別のコンテナー messages-vec に書く。
    同じ messages に書き戻すと、その書き込みがまた変更フィードに流れるため

環境変数:
  COSMOS_ENDPOINT    Cosmos DB のアカウントの接続先
  AOAI_ENDPOINT      Azure OpenAI の接続先（末尾は /openai/v1/）
  AOAI_DEPLOYMENT    埋め込みモデルのデプロイ名（既定 text-embedding-3-small）
"""
import os
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

from azure.cosmos import CosmosClient
from azure.identity import DefaultAzureCredential, get_bearer_token_provider

DATABASE = "chatdb"
CHECKPOINT = Path(__file__).resolve().parent / "checkpoint.txt"
POLL_SECONDS = 5

credential = DefaultAzureCredential()
client = CosmosClient(os.environ["COSMOS_ENDPOINT"], credential=credential)
database = client.get_database_client(DATABASE)
messages = database.get_container_client("messages")
vectors = database.get_container_client("messages-vec")


def embed(text):
    from openai import OpenAI   # add と reset では Azure OpenAI を使わないので、watch のときだけ読み込む

    openai = OpenAI(
        base_url=os.environ["AOAI_ENDPOINT"],
        api_key=get_bearer_token_provider(credential, "https://ai.azure.com/.default"),
    )
    deployment = os.environ.get("AOAI_DEPLOYMENT", "text-embedding-3-small")
    return openai.embeddings.create(model=deployment, input=text).data[0].embedding


def handle(item):
    """変更を1件処理する。同じ変更が2回届いても結果が同じになるよう、upsert で書く。"""
    doc = {k: item[k] for k in ("id", "userId", "role", "text", "createdAt") if k in item}
    doc["embedding"] = embed(doc["text"])
    vectors.upsert_item(doc)
    print(f"  受け取った: {doc['id']}  {doc['userId']}  {doc['text']}")


def watch():
    if CHECKPOINT.exists():
        token = CHECKPOINT.read_text(encoding="utf-8").strip()
        print("チェックポイントから再開します")
        kwargs = {"continuation": token}
    else:
        print("今から始めます（チェックポイントがありません）")
        kwargs = {"start_time": "Now"}
    while True:
        changes = messages.query_items_change_feed(**kwargs)
        count = 0
        for item in changes:
            handle(item)
            count += 1
        token = messages.client_connection.last_response_headers["etag"]
        CHECKPOINT.write_text(token, encoding="utf-8")   # 処理し終えてから、どこまで読んだかを保存する
        kwargs = {"continuation": token}
        now = datetime.now(timezone.utc).strftime("%H:%M:%S")
        print(f"{now}  {count} 件")
        time.sleep(POLL_SECONDS)


def add(item_id, user_id, text):
    item = {
        "id": item_id,
        "userId": user_id,
        "role": "user",
        "text": text,
        "createdAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
    }
    messages.upsert_item(item)
    print(f"書きました: {item_id}  {user_id}  {text}")


def reset():
    CHECKPOINT.unlink(missing_ok=True)
    print("チェックポイントを消しました")


if __name__ == "__main__":
    command, *args = sys.argv[1:] or [""]
    try:
        if command == "watch":
            watch()
        elif command == "add" and len(args) == 3:
            add(*args)
        elif command == "reset":
            reset()
        else:
            print(__doc__)
    except KeyboardInterrupt:
        print("止めました")
