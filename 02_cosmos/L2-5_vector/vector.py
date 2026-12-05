"""L2-5 会話のメッセージに埋め込みを付けて、意味の近い順に取り出す。

使い方:
  python vector.py load               ../data/messages.json の8件に埋め込みを付けて書く
  python vector.py search "<質問>"    質問を埋め込み、意味の近い順に3件を出す

環境変数:
  COSMOS_ENDPOINT    Cosmos DB のアカウントの接続先
  AOAI_ENDPOINT      Azure OpenAI の接続先（末尾は /openai/v1/）
  AOAI_DEPLOYMENT    埋め込みモデルのデプロイ名（既定 text-embedding-3-small）
"""
import json
import os
import sys
from pathlib import Path

from azure.cosmos import CosmosClient
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from openai import OpenAI

DATABASE = "chatdb"
CONTAINER = "messages-vec"
DATA = Path(__file__).resolve().parent.parent / "data" / "messages.json"

credential = DefaultAzureCredential()
openai = OpenAI(
    base_url=os.environ["AOAI_ENDPOINT"],
    api_key=get_bearer_token_provider(credential, "https://ai.azure.com/.default"),
)
DEPLOYMENT = os.environ.get("AOAI_DEPLOYMENT", "text-embedding-3-small")

client = CosmosClient(os.environ["COSMOS_ENDPOINT"], credential=credential)
container = client.get_database_client(DATABASE).get_container_client(CONTAINER)


def request_charge():
    return container.client_connection.last_response_headers["x-ms-request-charge"]


def embed(text):
    response = openai.embeddings.create(model=DEPLOYMENT, input=text)
    return response.data[0].embedding


def load():
    messages = json.loads(DATA.read_text(encoding="utf-8"))
    for message in messages:
        message["embedding"] = embed(message["text"])
        container.upsert_item(message)
        print(f"{message['id']}  次元 {len(message['embedding'])}  {request_charge()} RU")
    print(f"{len(messages)} 件を書きました")


def search(question):
    vector = embed(question)
    query = (
        "SELECT TOP 3 c.id, c.userId, c.text, VectorDistance(c.embedding, @vector) AS score "
        "FROM c ORDER BY VectorDistance(c.embedding, @vector)"
    )
    items = container.query_items(
        query=query,
        parameters=[{"name": "@vector", "value": vector}],
        enable_cross_partition_query=True,
    )
    for item in items:
        print(f"{item['score']:.3f}  {item['id']}  {item['userId']}  {item['text']}")
    print(f"{request_charge()} RU")


if __name__ == "__main__":
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "load":
        load()
    elif command == "search" and len(sys.argv) > 2:
        search(sys.argv[2])
    else:
        print(__doc__)
