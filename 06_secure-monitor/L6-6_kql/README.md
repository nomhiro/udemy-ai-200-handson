# L6-6 KQL でログとメトリックを分析する

このレクチャーでは、L6-5 で Application Insights に送ったトレースを、KQL で調べます。Azure CLI から Log Analytics ワークスペースにクエリを送り、要求を絞る・数える・時間でまとめる・依存の呼び出しとつなぐ、の順に進めます。最後に、同じ要求の数を、メトリックとしても取り出します。

- L6-5 で作ったリソースグループ `rg-ai200-monitor` のワークスペースと Application Insights を使います。L6-5 を終えてから進んでください
- このレクチャーの最後に、リソースグループを削除します
- クエリはすべて `az monitor log-analytics query` で送ります。ポータルでワークスペースを開き、その［ログ］の画面に同じクエリを貼っても動きます（Application Insights の［ログ］では表と列の名前が違います）

## 前提

- L6-5 を終えていて、ワークスペースと Application Insights が残っていること
- L6-4 の座学で、KQL の形（表をパイプで流す）、summarize と bin、join、ログとメトリックの違いを見ていること

### 1. 変数を決める

```bash
cd 06_secure-monitor/L6-6_kql
RG=rg-ai200-monitor
SUFFIX=<L6-5 の手順1で表示された数字>
LAW=log-ai200-$SUFFIX
APPI=appi-ai200-$SUFFIX
az extension add --name log-analytics --upgrade --only-show-errors
WS=$(az monitor log-analytics workspace show --resource-group $RG --workspace-name $LAW --query customerId -o tsv)
```

- L6-5 と同じターミナルで続けているなら、`SUFFIX=` の行は不要です（変数が残っています）。`cd` の行は、リポジトリの直下から打つときの形です。L6-5 のフォルダから続けているときは、`cd ../L6-6_kql` で移ります
- `az monitor log-analytics query` は、`log-analytics` の拡張機能に入っています
- `az monitor log-analytics query` の `-w` に渡すのは、ワークスペースのリソース名ではなく、ワークスペースの ID（GUID）です。`customerId` で取り出して、画面には表示しません

### 2. 要求を並べる

```bash
az monitor log-analytics query -w $WS -o table --analytics-query "
AppRequests
| project TimeGenerated, AppRoleName, Name, ResultCode, Success, DurationMs
| order by TimeGenerated asc"
```

L6-5 で呼んだ5回が並びます。`AppRoleName` は `chat-api`、`ResultCode` は4つが `200`、1つが `500` で、その行だけ `Success` が `False` です。`DurationMs` が約200なのは、`search-history` の中で0.2秒待っているからです。

- 表の名前は、ワークスペースから見た名前（`AppRequests`）、時刻の列は `TimeGenerated` です
- `-o table` の表では、列が `project` に書いた順のままとは限らず並び替わり（`summarize` で作った `Count_` などの列は右端に出ることがあります）、`TableName`（`PrimaryResult`）の列が加わります。時刻は UTC です（末尾の `Z`。日本時間は9時間足します）
- 何も出ないときは、L6-5 で送ってから数分たっているかを確かめて、待ってからやり直してください

### 3. 失敗した要求だけに絞る

```bash
az monitor log-analytics query -w $WS -o table --analytics-query "
AppRequests
| where Success == false
| project TimeGenerated, Name, ResultCode, OperationId"
```

1行だけになります。`OperationId` は、この要求のトレースの ID です。L6-5 の手順6で `error` の行に表示された `trace_id` と同じ値です。

### 4. 応答コードごとに数える

```bash
az monitor log-analytics query -w $WS -o table --analytics-query "
AppRequests
| summarize count() by ResultCode"
```

`200` が4、`500` が1です。`count()` の列は、`Count_` と表示されます。

### 5. 時間でまとめる

```bash
az monitor log-analytics query -w $WS -o table --analytics-query "
AppRequests
| summarize count(), avg(DurationMs) by bin(TimeGenerated, 1m)"
```

5回は続けて数秒の間に呼んだので、たいてい1行にまとまります（`Count_` が5、`Avg_DurationMs` が約200。分の境目をまたぐと2行に分かれます）。`bin` で時刻を1分の幅に切りそろえてからまとめています。ポータルで実行するときは、最後に `| render timechart` を足すと、折れ線のグラフになります。

