# L5-3 Event Grid でイベントを流す

このレクチャーでは、Azure Event Grid のカスタム トピックを作り、文書がアップロードされたことを表すカスタム イベントを発行します。イベント サブスクリプションで、subject が `/docs/` で始まるイベントだけを、L5-2 で作った Service Bus の名前空間のキューに届けます。最後に、届け先が受け付けない間に発行したイベントが、再試行で、あとから届くことを見ます。

- 作るもの: Event Grid のカスタム トピック 1つ、Service Bus のキュー 1つ（`doc-events`。L5-2 の名前空間の中）
- L5-2 の名前空間（`rg-ai200-connect` の中）を使います。L5-2 を終えてから進んでください
- Event Grid のカスタム トピックは、操作の数に応じた料金です。料金はリージョンで変わるので、料金のページで確かめてください
- 待ち時間があります。手順8で、再試行で届くまで10分ほど待ちます
- コードは [events.py](events.py) です

## 前提

- L5-2 を終えていて、Service Bus の名前空間が残っていること
- L5-1 の座学で、push 配信、イベント サブスクリプション、フィルター、再試行を見ていること

### 1. 変数を決める

```bash
cd 05_connect/L5-3_eventgrid
RG=rg-ai200-connect
LOCATION=japaneast
SUFFIX=<L5-2 の手順1で表示された数字>
SB=sb-ai200-$SUFFIX
TOPIC=eg-ai200-$SUFFIX
```

L5-2 と同じターミナルで続けているなら、`SUFFIX=` の行は不要です（変数が残っています）。

`cd` の行は、リポジトリの直下から打つときの形です。L5-2 のフォルダから続けているときは、`cd ../L5-3_eventgrid` で移ります。

### 2. 事前準備：パッケージと、リソース プロバイダー

```bash
pip install -r requirements.txt
az provider show --namespace Microsoft.EventGrid --query registrationState -o tsv
```

- パッケージは3つです。`azure-eventgrid` が Event Grid にイベントを送るクライアント、`azure-servicebus` がキューから受け取るクライアント、`azure-identity` がサインインした資格情報を使うためのライブラリです
- サブスクリプションで初めて Event Grid を使うときは、リソース プロバイダーの登録が要ることがあります。`Registered` と出れば、そのまま進みます。`NotRegistered` と出たら、`az provider register --namespace Microsoft.EventGrid` を実行し、`Registered` になるまで待ちます

### 3. 届け先のキューを作る

```bash
az servicebus queue create --name doc-events --namespace-name $SB --resource-group $RG -o none
```

### 4. カスタム トピックを作る

```bash
az eventgrid topic create --name $TOPIC --resource-group $RG --location $LOCATION \
  --input-schema cloudeventschemav1_0 --identity systemassigned \
  --query "{inputSchema:inputSchema, identity:identity.type, state:provisioningState}" -o yaml
```

1分ほどで `state: Succeeded` と出ます。

- `--input-schema cloudeventschemav1_0`: このトピックが受け付けるイベントの形を、CloudEvents 1.0 にします。トピックを作るときに決めます
- `--identity systemassigned`: トピックに、システム割り当てのマネージド ID を付けます。L5-2 の名前空間は SAS での接続を止めているので、イベントは、このマネージド ID でキューに届けます
- 引数 `--identity` には、今後の版で削除される予告と、プレビューであることの WARNING が2行出ます。今の版では、この引数で ID が付きます

### 5. トピックのマネージド ID に、キューへ送るロールを割り当てる

```bash
TOPIC_PID=$(az eventgrid topic show --name $TOPIC --resource-group $RG --query identity.principalId -o tsv)
QUEUE_ID=$(az servicebus queue show --name doc-events --namespace-name $SB --resource-group $RG --query id -o tsv)
az role assignment create --assignee-object-id $TOPIC_PID --assignee-principal-type ServicePrincipal \
  --role "Azure Service Bus Data Sender" --scope $QUEUE_ID -o none
```

