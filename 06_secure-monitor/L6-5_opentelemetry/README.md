# L6-5 OpenTelemetry でトレースする

このレクチャーでは、チャットの API（Flask）と、それを呼ぶクライアントの2つのプロセスに、OpenTelemetry の Distro を入れます。クライアントから API を5回呼び（1回はわざと失敗させます）、2つのプロセスのスパンが1本のトレースにつながることを、Application Insights のエンドツーエンドのトランザクションの詳細で確かめます。

- 作るもの: リソースグループ `rg-ai200-monitor`、Log Analytics ワークスペース 1つ、Application Insights 1つ（ワークスペース ベース）
- この2つは L6-6 でも使います。L6-6 に進むなら、ここでは消しません
- 料金は、ワークスペースに取り込んだデータの量と保持で決まります。このハンズオンで送るデータはごくわずかですが、額は料金のページで確かめてください
- コードは [api.py](api.py)（API）と [client.py](client.py)（クライアント）です

## 前提

- L6-4 の座学で、トレースとスパン、伝播、Application Insights の表との対応を見ていること

### 1. 変数を決める

```bash
cd 06_secure-monitor/L6-5_opentelemetry
RG=rg-ai200-monitor
LOCATION=japaneast
SUFFIX=$RANDOM
LAW=log-ai200-$SUFFIX
APPI=appi-ai200-$SUFFIX
echo $SUFFIX
```

表示された数字は、L6-6 でも使います。控えておいてください。

### 2. 事前準備：パッケージと、CLI の拡張機能

```bash
pip install -r requirements.txt
az extension add --name application-insights --upgrade --only-show-errors
```

- パッケージは3つです。`microsoft-opentelemetry` が Microsoft の OpenTelemetry Distro、`flask` が API の Web フレームワーク、`requests` がクライアントの HTTP のライブラリです
- `az monitor app-insights` のコマンドは、`application-insights` の拡張機能に入っています

### 3. ワークスペースと Application Insights を作る

```bash
az group create --name $RG --location $LOCATION -o none
az monitor log-analytics workspace create --resource-group $RG --workspace-name $LAW --location $LOCATION -o none
LAW_ID=$(az monitor log-analytics workspace show --resource-group $RG --workspace-name $LAW --query id -o tsv)
az monitor app-insights component create --app $APPI --resource-group $RG --location $LOCATION --workspace $LAW_ID \
  --query "{name:name, ingestionMode:ingestionMode, state:provisioningState}" -o yaml
```

1分ほどで、`ingestionMode: LogAnalytics`・`state: Succeeded` と出ます。

- Application Insights のデータは、Log Analytics ワークスペースに入ります。`--workspace` で、同じリソースグループに作ったワークスペースを渡します
- `--workspace` を省くと、別のリソースグループ（`ai_` で始まる名前）に、管理されたワークスペースが自動で作られます。片付けを1回で済ませるために、先に作って渡しています

### 4. 接続文字列を環境変数に入れる

```bash
export APPLICATIONINSIGHTS_CONNECTION_STRING=$(az monitor app-insights component show --app $APPI --resource-group $RG --query connectionString -o tsv)
```

Distro は、送り先の Application Insights を、この環境変数の接続文字列から読みます。接続文字列は画面に表示しません。

### 5. API を起こす

```bash
OTEL_SERVICE_NAME=chat-api python api.py &
```

`* Serving Flask app 'api'` と `* Debug mode: off` の2行が出たら、Enter を押してプロンプトに戻ります（試走では、Flask のいつもの `Running on …` の行は出ませんでした）。

- `api.py` は、Flask を import する前に、Distro の初期化（`use_microsoft_opentelemetry`）を1行で呼びます。これで、Flask が受けた要求が自動で集まります
- `/answer` の中では、会話の履歴を探す処理に見立てて、`search-history` というスパンを手で作り、0.2秒待ちます。属性 `chat.question_length` も付けます
- 質問が `error` のときは、例外を投げて 500 を返します
- `OTEL_SERVICE_NAME` の値が、Application Insights のクラウド ロール名になります

### 6. クライアントから5回呼ぶ

```bash
OTEL_SERVICE_NAME=chat-client python client.py
```

5行が出ます。`error` の行だけ `500` で、ほかは `200` です。行の最後の `trace_id` は、その呼び出しのトレースの ID です。

- `client.py` は、1回の呼び出しを `ask` というスパンで囲み、その中で `requests` で API を呼びます。`requests` の呼び出しは、Distro が自動で集め、ヘッダー `traceparent` でトレースの ID を API に渡します
- Distro は、既定で1秒あたり5トレースを超えた分をサンプリングで捨てるので、1秒ずつ空けて呼んでいます

### 7. API を止める

```bash
kill %1
```

### 8. エンドツーエンドのトランザクションの詳細で見る（ポータル）

送ってから届くまで、数分かかります（試走では約5分）。5分ほど待ってから、ポータルで見ます。

1. ポータルの上の検索欄に `appi-ai200` と入れ、作った Application Insights を開きます
2. 左のメニューの［調査］から［検索］を開き、［過去 24 時間のすべてのデータを表示する］を押します。トレースが1本ずつ並びます。行の名前は、いちばん外側のスパンの `ask` です。`2 failed` と出た行（`error` を送った呼び出し）を選びます
3. エンドツーエンドのトランザクションの詳細が開きます。1つのトレースの中に、`ask` → `GET /answer`（依存関係）→ `GET /answer`（要求）→ `search-history` が、時間の帯で並びます。2つの `GET /answer` の行の頭には、どちらも `localhost:5000` と出ます。上の行（斜線の帯）が `chat-client` からの呼び出し、下の行が `chat-api` が受けた要求です。例外の `ValueError` も、同じトレースに出ます
4. `search-history` を選び、右の欄を下へスクロールすると、Custom Properties に、付けた属性 `chat.question_length` が出ます（質問が `error` なので `5`）

見つからないときは、数分待ってから画面を更新してください。

- ［検索］の画面は、上に［Leave Preview］が出る新しい表示で確かめました。従来の表示では、画面の名前や並びが違うことがあります
- 一覧には、`ask` のほかに、`GET /AzMonSDKDynamicConfiguration`・`GET /AzMonSDKDynamicConfigurationChanges`・`GET /metadata/instance/compute` のトレースも並びます。どれも Distro 自身が行う呼び出しで、自分のコードの呼び出しではありません。`metadata` は、Azure の VM の上で動いているかを確かめるためと見られる呼び出しです。Codespaces で試したときは、応答コード 200 で返りました。手元の PC など VM の外では接続のエラーになり、例外として残ることがあります
- トレース ID が `0` だけの `ModuleNotFoundError` の行も出ます。中の例外の文は `Exception occurred when instrumenting: openai.` です。`openai` のライブラリを入れていないので、Distro がその計装に失敗した記録です。このハンズオンの動きには関係しません

### 9. 後片付け

L6-6 でも、このワークスペースと Application Insights を使います。続けて進むなら、ここでは何も消さずに L6-6 へ進みます。

ここで終えるときは、リソースグループを削除して、`ai_` で始まるリソースグループができていないことを確かめます。

```bash
az group delete --name $RG --yes
az group exists --name $RG
az group list --query "[?starts_with(name, 'ai_')].name" -o tsv
```

`false` と出て、最後のコマンドで何も出なければ、片付けは終わりです。
