# L3-3 pgvector でベクトル検索し、インデックスで速くする

このレクチャーでは、L3-2 で入れた文書の塊に、Azure OpenAI の埋め込みモデルで埋め込みを入れます。そのあと、質問を同じモデルで埋め込み、コサイン距離の演算子 `<=>` で、意味の近い塊を取り出します。最後に、乱数のベクトルを1万行入れた表で、HNSW のインデックスを作る前と後の実行計画と時間を比べます。

- 作るもの: Azure OpenAI のリソース 1つと、埋め込みモデル `text-embedding-3-small` のデプロイ 1つ、表 1つ（`bench`）
- 使うもの: L3-2 のサーバー・データベース `docsdb`・表 `chunks`・ロール `ai200dev`。L3-2 のリソースグループを消した人は、L3-2 の手順1〜8 をやり直してから始めます
- 埋め込みモデルは、使ったトークンの量で料金がかかります。料金はリージョンとデプロイの種類で変わるので、料金のページで確かめてください
- 待ち時間があります。Azure OpenAI のリソースとデプロイの作成に、それぞれ1分ほどかかります。HNSW のインデックスの作成に30秒ほどかかります
- コードは [vector.py](vector.py) と [bench.py](bench.py) です

## 前提

- L3-2 を終えていること（サーバー、表 `chunks`、ロール `ai200dev`）
- L3-1 の座学で、距離の演算子と、インデックスの種類を見ていること

### 1. 変数を決める

```bash
cd 03_postgres/L3-3_vector
RG=rg-ai200-postgres
LOCATION=japaneast
SERVER=$(az postgres flexible-server list --resource-group $RG --query "[0].name" -o tsv)
export PGHOST=$(az postgres flexible-server show --resource-group $RG --name $SERVER --query fullyQualifiedDomainName -o tsv)
AOAI=ai200-aoai-$RANDOM
echo $SERVER $AOAI
```

`SERVER` には、L3-2 で作ったサーバーの名前が入ります。`AOAI` は、これから作る Azure OpenAI のリソースの名前です。

### 2. 事前準備：パッケージを入れる

```bash
pip install -r requirements.txt
```

L3-2 の3つに、Azure OpenAI を呼ぶための `openai` が加わります。

### 3. Azure OpenAI のリソースを作り、埋め込みモデルをデプロイする

```bash
az cognitiveservices account create --name $AOAI --resource-group $RG --location $LOCATION \
  --kind OpenAI --sku S0 --custom-domain $AOAI --query properties.provisioningState -o tsv
az cognitiveservices account deployment create --name $AOAI --resource-group $RG \
  --deployment-name text-embedding-3-small --model-name text-embedding-3-small --model-version 1 \
  --model-format OpenAI --sku-name Standard --sku-capacity 10 --query properties.provisioningState -o tsv
```

- `--custom-domain` で、リソースの名前の接続先（`https://<名前>.openai.azure.com/`）を作ります。Entra ID で接続するときに使います
- デプロイの名前は、モデルと同じ `text-embedding-3-small` にしました。コードの `model` に渡すのは、このデプロイの名前です
- `--sku-capacity 10` は、1分あたりに使えるトークンの量の割り当てです。単位は1,000トークンで、10 は1分あたり1万トークンです（このハンズオンの18件には十分です）

### 4. 自分に、埋め込みモデルを呼ぶロールを付ける

```bash
MY_ID=$(az ad signed-in-user show --query id -o tsv)
AOAI_ID=$(az cognitiveservices account show --name $AOAI --resource-group $RG --query id -o tsv)
az role assignment create --assignee $MY_ID --role "Cognitive Services OpenAI User" --scope $AOAI_ID -o none
export AOAI_ENDPOINT=https://$AOAI.openai.azure.com/openai/v1/
```

- 「Cognitive Services OpenAI User」は、Azure OpenAI のモデルを呼ぶためのロールです。`-o none` で結果を表示しません（結果には、サブスクリプションの ID を含む長い ID が出るためです）
- 手順5で 401 や 403 が出たら、ロールがまだ効いていないことがあります。数分待ってからやり直します

### 5. 塊に埋め込みを入れる

```bash
python vector.py embed
```

埋め込みがまだ無い塊を、1件ずつ埋め込み、`UPDATE` で `embedding` の列に入れます。埋め込むのは、題名と本文をつないだテキストです。題名にも、塊の内容を表す語が入っているためです。最後に、入れたベクトルの次元（1536）が出ます。表の `vector(1536)` と同じ次元です。

### 6. 意味の近い塊を取り出す

```bash
python vector.py search "料金は、使った量で変わりますか？"
python vector.py search "社員証を落としてしまったときの手続きは？"
```

- `search` は、質問を同じデプロイで埋め込み、`ORDER BY embedding <=> 質問のベクトル` で近い順に並べて、`LIMIT 3` で3件を出します
- 左の数はコサイン距離です。0 に近いほど、意味の近い塊です
- 1つ目の質問では、料金のしくみの2026年版と2025年版が上に来ます。どちらも近い塊ですが、内容が違います。古い版を外す方法は、L3-4 で試します
- 2つ目の質問は、「社員証」「落とした」と書いていて、塊の「入館証」「なくした」とは語が違います。それでも、入館証の再発行の塊がいちばん上に来ます

### 7. 1万行の表で、インデックスが無いときの実行計画を見る

```bash
python bench.py load 10000
python bench.py plan
```

- `load` は、表 `bench` を作り、1536 次元の乱数のベクトルを1万行入れます。`chunks` の18行では、行が少なすぎて違いが見えないため、別の表で試します
- `plan` は、ある1行のベクトルに近い順に5行を探すクエリを、`EXPLAIN ANALYZE` で実行します。インデックスが無いので `Seq Scan on bench`（全行を読む）と出ます。`Execution Time` は、かかった時間です

### 8. HNSW のインデックスを作って、もう一度見る

```bash
python bench.py index
python bench.py plan
python bench.py plan l2
```

- `index` は、コサイン距離の演算子に合わせた `vector_cosine_ops` で、HNSW のインデックスを作ります
- 2つ目の `plan` は `Index Scan using bench_embedding_idx` になり、`Execution Time` が短くなります
- 3つ目の `plan l2` は、ユークリッド距離の演算子 `<->` で同じクエリを実行します。インデックスの演算子と合わないので、インデックスは使われず、`Seq Scan` に戻ります

### 9. 後片付け

L3-4 でも、このサーバーと埋め込みモデルを使います。続けて進むなら、ここでは何も消しません。表 `bench` は、L3-4 では使いません。消すときは次を実行します。

```bash
python bench.py drop
```

ここで終えるときは、L3-4 の手順6で Azure OpenAI のリソースを消してから、L3-2 の手順9でリソースグループごと削除します。
