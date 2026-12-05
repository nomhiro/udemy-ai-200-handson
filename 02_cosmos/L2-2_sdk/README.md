# L2-2 Python の SDK で Cosmos DB に接続し、書いて読む

このレクチャーでは、AI チャットアプリの会話の履歴を、Azure Cosmos DB for NoSQL に置きます。Python の SDK で、アカウントのキーを使わずに Microsoft Entra ID で接続し、メッセージを書いてから、ユーザーごとにクエリで読みます。最後に、同じ1件をクエリとポイント読み取りで読み、かかった RU を比べます。

- 作るもの: リソースグループ 1つ（`rg-ai200-cosmos`）、Cosmos DB のアカウント 1つ（サーバーレス）、データベース 1つ（`chatdb`）、コンテナー 1つ（`messages`）
- このアカウントは、L2-3・L2-5・L2-6 でも使います。続けて進むなら、手順9の削除はしないで残してください
- サーバーレスのアカウントは、使った RU と、置いたデータの量で料金がかかります。料金はリージョンで変わるので、料金のページで確かめてください
- 待ち時間があります。アカウントの作成に数分、データベースとコンテナーの作成に1分ほどかかります
- コードは [chat.py](chat.py)、書くメッセージは [../data/messages.json](../data/messages.json) です

## 前提

- [L0-2](../../00_intro/L0-2_setup/README.md) の手順で、Azure にサインインしていること
- L2-1 の座学で、アカウント・データベース・コンテナー・項目、パーティションキー、RU を見ていること

### 1. 変数を決める

```bash
cd 02_cosmos/L2-2_sdk
RG=rg-ai200-cosmos
LOCATION=japaneast
SUFFIX=$RANDOM
ACCOUNT=ai200-cosmos-$SUFFIX
echo $SUFFIX
```

アカウントの名前は、Azure 全体で重ならない名前にします。`$RANDOM` で末尾に数字を付けています。

ターミナルを開き直すと変数は消えます。そのときは、表示された数字を `SUFFIX=` に入れて、手順1をやり直します。

### 2. 事前準備：パッケージを入れる

```bash
pip install -r requirements.txt
```

使うのは、Cosmos DB の SDK（`azure-cosmos`）と、Entra ID でサインインするための `azure-identity` の2つです。

### 3. アカウントを作る

```bash
az group create --name $RG --location $LOCATION --query properties.provisioningState -o tsv
az cosmosdb create --name $ACCOUNT --resource-group $RG --locations regionName=$LOCATION \
  --capabilities EnableServerless --default-consistency-level Session --disable-local-auth true \
  --query "{state:provisioningState, local:disableLocalAuth}" -o table
```

- `--capabilities EnableServerless` で、サーバーレスのアカウントにします。1秒あたりの RU を用意せず、使った RU と、置いたデータの量で払います
- `--default-consistency-level Session` で、アカウントの整合性レベルの既定をセッションにします
- `--disable-local-auth true` で、アカウントのキーでの接続を止めます。アプリは Entra ID でしか接続できなくなります。`local` の列は、キーでの接続を止めたかどうかで、止めると `True` と出ます

作り終わるまで数分かかります（試したときは約2分でした）。`enable_pbe is not a known attribute` という WARNING が出ることがありますが、作成には影響しません。

### 4. データベースとコンテナーを作る

```bash
az cosmosdb sql database create --account-name $ACCOUNT --resource-group $RG --name chatdb --query name -o tsv
az cosmosdb sql container create --account-name $ACCOUNT --resource-group $RG --database-name chatdb \
  --name messages --partition-key-path /userId --query "{name:name, pk:resource.partitionKey.paths[0]}" -o table
```

パーティションキーは `/userId` です。読み取りのほとんどが「あるユーザーの会話を開く」なので、ユーザー ID で絞るクエリが、1つの論理パーティションの中で終わります。

データベースとコンテナーは、Azure CLI で作ります。データベースやコンテナーを作るのは、リソースを管理する側の操作で、手順5で付けるデータ プレーンのロールでは許可できません（手順8で確かめます）。

### 5. 自分に、データを読み書きするロールを付ける

```bash
MY_ID=$(az ad signed-in-user show --query id -o tsv)
az cosmosdb sql role assignment create --account-name $ACCOUNT --resource-group $RG \
  --role-definition-id 00000000-0000-0000-0000-000000000002 --principal-id $MY_ID --scope "/" -o none
export COSMOS_ENDPOINT=$(az cosmosdb show --name $ACCOUNT --resource-group $RG --query documentEndpoint -o tsv)
echo $COSMOS_ENDPOINT
```

- `00000000-0000-0000-0000-000000000002` は、組み込みのロール「Cosmos DB Built-in Data Contributor」の ID です。項目の読み書きとクエリができます。読むだけなら「Cosmos DB Built-in Data Reader」（`...0001`）を使います
- このロールは、データだけを扱う、Cosmos DB のデータ プレーンのロールです。Azure のロール（`az role assignment create` で付ける所有者や共同作成者など）とは別の仕組みで、Azure の所有者でも、このロールが無ければ項目を読み書きできません（試したときは、付ける前の書き込みが 403 になりました）
- `--scope "/"` で、アカウント全体に付けます。`-o none` で結果を表示しません（結果には、サブスクリプションの ID を含む長い ID が出るためです）。何も出なければ付いています
- `COSMOS_ENDPOINT` に、アカウントの接続先を入れます。`chat.py` はこの値を読みます

手順6で 403 が出たら、ロールがまだ効いていないことがあります。1分ほど待ってからやり直します。

### 6. メッセージを書く

```bash
python chat.py write
```

2人のユーザー（`user-aoi`・`user-ren`）の会話、8件を書きます。1件ごとに、かかった RU が出ます。

`chat.py` の `write` は、`upsert_item` で書きます。同じ ID の項目があれば置き換え、無ければ作るので、何度実行しても8件のままです。2回目からは置き換えになります。置き換えは、新しく作るより多くの RU がかかります（試したときは 7.05 RU と 10.29 RU）。

### 7. ユーザーごとに読む

```bash
python chat.py history user-aoi
python chat.py find m002 user-aoi
python chat.py get m002 user-aoi
```

- `history` は、`user-aoi` の会話を、クエリで時刻の順に読みます。`partition_key=user_id` を渡しているので、1つの論理パーティションの中だけを読みます。クエリの条件は `@userId` のパラメーターで渡します
- `find` は、`m002` の1件を、ID を条件にしたクエリで読みます（`partition_key` も渡します）
- `get` は、同じ1件を、ID（`m002`）とパーティションキーの値（`user-aoi`）を指定して、`read_item` で読みます。これがポイント読み取りです

それぞれの最後に、かかった RU が出ます。同じ1件でも、ポイント読み取りのほうが少なくなります（試したときは、`find` が 2.92 RU、`get` が 1 RU。4件を読んだ `history` も 2.92 RU でした）。

### 8. SDK でコンテナーを作ってみる

```bash
python chat.py create-container
```

`失敗: status 403  substatus 5300` と出ます。データベースやコンテナーを作るのは、リソースを管理する側の操作で、データ プレーンのロールでは許可できません。そのため、Entra ID でつないだこの SDK からは作れません。作るときは、手順4のように Azure CLI（または Azure portal、Bicep）を使います。

### 9. 後片付け

L2-3 に続けて進むなら、ここでは削除しません。

```bash
az group delete --name $RG --yes --no-wait
az group exists --name $RG
```

削除には数分かかります。しばらくしてから `az group exists` を実行し、`false` と出れば消えています。
