"""会話の履歴を Cosmos DB for NoSQL に書いて、読む。

  python chat.py write                 メッセージ（../data/messages.json）を書く
  python chat.py history <userId>      あるユーザーの会話を、クエリで時刻順に読む
  python chat.py find <id> <userId>    1件を、クエリで読む（ポイント読み取りと RU を比べる）
  python chat.py get <id> <userId>     1件を、ID とパーティションキーで読む（ポイント読み取り）
  python chat.py create-container      SDK でコンテナーを作ってみる（失敗するのを確かめる）

接続先は環境変数 COSMOS_ENDPOINT。サインインは Microsoft Entra ID（キーは使わない）。
"""
import json
import os
import sys
from pathlib import Path

from azure.cosmos import CosmosClient, PartitionKey
from azure.cosmos.exceptions import CosmosHttpResponseError
from azure.identity import DefaultAzureCredential

DATABASE = "chatdb"
CONTAINER = "messages"

client = CosmosClient(os.environ["COSMOS_ENDPOINT"], credential=DefaultAzureCredential())
database = client.get_database_client(DATABASE)
container = database.get_container_client(CONTAINER)


def request_charge() -> str:
    """直前の操作でかかった RU（応答ヘッダー x-ms-request-charge）。"""
    return container.client_connection.last_response_headers["x-ms-request-charge"]


def write() -> None:
    messages = json.loads((Path(__file__).parent / "../data/messages.json").read_text(encoding="utf-8"))
    for m in messages:
        container.upsert_item(m)
        print(f"{m['id']}  {m['userId']}  {request_charge()} RU")


def history(user_id: str) -> None:
    rows = container.query_items(
        query="SELECT c.id, c.role, c.text FROM c WHERE c.userId = @userId ORDER BY c.createdAt",
        parameters=[{"name": "@userId", "value": user_id}],
        partition_key=user_id,
    )
    for r in rows:
        print(f"{r['id']}  {r['role']:9}  {r['text']}")
    print(f"クエリ: {request_charge()} RU")


def find(item_id: str, user_id: str) -> None:
    rows = container.query_items(
        query="SELECT c.id, c.role, c.text FROM c WHERE c.id = @id",
        parameters=[{"name": "@id", "value": item_id}],
        partition_key=user_id,
    )
    for r in rows:
        print(f"{r['id']}  {r['role']}  {r['text']}")
    print(f"クエリ: {request_charge()} RU")


def get(item_id: str, user_id: str) -> None:
    item = container.read_item(item=item_id, partition_key=user_id)
    print(f"{item['id']}  {item['role']}  {item['text']}")
    print(f"ポイント読み取り: {request_charge()} RU")


def create_container() -> None:
    try:
        database.create_container_if_not_exists(id="try-create", partition_key=PartitionKey(path="/userId"))
        print("作れました")
    except CosmosHttpResponseError as e:
        print(f"失敗: status {e.status_code}  substatus {e.sub_status}")


if __name__ == "__main__":
    command, *args = sys.argv[1:] or ["help"]
    commands = {"write": write, "history": history, "find": find, "get": get, "create-container": create_container}
    if command not in commands:
        print(__doc__)
        sys.exit(1)
    commands[command](*args)