トピックのマネージド ID に、キュー `doc-events` へメッセージを送るロール（Azure Service Bus Data Sender）を割り当てます。範囲はこのキューだけです。

### 6. イベント サブスクリプションを作る

```bash
TOPIC_ID=$(az eventgrid topic show --name $TOPIC --resource-group $RG --query id -o tsv)
az eventgrid event-subscription create --name docs-to-queue --source-resource-id $TOPIC_ID \
  --delivery-identity systemassigned --delivery-identity-endpoint-type servicebusqueue \
  --delivery-identity-endpoint $QUEUE_ID --event-delivery-schema cloudeventschemav1_0 \
  --subject-begins-with /docs/ --max-delivery-attempts 10 --event-ttl 120 \
  --query "{subjectBeginsWith:filter.subjectBeginsWith, retryPolicy:retryPolicy, state:provisioningState}" -o yaml
```

- `--delivery-identity` で始まる3つ: 届け先（キュー）と、届けるときにトピックのマネージド ID を使うことを指定します。プレビューの引数なので、WARNING が出ます
- `--subject-begins-with /docs/`: subject が `/docs/` で始まるイベントだけを届けます
- `--max-delivery-attempts 10 --event-ttl 120`: 届かないときの再試行を、10回か120分の、先に尽きたほうで止めます（既定は30回と1440分）
- 手順5のロールが無いと、ここで `Managed Identity Authorization Error` と出て、作れません。そのときは1〜2分待ってからやり直してください

### 7. イベントを発行して、キューで受け取る

```bash
MY_ID=$(az ad signed-in-user show --query id -o tsv)
az role assignment create --assignee-object-id $MY_ID --assignee-principal-type User \
  --role "EventGrid Data Sender" --scope $TOPIC_ID -o none
export EVENTGRID_ENDPOINT=$(az eventgrid topic show --name $TOPIC --resource-group $RG --query endpoint -o tsv)
export SERVICEBUS_NAMESPACE=$SB
python events.py publish
python events.py receive
```

- トピックにイベントを送る自分に、EventGrid Data Sender のロールを割り当てます。権限のエラーが出たら、1〜2分待ってからやり直してください
- `publish` で、3件のイベントを発行します。subject は `/docs/manual.pdf`、`/images/logo.png`、`/docs/faq.txt` です
- `receive` で、キュー `doc-events` に届いたイベントを受け取ります。届くのは、`/docs/` で始まる2件だけです

### 8. 届け先が受け付けない間のイベントが、再試行で届くのを見る

```bash
az servicebus queue update --name doc-events --namespace-name $SB --resource-group $RG --status SendDisabled -o none
python events.py publish
python events.py receive
```

キューを `SendDisabled`（送信を受け付けない）にしてから発行します。Event Grid はキューに届けられないので、`receive` では0件です。

2分ほど待ってから、配信に失敗した数を見ます。

```bash
az monitor metrics list --resource $TOPIC_ID --metric DeliveryAttemptFailCount \
  --interval PT1M --offset 15m --aggregation Total \
  --query 'value[0].timeseries[0].data[?total > `0`].{time:timeStamp, total:total}' -o table
```

キューを元に戻します。

```bash
az servicebus queue update --name doc-events --namespace-name $SB --resource-group $RG --status Active -o none
```

再試行の間隔は、10秒、30秒、1分、5分、10分と延びていきます。届くまでに10分を超えることもあるので、発行してから10分ほど待ってから受け取ります。届いていなければ、数分待ってからもう一度受け取ります。

```bash
python events.py receive
```

キューを止めていた間に発行した2件が、再試行で届いています。

### 9. 後片付け

L5-5 でも、L5-2 の名前空間を使います。続けて進むなら、ここでは何も消さずに L5-5 へ進みます。

ここで終えるときは、リソースグループごと削除します。

```bash
az group delete --name $RG --yes --no-wait
az group exists --name $RG
```

削除には数分かかります。しばらくしてから `az group exists` を実行し、`false` と出れば消えています。
