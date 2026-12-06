# L2-3 インデックスポリシーを変えて、RU を測る

このレクチャーでは、L2-2 のコンテナー `messages` のインデックスポリシーを2回変えて、書き込みとクエリの RU がどう変わるかを測ります。

- 作るもの: ありません（L2-2 のアカウントとコンテナーを使います）
- 使うもの: L2-2 の Cosmos DB のアカウントとコンテナー `messages`。L2-2 のリソースグループを消した人は、L2-2 の手順1・3・4・5 をやり直してから始めます
- コードは [index.py](index.py)、ポリシーは [policy-default.json](policy-default.json)・[policy-composite.json](policy-composite.json)・[policy-narrow.json](policy-narrow.json) です
- 最後に、ポリシーを既定に戻します。`messages` は L2-5・L2-6 でも使います

## 前提

- L2-2 を終えていること（自分に付けたデータ プレーンのロールも、そのまま使います）
- L2-1 の座学で、インデックスポリシー（含めるパス・除外するパス・複合インデックス）を見ていること

### 1. 変数を決める

```bash
cd 02_cosmos/L2-3_indexing
RG=rg-ai200-cosmos
ACCOUNT=$(az cosmosdb list --resource-group $RG --query "[0].name" -o tsv)
echo $ACCOUNT
```

### 2. 事前準備：パッケージを入れて、接続先を決める

```bash
pip install -r requirements.txt
export COSMOS_ENDPOINT=$(az cosmosdb show --name $ACCOUNT --resource-group $RG --query documentEndpoint -o tsv)
```

### 3. いまのインデックスポリシーを見る

```bash
az cosmosdb sql container show --account-name $ACCOUNT --resource-group $RG \
  --database-name chatdb --name messages --query resource.indexingPolicy
```

- `includedPaths` が `/*` です。すべてのプロパティがインデックスに入ります（既定）
- `compositeIndexes` は `null` です。既定では、複合インデックスはありません

### 4. 既定のまま書いて、書き込みの RU を見る

```bash
python index.py write
```

- メッセージ8件（`../data/messages.json`）と、メタデータ付きの返答1件（[reply-with-meta.json](reply-with-meta.json)）を、消してから新しく作ります
- メタデータ付きの返答には、`meta` の下にモデル名やトークン数など25個のプロパティがあります。AI の応答に付けて保存することの多い値です
- 試したときは、メッセージが1件 7.05 RU、メタデータ付きの返答が 16.76 RU でした。プロパティが多いほど、インデックスに入れるものが増えて、書き込みの RU が上がります

### 5. 2つのプロパティで並べて読む（失敗する）

```bash
python index.py sorted user-aoi
```

- `ORDER BY c.role, c.createdAt` のクエリです。役割（`role`）ごとに、時刻の順で並べます
- `status 400` と「corresponding composite index」を含むメッセージが出て、失敗します。2つ以上のプロパティで並べるクエリには、複合インデックスが要ります

### 6. 複合インデックスを足す

```bash
az cosmosdb sql container update --account-name $ACCOUNT --resource-group $RG \
  --database-name chatdb --name messages --idx @policy-composite.json -o none
az cosmosdb sql container show --account-name $ACCOUNT --resource-group $RG \
  --database-name chatdb --name messages --query resource.indexingPolicy.compositeIndexes
python index.py sorted user-aoi
python index.py write
```

- 更新には30秒ほどかかります。読み返して、`/role` と `/createdAt` の組が入ったことを確かめます
- ポリシーを変えると、インデックスの作り直しが裏で進みます。終わるまで、新しいインデックスはクエリに使われません。`sorted` がまだ `status 400` なら、数秒待ってからもう一度実行します（試したときは5秒で通りました）
- 今度は並べて読めます。試したときのクエリは 2.94 RU でした
- 書き込みは、メッセージが 7.24 RU、メタデータ付きの返答が 16.95 RU で、少し上がりました。複合インデックスの分、書き込みのときにインデックスへ書くものが増えたと見られます

### 7. インデックスに入れるパスを、クエリで使うものだけに絞る

```bash
az cosmosdb sql container update --account-name $ACCOUNT --resource-group $RG \
  --database-name chatdb --name messages --idx @policy-narrow.json -o none
az cosmosdb sql container show --account-name $ACCOUNT --resource-group $RG \
  --database-name chatdb --name messages --query resource.indexingPolicy.includedPaths
python index.py write
python index.py sorted user-aoi
```

- [policy-narrow.json](policy-narrow.json) は、ルート `/*` を除外し、クエリで使う `/userId/?`・`/role/?`・`/createdAt/?` だけを含めます。複合インデックスはそのまま残します
- 試したときは、メッセージが 6.86 RU、メタデータ付きの返答も 6.86 RU になりました。メタデータの25個をインデックスに入れなくなったので、返答の書き込みは 16.95 RU から大きく下がります
- `sorted` は、絞ったあとも通ります。使うパスと複合インデックスを残したためです
- パーティションキーのパス（`/userId`）も含めます。Learn は、パーティションキーをインデックスに含めるよう書いています

### 8. 後片付け：ポリシーを既定に戻す

```bash
az cosmosdb sql container update --account-name $ACCOUNT --resource-group $RG \
  --database-name chatdb --name messages --idx @policy-default.json -o none
az cosmosdb sql container show --account-name $ACCOUNT --resource-group $RG \
  --database-name chatdb --name messages --query resource.indexingPolicy.includedPaths
python index.py clean
```

- `includedPaths` が `/*` に戻ったことを確かめます
- `clean` で、メタデータ付きの返答（`m900`）を消します。L2-2 の8件は残ります
- 第2章をここで終えるなら、L2-2 の手順9でリソースグループごと消します。L2-4 以降に続けて進むなら、消さずに進みます

## 補足

- 手順7の形（ルートを除外して、使うパスだけを含める）は、あとから足したプロパティがインデックスに入りません。Learn は一般に、ルートを含めて要らないパスだけを除外する形を勧めています。このハンズオンでは、違いを数字で見るために、使うパスだけを含める形にしました
- インデックスに入れていないプロパティで絞るクエリも、エラーにはなりません。ただし、その条件はインデックスでは絞れないので、ほかの条件で絞った項目を読み込んで1つずつ確かめます。読み込む項目が多いと、RU が増えます
- 数値は、試したときのものです。プロパティの数や値の長さで変わります
