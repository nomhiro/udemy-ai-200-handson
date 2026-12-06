# L5-2 Service Bus で処理を受け渡す

このレクチャーでは、Azure Service Bus の名前空間を作り、注文のメッセージをキューで受け渡します。受信側は、正しい注文を処理して完了にし、金額が不正な注文を、理由を付けて配信不能キューに移します。処理に失敗し続けるメッセージが、最大配信数の回数に達すると配信不能キューに移されることも見ます。最後に、トピックとサブスクリプションの規則で、届く注文を分けます。

- 作るもの: リソースグループ 1つ（`rg-ai200-connect`）、Service Bus の名前空間 1つ（Standard）
- この名前空間は、L5-3・L5-5 でも使います。続けて進むなら、手順9の削除はしないで残してください
- Service Bus の Standard は、トピックを使える価格レベルです。料金はリージョンで変わるので、料金のページで確かめてください
- コードは [orders.py](orders.py) です

## 前提

- [L0-2](../../00_intro/L0-2_setup/README.md) の手順で、Azure にサインインしていること
- L5-1 の座学で、キュー、PeekLock、配信不能キュー、トピックと規則を見ていること

### 1. 変数を決める

```bash
cd 05_connect/L5-2_servicebus
RG=rg-ai200-connect
LOCATION=japaneast
SUFFIX=$RANDOM
SB=sb-ai200-$SUFFIX
echo $SUFFIX
```

名前空間の名前は、Azure 全体で重ならない名前にします。`$RANDOM` で末尾に数字を付けています。ターミナルを開き直すと変数は消えます。そのときは、表示された数字を `SUFFIX=` に入れて、手順1をやり直します。

### 2. 事前準備：パッケージを入れる

```bash
pip install -r requirements.txt
```

パッケージは2つです。`azure-servicebus` が Service Bus のクライアント、`azure-identity` がサインインした資格情報を使うためのライブラリです。

### 3. リソースグループと名前空間を作る

```bash
az group create --name $RG --location $LOCATION -o none
az servicebus namespace create --name $SB --resource-group $RG --location $LOCATION \
  --sku Standard --disable-local-auth true \
  --query "{sku:sku.name, disableLocalAuth:disableLocalAuth, state:provisioningState}" -o yaml
```

1分ほどで `state: Succeeded` と出ます。

- `--sku Standard`: キューに加えて、トピックとサブスクリプションを使える価格レベルです。Basic ではトピックを使えません
- `--disable-local-auth true`: 共有アクセス署名（SAS）での接続を止めて、Microsoft Entra ID だけで接続するようにします

### 4. キューを作る

```bash
az servicebus queue create --name orders --namespace-name $SB --resource-group $RG \
  --max-delivery-count 3 --lock-duration PT30S \
  --query "{maxDeliveryCount:maxDeliveryCount, lockDuration:lockDuration, deadLetteringOnMessageExpiration:deadLetteringOnMessageExpiration}" -o yaml
```

- `--max-delivery-count 3`: 最大配信数です。完了されないまま、この回数だけ配信されると、メッセージは配信不能キューに移されます。既定は10ですが、動きを見やすくするため3にします
- `--lock-duration PT30S`: PeekLock で受け取ったときのロックの期間（30秒）です。既定は1分です
- `deadLetteringOnMessageExpiration` が `false` なのは、期限切れのメッセージを配信不能キューに移す設定が、オフだからです

### 5. 自分にロールを割り当てる

```bash
MY_ID=$(az ad signed-in-user show --query id -o tsv)
SB_ID=$(az servicebus namespace show --name $SB --resource-group $RG --query id -o tsv)
az role assignment create --assignee-object-id $MY_ID --assignee-principal-type User \
  --role "Azure Service Bus Data Owner" --scope $SB_ID -o none
export SERVICEBUS_NAMESPACE=$SB
```

- 名前空間を作っただけでは、メッセージを送ったり受け取ったりする権限はありません。Azure Service Bus Data Owner のロールで、送信・受信・管理のすべてを許可します
- ロールが効くまで、1〜2分かかることがあります。このあとの手順で権限のエラーが出たら、少し待ってからやり直してください
- `SERVICEBUS_NAMESPACE` は、orders.py が接続先を知るための環境変数です

### 6. 注文を送って、処理する

```bash
python orders.py send
az servicebus queue show --name orders --namespace-name $SB --resource-group $RG \
  --query "countDetails.{active:activeMessageCount, deadLetter:deadLetterMessageCount}" -o yaml
python orders.py process
```

- `send` で、注文を4件送ります。o2 だけは金額がマイナスです
- `countDetails` で、キューにある件数（`active`）と、配信不能キューの件数（`deadLetter`）を見ます。`active: 4` です
- `process` は、PeekLock で受け取り、正しい注文は `complete` で完了にします。金額が不正な o2 は、`dead_letter` で、理由 `InvalidAmount` を付けて配信不能キューに移します

### 7. 処理に失敗し続けるメッセージ

```bash
python orders.py send-one
python orders.py fail
python orders.py dlq
az servicebus queue show --name orders --namespace-name $SB --resource-group $RG \
  --query "countDetails.{active:activeMessageCount, deadLetter:deadLetterMessageCount}" -o yaml
```

- `send-one` で、注文 o5 を1件送ります
- `fail` は、受け取っても処理を終えずに、`abandon` でキューに戻すことを繰り返します。3回目の受信のあと、4回目には「キューにメッセージがありません」と出ます。3回配信されても完了しなかったので、Service Bus が配信不能キューに移したためです
- `dlq` で、配信不能キューのメッセージを、取り出さずに見ます。o2 は `InvalidAmount`、o5 は `MaxDeliveryCountExceeded` です
- 配信不能キューのメッセージは、自動では消えません。`deadLetter: 2` のまま残ります

### 8. トピックとサブスクリプションで、届く注文を分ける

```bash
az servicebus topic create --name order-events --namespace-name $SB --resource-group $RG -o none
az servicebus topic subscription create --name all --topic-name order-events --namespace-name $SB --resource-group $RG -o none
az servicebus topic subscription create --name large --topic-name order-events --namespace-name $SB --resource-group $RG -o none
az servicebus topic subscription rule create --name large-orders --subscription-name large \
  --topic-name order-events --namespace-name $SB --resource-group $RG \
  --filter-sql-expression "amount >= 10000" -o none
az servicebus topic subscription rule list --subscription-name large --topic-name order-events \
  --namespace-name $SB --resource-group $RG --query "[].{name:name, sql:sqlFilter.sqlExpression}" -o table
python orders.py topic-send
python orders.py topic-receive
```

- サブスクリプション `all` には規則を足さないので、作ったときの既定の規則（すべてのメッセージを通す）のままです
- `large` には、SQL フィルター `amount >= 10000` の規則を足します。`rule list` を見ると、`large-orders` だけになっています
- フィルターが見るのは、メッセージのプロパティです。orders.py は、金額を本文の JSON に加えて、ユーザー定義のプロパティ `amount` にも入れて送っています
- `topic-send` で3件（3000・12000・500）を送ると、`all` には3件、`large` には12000の1件だけが届きます

### 9. 後片付け

L5-3・L5-5 でも、この名前空間を使います。続けて進むなら、ここでは何も消さずに L5-3 へ進みます。

ここで終えるときは、リソースグループごと削除します。

```bash
az group delete --name $RG --yes --no-wait
az group exists --name $RG
```

削除には数分かかります。しばらくしてから `az group exists` を実行し、`false` と出れば消えています。
