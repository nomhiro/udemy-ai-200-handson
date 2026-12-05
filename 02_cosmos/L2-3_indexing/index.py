"""インデックスポリシーを変える前と後で、書き込みとクエリの RU を測る。

  python index.py write              メッセージ8件（../data/messages.json）と、メタデータ付きの返答1件（reply-with-meta.json）を
                                     作り直して、1件ごとの書き込みの RU を出す
  python index.py sorted <userId>    役割と時刻の2つで並べて読む（複合インデックスが要るクエリ）
  python index.py clean              メタデータ付きの返答（m900）を消す（後片付け）

接続先は環境変数 COSMOS_ENDPOINT。サインインは Microsoft Entra ID（キーは使わない）。
インデックスポリシーの変更は、リソースを管理する側の操作なので Azure CLI で行う（README）。
"""
import json
import os
import sys
from pathlib import Path

from azure.cosmos import CosmosClient
from azure.cosmos.exceptions import CosmosHttpResponseError, CosmosResourceNotFoundError
from azure.identity import DefaultAzureCredential

DATABASE = "chatdb"
CONTAINER = "messages"
HERE = Path(__file__).resolve().parent

client = CosmosClient(os.environ["COSMOS_ENDPOINT"], credential=DefaultAzureCredential())
container = client.get_database_client(DATABASE).get_container_client(CONTAINER)


def request_charge() -> float:
    """直前の操作でかかった RU（応答ヘッダー x-ms-request-charge）。"""
    return float(container.client_connection.last_response_headers["x-ms-request-charge"])


def create_fresh(item: dict) -> float:
    """あれば消してから新しく作り、作成の RU を返す（置き換えではなく、新しく作る RU を測るため）。"""
    try:
        container.delete_item(item=item["id"], partition_key=item["userId"])
    except CosmosResourceNotFoundError:
        pass
    container.create_item(item)
    return request_charge()


def write() -> None:
    messages = json.loads((HERE.parent / "data" / "messages.json").read_text(encoding="utf-8"))
    total = 0.0
    for m in messages:
        ru = create_fresh(m)
        total += ru
        print(f"{m['id']}  {m['userId']}  {ru:.2f} RU")
    print(f"メッセージ {len(messages)} 件: 合計 {total:.2f} RU（1件あたり {total / len(messages):.2f} RU）")
    reply = json.loads((HERE / "reply-with-meta.json").read_text(encoding="utf-8"))
    print(f"メタデータ付きの返答 {reply['id']}（meta のプロパティ {len(reply['meta'])} 個）: {create_fresh(reply):.2f} RU")


def sorted_history(user_id: str) -> None:
    try:
        rows = container.query_items(
            query="SELECT c.id, c.role, c.createdAt FROM c WHERE c.userId = @userId ORDER BY c.role, c.createdAt",
            parameters=[{"name": "@userId", "value": user_id}],
            partition_key=user_id,
        )
        for r in rows:
            print(f"{r['id']}  {r['role']:9}  {r['createdAt']}")
        print(f"クエリ: {request_charge():.2f} RU")
    except CosmosHttpResponseError as e:
        print(f"失敗: status {e.status_code}")
        print(e.message.splitlines()[0][:300])


def clean() -> None:
    try:
        container.delete_item(item="m900", partition_key="user-aoi")
        print("m900 を消しました")
    except CosmosResourceNotFoundError:
        print("m900 はありません")


if __name__ == "__main__":
    command, *args = sys.argv[1:] or ["help"]
    commands = {"write": write, "sorted": sorted_history, "clean": clean}
    if command not in commands:
        print(__doc__)
        sys.exit(1)
    commands[command](*args)
