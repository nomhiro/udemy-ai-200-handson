"""L4-3 Azure Managed Redis のベクトル インデックスで、意味の近い FAQ を探す。

FAQ（../data/faq.json）の質問と答えを Azure OpenAI の埋め込みモデルでベクトルにし、
ハッシュ doc:<id> に入れる。RediSearch のインデックス idx:faq で、KNN（近い順に K 件）を探す。

使い方:
  python vector.py create-index            インデックス idx:faq を作る（HNSW・COSINE・1536 次元）
  python vector.py load                    FAQ を埋め込んで、ハッシュ doc:<id> に入れる
  python vector.py info                    インデックスの文書の数を見る
  python vector.py search <質問> [カテゴリ]  質問に近い FAQ を 3 件出す。カテゴリを渡すと、その中だけで探す
  python vector.py drop                    インデックスと doc: のキーを消す
環境変数: REDIS_HOST、AOAI_ENDPOINT（https://<名前>.openai.azure.com/openai/v1/）
"""
import json
import os
import sys
from pathlib import Path

import numpy as np
import redis
from azure.identity import DefaultAzureCredential, get_bearer_token_provider
from openai import OpenAI
from redis.commands.search.field import TagField, TextField, VectorField
from redis.commands.search.index_definition import IndexDefinition, IndexType
from redis.commands.search.query import Query
from redis_entraid.cred_provider import create_from_default_azure_credential

INDEX = "idx:faq"
PREFIX = "doc:"
DIM = 1536
MODEL = "text-embedding-3-small"   # デプロイの名前
DATA = Path(__file__).resolve().parent.parent / "data" / "faq.json"


def connect():
    credential_provider = create_from_default_azure_credential(("https://redis.azure.com/.default",))
    return redis.Redis(host=os.environ["REDIS_HOST"], port=10000, ssl=True,
                       credential_provider=credential_provider)


def embed(texts):
    token_provider = get_bearer_token_provider(DefaultAzureCredential(), "https://cognitiveservices.azure.com/.default")
    client = OpenAI(base_url=os.environ["AOAI_ENDPOINT"], api_key=token_provider)
    res = client.embeddings.create(model=MODEL, input=texts)
    # Redis には FLOAT32 のバイト列で入れる
    return [np.array(d.embedding, dtype=np.float32).tobytes() for d in res.data]


def create_index(r):
    schema = (
        TagField("category"),
        TextField("question"),
        TextField("answer"),
        VectorField("embedding", "HNSW", {"TYPE": "FLOAT32", "DIM": DIM, "DISTANCE_METRIC": "COSINE"}),
    )
    r.ft(INDEX).create_index(schema, definition=IndexDefinition(prefix=[PREFIX], index_type=IndexType.HASH))
    print(f"インデックス {INDEX} を作りました（対象: {PREFIX}* のハッシュ）")


def load(r):
    items = json.loads(DATA.read_text(encoding="utf-8"))
    vectors = embed([f"{i['question']} {i['answer']}" for i in items])
    for item, vec in zip(items, vectors):
        r.hset(f"{PREFIX}{item['id']}", mapping={
            "category": item["category"], "question": item["question"],
            "answer": item["answer"], "embedding": vec})
    print(f"{len(items)} 件を入れました（1 件のベクトル: {len(vectors[0])} バイト）")


def search(r, text, category=None):
    vec = embed([text])[0]
    where = f"@category:{{{category}}}" if category else "*"
    q = (Query(f"({where})=>[KNN 3 @embedding $vec AS score]")
         .sort_by("score").return_fields("score", "category", "question").dialect(2))
    res = r.ft(INDEX).search(q, query_params={"vec": vec})
    print(f"質問: {text}" + (f"（カテゴリ: {category}）" if category else ""))
    for d in res.docs:
        print(f"  {float(d.score):.3f}  {d.id}  [{d.category.decode() if isinstance(d.category, bytes) else d.category}]  "
              f"{d.question.decode() if isinstance(d.question, bytes) else d.question}")


def main():
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    r = connect()
    if cmd == "create-index":
        create_index(r)
    elif cmd == "load":
        load(r)
    elif cmd == "info":
        info = r.ft(INDEX).info()
        print(f"{INDEX}: 文書 {info['num_docs']} 件")
    elif cmd == "search":
        search(r, sys.argv[2], sys.argv[3] if len(sys.argv) > 3 else None)
    elif cmd == "drop":
        r.ft(INDEX).dropindex(delete_documents=True)
        print(f"{INDEX} と {PREFIX}* のキーを消しました")
    else:
        print(__doc__)


if __name__ == "__main__":
    main()
