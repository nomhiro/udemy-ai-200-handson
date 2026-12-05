# L2-6 変更フィードで新しいメッセージを受け取る

このレクチャーでは、L2-2 のコンテナー `messages` に新しいメッセージが書かれたら、それを変更フィードで受け取り、埋め込みを付けて L2-5 のコンテナー `messages-vec` に書きます。新しい会話も、L2-5 のベクトル検索で探せるようになります。

- 作るもの: ありません（L2-2 と L2-5 のリソースを使います）
- 使うもの: L2-2 の Cosmos DB のアカウントとコンテナー `messages`、L2-5 の Azure OpenAI のデプロイとコンテナー `messages-vec`。どちらかを消した人は、L2-2 の手順1・3・4・5 と L2-5 の手順1〜6 をやり直してから始めます
- ターミナルを2つ使います。1つ目で変更を受け取り続け、2つ目でメッセージを書きます
- コードは [feed.py](feed.py) です

## 前提

- L2-2 と L2-5 を終えていること（自分に付けた2つのロールも、そのまま使います）
- Python の SDK には変更フィード プロセッサがありません（.NET と Java だけです）。このハンズオンでは、プル モデル（`query_items_change_feed`）で読み、どこまで読んだかを自分でファイルに保存します

### 1. 変数を決める（ターミナル1）

```bash
cd 02_cosmos/L2-6_changefeed
RG=rg-ai200-cosmos
ACCOUNT=$(az cosmosdb list --resource-group $RG --query "[0].name" -o tsv)
AOAI=$(az cognitiveservices account list --resource-group $RG --query "[0].name" -o tsv)
echo $ACCOUNT $AOAI
```

`ACCOUNT` には L2-2 の Cosmos DB のアカウント、`AOAI` には L2-5 の Azure OpenAI のリソースの名前が入ります。

### 2. 事前準備：パッケージを入れて、接続先を決める（ターミナル1）

```bash
pip install -r requirements.txt
export COSMOS_ENDPOINT=$(az cosmosdb show --name $ACCOUNT --resource-group $RG --query documentEndpoint -o tsv)
export AOAI_ENDPOINT=https://$AOAI.openai.azure.com/openai/v1/
```

### 3. 変更フィードを読み始める（ターミナル1）

```bash
python feed.py reset
python feed.py watch
```

- `reset` は、どこまで読んだかを保存するファイル `checkpoint.txt` を消します。初めてなら「消しました」と出るだけです
- `watch` は、`checkpoint.txt` が無いので「今から」読み始めます。それより前に書かれた L2-2 の8件は流れてきません
- 5秒ごとに変更フィードを読み、受け取った件数を出します。時刻は UTC です

### 4. 別のターミナルで、メッセージを2件書く（ターミナル2）

ターミナル1は動かしたままにして、新しいターミナルを開きます。新しいターミナルには変数が無いので、もう一度決めます。

```bash
cd 02_cosmos/L2-6_changefeed
RG=rg-ai200-cosmos
ACCOUNT=$(az cosmosdb list --resource-group $RG --query "[0].name" -o tsv)
export COSMOS_ENDPOINT=$(az cosmosdb show --name $ACCOUNT --resource-group $RG --query documentEndpoint -o tsv)
python feed.py add m101 user-aoi "読み取りの RU を下げるには、まず何を見ればいいですか？"
python feed.py add m102 user-ren "コンテナーのイメージを取ってこられません"
```

ターミナル1に戻ると、10秒ほどで「受け取った: m101 …」「受け取った: m102 …」が出ます。受け取ったメッセージには、`watch` が埋め込みを付けて、`messages-vec` に書いています。

### 5. 止めている間に書いたものも、あとで受け取れる

ターミナル1で Ctrl+C を押して `watch` を止めます。止めている間に、ターミナル2でもう1件書きます。

```bash
python feed.py add m103 user-aoi "変更フィードは、削除も届きますか？"
```

ターミナル1で、もう一度読み始めます。

```bash
cat checkpoint.txt; echo
python feed.py watch
```

- `checkpoint.txt` の中身は、変更フィードの継続トークンです。`watch` は、処理し終えるたびに、ここへ保存しています
- 今度は「チェックポイントから再開します」と出て、止めている間に書いた m103 を受け取ります
- 確かめたら、Ctrl+C で止めます

### 6. 新しい会話も、ベクトル検索で探せる（ターミナル1）

```bash
cd ../L2-5_vector
python vector.py search "RU を減らしたい"
```

L2-2 の8件の中の会話（m003）と並んで、手順4で書いた m101 が出ます。`watch` が埋め込みを付けて `messages-vec` に書いたためです。

### 7. 後片付け

```bash
cd ../L2-6_changefeed
python feed.py reset
```

このあと第2章を終えるなら、L2-5 の手順8で Azure OpenAI のリソースを消して purge し、L2-2 の手順9でリソースグループごと消します。

## 補足

- 変更フィードに流れるのは、作成と更新です。この既定のモード（最新バージョン モード）では、削除は流れてきません
- `watch` は、受け取ったメッセージを `messages` ではなく `messages-vec` に書きます。同じ `messages` に書き戻すと、その書き込みがまた変更フィードに流れるためです
- 同じ変更を2回処理しても結果が変わらないよう、`upsert_item` で書いています
