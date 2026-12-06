# L2-5 Cosmos DB でベクトル検索する

このレクチャーでは、L2-2 で書いた会話のメッセージに、Azure OpenAI の埋め込みモデルで埋め込みを付けて、Cosmos DB に置きます。そのあと、新しい質問を同じモデルで埋め込み、`VectorDistance` で、意味の近い順に取り出します。

- 作るもの: Azure OpenAI のリソース 1つと、埋め込みモデル `text-embedding-3-small` のデプロイ 1つ、Cosmos DB のコンテナー 1つ（`messages-vec`。ベクトル ポリシー付き）
- 使うもの: L2-2 の Cosmos DB のアカウントとデータベース `chatdb`。L2-2 のリソースグループを消した人は、L2-2 の手順1・3・4・5 をやり直してから始めます
- 埋め込みモデルは、使ったトークンの量で料金がかかります。料金はリージョンとデプロイの種類で変わるので、料金のページで確かめてください
- 待ち時間があります。Azure OpenAI のリソースの作成に1分ほど、デプロイの作成に数十秒かかります
- コードは [vector.py](vector.py)、ポリシーは [vector-policy.json](vector-policy.json) と [index-policy.json](index-policy.json) です

## 前提

- L2-2 を終えていること（Cosmos DB のアカウントと、自分に付けたデータ プレーンのロール）
- L2-4 の座学で、埋め込み・距離関数・ベクトル インデックスの種類を見ていること

### 1. 変数を決める

```bash
cd 02_cosmos/L2-5_vector
RG=rg-ai200-cosmos
LOCATION=japaneast
ACCOUNT=$(az cosmosdb list --resource-group $RG --query "[0].name" -o tsv)
AOAI=ai200-aoai-$RANDOM
echo $ACCOUNT $AOAI
```

`ACCOUNT` には、L2-2 で作った Cosmos DB のアカウントの名前が入ります。`AOAI` は、これから作る Azure OpenAI のリソースの名前です。

### 2. 事前準備：パッケージを入れる

```bash
pip install -r requirements.txt
```

L2-2 の2つに、Azure OpenAI を呼ぶための `openai` が加わります。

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
- `--sku-capacity 10` は、1分あたり1万トークン（1 が 1,000 トークン）の割り当てです（このハンズオンの8件には十分です）

### 4. 自分に、埋め込みモデルを呼ぶロールを付ける

```bash
MY_ID=$(az ad signed-in-user show --query id -o tsv)
AOAI_ID=$(az cognitiveservices account show --name $AOAI --resource-group $RG --query id -o tsv)
az role assignment create --assignee $MY_ID --role "Cognitive Services OpenAI User" --scope $AOAI_ID -o none
export AOAI_ENDPOINT=https://$AOAI.openai.azure.com/openai/v1/
export COSMOS_ENDPOINT=$(az cosmosdb show --name $ACCOUNT --resource-group $RG --query documentEndpoint -o tsv)
```

- 「Cognitive Services OpenAI User」は、Azure OpenAI のモデルを呼ぶためのロールです。`-o none` で結果を表示しません（結果には、サブスクリプションの ID を含む長い ID が出るためです）
- 手順6で 401 や 403 が出たら、ロールがまだ効いていないことがあります。数分待ってからやり直します

### 5. ベクトル ポリシー付きのコンテナーを作る

```bash
cat vector-policy.json
az cosmosdb sql container create --account-name $ACCOUNT --resource-group $RG --database-name chatdb \
  --name messages-vec --partition-key-path /userId \
  --vector-embeddings @vector-policy.json --idx @index-policy.json --query name -o tsv
```

- `vector-policy.json` は、ベクトルを置くパス（`/embedding`）、数の型、次元（1536）、距離関数（cosine）を決めます。次元は、text-embedding-3-small が返すベクトルの次元と同じにします
- `index-policy.json` は、`/embedding` に quantizedFlat のベクトル インデックスを付け、ふつうのインデックスからは `/embedding` を外します
- ベクトル ポリシーは、コンテナーを作るときに決めます。L2-2 の `messages` には付けず、新しいコンテナーを作ります

### 6. メッセージに埋め込みを付けて書く

```bash
python vector.py load
```

8件のメッセージの本文を1件ずつ埋め込み、`embedding` に入れて書きます。1件ごとに、ベクトルの次元と、書き込みにかかった RU が出ます。

### 7. 意味の近い順に取り出す

```bash
python vector.py search "データを読むときのコストを下げたいです。どこから手を付けますか？"
python vector.py search "Pod がイメージを取得できず起動しません。原因の調べ方は？"
```

- `search` は、質問を同じデプロイで埋め込み、`VectorDistance` で近い順に並べて、上位3件を出します。左の数は cosine の値で、大きいほど近い会話です
- クエリには `TOP 3` を付けています。付けないと、余計な結果まで返そうとして、RU と待ち時間が増えます
- このハンズオンのベクトルは8件で、1,000件に届かないため、quantizedFlat のインデックスの代わりに、全件を読んでいます

### 8. 後片付け

Azure OpenAI のリソースは、削除すると、しばらく削除済みとして残ります。最後に完全に消します（purge）。L2-6 でも埋め込みモデルを使うので、L2-6 に続けて進むなら、ここでは何も消さずに L2-6 へ進みます。

```bash
az cognitiveservices account delete --name $AOAI --resource-group $RG
az cognitiveservices account purge --name $AOAI --resource-group $RG --location $LOCATION
az cognitiveservices account list-deleted --query "[?name=='$AOAI'].name" -o tsv
```

最後のコマンドで何も出なければ、完全に消えています。リソースグループごと消すときは、L2-2 の手順9を使います。