### 6. 依存の呼び出しを数える

```bash
az monitor log-analytics query -w $WS -o table --analytics-query "
AppDependencies
| summarize count() by AppRoleName, Name"
```

- `chat-client` の `ask`（手で作ったスパン）と `GET /answer`（`requests` の呼び出し）、`chat-api` の `search-history`（手で作ったスパン）が、5つずつ並びます。手で作ったスパンは、`AppDependencies` に入ります
- `GET /AzMonSDKDynamicConfiguration`・`GET /AzMonSDKDynamicConfigurationChanges`・`GET /metadata/instance/compute` は、Distro 自身が行った呼び出しです（L6-5 の手順8）。試したときは、`chat-api` から1つずつ出ました

### 7. 失敗した要求と、同じ操作の呼び出しをつなぐ

```bash
az monitor log-analytics query -w $WS -o table --analytics-query "
AppRequests
| where Success == false
| join kind=inner (AppDependencies) on OperationId
| project OperationId, Name1, AppRoleName1, DurationMs1"
```

失敗した1回のトレースの中の3つの呼び出し（`ask`・`GET /answer`・`search-history`）が並びます。`OperationId` でつなぐと、失敗した1回の操作の中で、どこで時間がかかったかが分かります。左の表と同じ名前の列は、右の表のほうに、名前の後ろに `1` が付きます。

- `kind=inner` を書かないと、既定の `innerunique` になり、左の表で同じ `OperationId` の行が重なっていると、先に1行に減らしてからつなぎます。左の重なった行も残してつなぎたいときは、`kind=inner` を書きます。どちらも、右の表に一致しない行は残りません

### 8. メトリックで同じ数を取り出す

メトリックは、ログとは別の格納先に入ります。Distro は、要求の数などのメトリック（標準メトリック）を、プロセスの中で集計してから、定期的に送ります。そのため、呼んだ直後に API を止めると、メトリックが送られないことがあります。ここでは、API を2分ほど動かしたままにして、もう一度5回呼びます。

```bash
export APPLICATIONINSIGHTS_CONNECTION_STRING=$(az monitor app-insights component show --app $APPI --resource-group $RG --query connectionString -o tsv)
OTEL_SERVICE_NAME=chat-api python ../L6-5_opentelemetry/api.py &
sleep 5
OTEL_SERVICE_NAME=chat-client python ../L6-5_opentelemetry/client.py
sleep 120
kill %1
```

5行が出たあと、2分待ってから API を止めます。続けて、Application Insights のメトリックを取ります。

```bash
APPI_ID=$(az monitor app-insights component show --app $APPI --resource-group $RG --query id -o tsv)
az monitor metrics list --resource $APPI_ID --metrics requests/count --interval PT1M --offset 1h --aggregation Count \
  --query 'value[0].timeseries[0].data[?count > `0`].{time:timeStamp, count:count}' -o table
az monitor metrics list --resource $APPI_ID --metrics requests/failed --interval PT1M --offset 1h --aggregation Count \
  --query 'value[0].timeseries[0].data[?count > `0`].{time:timeStamp, count:count}' -o table
```

- `requests/count` は、いま呼んだ時刻（またはその次の分）の1分の区間に `5.0`、`requests/failed` は `1.0` と出ます。時刻は UTC です
- L6-5 で API を止める前にメトリックが送られていて、それが直近1時間の中なら、L6-5 で呼んだ時刻の区間にも同じ値が出ます（表が2行になります）
- `--interval PT1M` は1分ごと、`--offset 1h` は直近1時間、`--aggregation Count` は区間の中の件数です。`--query` で、件数が0より大きい区間だけを表示しています
- 何も出ないときは、1分ほど待ってからやり直してください
- `az monitor metrics list` は Azure CLI の本体のコマンドで、拡張機能は要りません。KQL でログと並べて調べたいときは、診断設定でメトリックをワークスペースに送ります（このハンズオンでは使いません）

### 9. 後片付け

リソースグループを削除して、`ai_` で始まるリソースグループができていないことを確かめます。

```bash
az group delete --name $RG --yes
az group exists --name $RG
az group list --query "[?starts_with(name, 'ai_')].name" -o tsv
```

`false` と出て、最後のコマンドで何も出なければ、片付けは終わりです。
