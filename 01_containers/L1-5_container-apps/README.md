# L1-5 Container Apps にデプロイし、リビジョンと KEDA を試す

このレクチャーでは、第1章のサンプルアプリを Azure Container Apps で動かします。v1 と v2 の2つのリビジョンにトラフィックを分けて、答えたバージョンを数えます。そのあと、Service Bus のキューにメッセージを送り、キューの件数に合わせてレプリカの数が増え、0 に戻るまでを数えます。

- 作るもの: リソースグループ 1つ（`rg-ai200-l1-5`）、ACR 1つ（Basic）、Container Apps の環境 1つ、コンテナー アプリ 2つ（Web アプリと worker）、Service Bus の名前空間 1つ（Basic）とキュー 1つ。最後に、リソースグループごと削除します
- リソースグループを消すまで、料金がかかることがあります。料金はリージョンや SKU で変わるので、料金のページで確かめてください
- 待ち時間が長い手順があります。環境の作成に約4分、レプリカが 0 に戻るまでに約5分、後片付けの削除に20〜30分かかります
- サンプルアプリは [../app](../app) です。Web アプリ（`app.py`）は、`/` で、イメージのバージョンと、答えたコンテナーのホスト名を返します。worker（`worker.py`）は、キューからメッセージを1件ずつ受け取って処理します。どちらも同じイメージに入っています

## 前提

- [L0-2](../../00_intro/L0-2_setup/README.md) の手順で、Azure にサインインしていること
- ロールを割り当てられる権限（サブスクリプションの所有者など）があること。手順4で、アプリの ID に ACR のロールを割り当てます
- L1-4 の座学で、リビジョン、トラフィックの分割、スケール ルールを見ていること（このハンズオンでは、その決まりを画面で確かめます）

### 1. 変数を決める

```bash
cd 01_containers/app
RG=rg-ai200-l1-5
LOCATION=japaneast
SUFFIX=$RANDOM
ACR_NAME=ai200acr$SUFFIX
ENV_NAME=ai200-env
APP=ai200-web
WORKER=ai200-worker
SB_NAME=ai200-sb-$SUFFIX
echo $SUFFIX
```

ACR と Service Bus の名前空間の名前は、Azure 全体で重ならない名前にします。`$RANDOM` で末尾に数字を付けています。

ターミナルを開き直すと変数は消えます。そのときは、表示された数字を `SUFFIX=` に入れて、手順1をやり直します。

### 2. 事前準備：拡張を入れ、イメージを作る

Container Apps のコマンドを最新にするため、Azure CLI の拡張 `containerapp` を入れます。リソース プロバイダーは、まだ登録していないサブスクリプションで登録が要ります（登録済みなら、すぐに終わります）。

```bash
az extension add --name containerapp --upgrade
az provider register --namespace Microsoft.App
az provider register --namespace Microsoft.OperationalInsights
az group create --name $RG --location $LOCATION --query properties.provisioningState -o tsv
az acr create --resource-group $RG --name $ACR_NAME --sku Basic --query "{loginServer:loginServer, mode:roleAssignmentMode}" -o table
az acr build --registry $ACR_NAME --image webapp:v1 --build-arg APP_VERSION=v1 .
az acr build --registry $ACR_NAME --image webapp:v2 --build-arg APP_VERSION=v2 .
```

`mode` の列が `LegacyRegistryPermissions` なら、手順4の AcrPull のロールが効きます。`az acr build` の最後に `Run ID: ... was successful` と出れば、ACR に `webapp:v1` と `webapp:v2` ができています。

### 3. Container Apps の環境を作る

```bash
az containerapp env create --name $ENV_NAME --resource-group $RG --location $LOCATION --logs-destination azure-monitor \
  --query "{state:properties.provisioningState, logs:properties.appLogsConfiguration.destination}" -o table
```

環境は、コンテナー アプリを囲む境界です。`--logs-destination azure-monitor` で、ログの送り先を Azure Monitor にします。`logs` の列に `azure-monitor` と出ます。作り終わるまで数分かかります。

- ログをあとから調べるには、診断設定で送り先（Log Analytics のワークスペースなど）を決めます。このハンズオンでは決めません。その場のログは、`az containerapp logs show` で見られます
- ログの送り先を Log Analytics に直接する `log-analytics` は、Learn で古い方式（legacy）とされ、Azure Monitor への切り替えが勧められています

### 4. Web アプリを作る

```bash
az containerapp create --name $APP --resource-group $RG --environment $ENV_NAME \
  --image $ACR_NAME.azurecr.io/webapp:v1 --revision-suffix v1 \
  --registry-server $ACR_NAME.azurecr.io --registry-identity system \
  --ingress external --target-port 8000 --min-replicas 1 \
  --query "{fqdn:properties.configuration.ingress.fqdn, revision:properties.latestRevisionName}" -o table
FQDN=$(az containerapp show --name $APP --resource-group $RG --query properties.configuration.ingress.fqdn -o tsv)
```

- `--registry-identity system` で、アプリにシステム割り当てのマネージド ID を付け、その ID で ACR からイメージを取ります。パスワードは使いません
- `--ingress external --target-port 8000` で、インターネットから届くようにし、アプリが待ち受ける 8000 番に渡します
- `--min-replicas 1` で、レプリカを常に1つ以上動かします。既定の 0 のままだと、しばらくアクセスが無いとレプリカが 0 になり、次の最初の答えが遅れることがある（コールド スタート）ので、このハンズオンでは 1 にします。レプリカが動いているあいだは、料金がかかることがあります
- `--revision-suffix v1` で、リビジョンの名前を `ai200-web--v1` にします。リビジョンの名前は、アプリの名前と suffix を `--` でつないだものです

アプリの ID に、ACR からの取得だけを許す AcrPull のロールが付いたことを確かめます。

```bash
PRINCIPAL_ID=$(az containerapp show --name $APP --resource-group $RG --query identity.principalId -o tsv)
ACR_ID=$(az acr show --name $ACR_NAME --query id -o tsv)
az role assignment list --assignee $PRINCIPAL_ID --scope $ACR_ID --query "[].roleDefinitionName" -o tsv
```

`AcrPull` と出ます。何も出ないときは、ロールを自分で付けてから、数分待って、リビジョンを再起動します。

```bash
az role assignment create --assignee-object-id $PRINCIPAL_ID --assignee-principal-type ServicePrincipal --role AcrPull --scope $ACR_ID -o none
az containerapp revision restart --name $APP --resource-group $RG --revision $APP--v1
```

アプリにアクセスします。

```bash
curl -s -m 10 https://$FQDN/
```

`"version":"v1"` が返ります。`host` は、答えたレプリカの名前で、先頭がリビジョンの名前（`ai200-web--v1`）です。作った直後は、答えが返るまで1分ほどかかることがあります。

### 5. 割合を固定してから、v2 のリビジョンを入れる

リビジョンのモードを multiple にして、トラフィックを v1 に 100% と固定してから、v2 のリビジョンを作ります。

```bash
az containerapp revision set-mode --name $APP --resource-group $RG --mode multiple -o tsv
az containerapp ingress traffic set --name $APP --resource-group $RG --revision-weight $APP--v1=100 -o table
az containerapp update --name $APP --resource-group $RG --image $ACR_NAME.azurecr.io/webapp:v2 --revision-suffix v2 --query properties.latestRevisionName -o tsv
az containerapp revision list --name $APP --resource-group $RG \
  --query "[].{name:name, running:properties.runningState, traffic:properties.trafficWeight}" -o table
```

- `set-mode` は、変えたあとのモード（`Multiple`）を返します
- 割合を固定しないと、トラフィックは「最新のリビジョンに 100%」のままなので、v2 の準備ができた時点で、すべて v2 に移ります
- 固定してから作ったので、v2 のトラフィックは 0 です。`running` が `Running` になるまで待ちます（1分ほど）

multiple のモードでは、リビジョンごとに URL があります。トラフィックが 0 の v2 を、その URL で先に試します。

```bash
V2_FQDN=$(az containerapp revision show --name $APP --resource-group $RG --revision $APP--v2 --query properties.fqdn -o tsv)
curl -s -m 10 https://$V2_FQDN/
```

`"version":"v2"` が返ります。

### 6. 80 対 20 に分けて、答えたバージョンを数える

```bash
az containerapp ingress traffic set --name $APP --resource-group $RG --revision-weight $APP--v1=80 $APP--v2=20 -o table
for i in $(seq 20); do curl -s -m 10 https://$FQDN/ | grep -o '"version":"v[0-9]"'; done | sort | uniq -c
```

20回のうち、v1 が 16回前後、v2 が 4回前後になります。割合はおおよそで、回ごとに少し変わります。

リビジョンの数を確かめます。

```bash
az containerapp revision list --name $APP --resource-group $RG --query "[].{name:name, traffic:properties.trafficWeight}" -o table
```

リビジョンは v1 と v2 の2つのままです。トラフィックの分割は、リビジョンの外の、アプリの設定なので、変えてもリビジョンは増えません。

### 7. v2 に切り替える

```bash
az containerapp ingress traffic set --name $APP --resource-group $RG --revision-weight $APP--v2=100 -o table
for i in $(seq 10); do curl -s -m 10 https://$FQDN/ | grep -o '"version":"v[0-9]"'; done | sort | uniq -c
```

答えは v2 だけになります。

### 8. Service Bus のキューを作る

```bash
az servicebus namespace create --name $SB_NAME --resource-group $RG --location $LOCATION --sku Basic --query "{sku:sku.name, state:provisioningState}" -o table
az servicebus queue create --name orders --namespace-name $SB_NAME --resource-group $RG --query name -o tsv
SB_CONN=$(az servicebus namespace authorization-rule keys list --name RootManageSharedAccessKey --namespace-name $SB_NAME --resource-group $RG --query primaryConnectionString -o tsv)
```

- Basic の価格レベルは、キューだけを使えます。このハンズオンはキューだけなので、Basic にします
- 接続文字列は、`SB_CONN` に入れて、画面に出しません

### 9. worker を作る

キューのメッセージの件数でスケールする worker を作ります。イメージは Web アプリと同じで、`python worker.py` で起動します。

```bash
az containerapp create --name $WORKER --resource-group $RG --environment $ENV_NAME \
  --image $ACR_NAME.azurecr.io/webapp:v1 \
  --registry-server $ACR_NAME.azurecr.io --registry-identity system \
  --command python --args worker.py \
  --secrets "sb-conn=$SB_CONN" \
  --env-vars SERVICEBUS_CONNECTION=secretref:sb-conn QUEUE_NAME=orders \
  --min-replicas 0 --max-replicas 5 \
  --scale-rule-name orders-queue --scale-rule-type azure-servicebus \
  --scale-rule-metadata queueName=orders namespace=$SB_NAME messageCount=5 \
  --scale-rule-auth connection=sb-conn \
  --query properties.latestRevisionName -o tsv
```

- `--secrets` で、接続文字列をアプリのシークレット `sb-conn` に入れます。環境変数には `secretref:sb-conn` と書いて、値の代わりにシークレットの名前を渡します
- スケール ルールの種類は `azure-servicebus` です。`messageCount=5` は、レプリカ 1つあたりのメッセージの数の目安です。`--scale-rule-auth` で、キューの件数を読むときにも同じシークレットを使います
- worker はイングレスを付けません。イングレスが無くても、カスタムのスケール ルールがあるので、キューにメッセージが来れば 0 から起きます

作った直後は、レプリカが 1つ動いています。0 になるまで、5分ほど待ちます。

```bash
az containerapp replica list --name $WORKER --resource-group $RG --query "length(@)" -o tsv
```

`0` と出たら、次に進みます。

### 10. メッセージを100件送って、レプリカの数を数える

メッセージを送るスクリプト [send.py](send.py) は、Service Bus のライブラリを使います。

```bash
pip install azure-servicebus==7.14.2
export SERVICEBUS_CONNECTION=$SB_CONN QUEUE_NAME=orders
python ../L1-5_container-apps/send.py 100
for i in $(seq 8); do
  echo "$(date +%T) replicas=$(az containerapp replica list --name $WORKER --resource-group $RG --query 'length(@)' -o tsv) queue=$(az servicebus queue show --name orders --namespace-name $SB_NAME --resource-group $RG --query countDetails.activeMessageCount -o tsv)"
  sleep 10
done
```

- `queue` はキューに残っているメッセージの件数、`replicas` は worker のレプリカの数です
- レプリカの数の目標は、100 ÷ 5 で 20 です。最大のレプリカ数を 5 にしたので、5 で止まります
- 5つのレプリカで処理するので、キューは1〜2分で空になります

### 11. 0 に戻るのを確かめる

キューが空になってから、約5分待つと、レプリカは 0 に戻ります。

```bash
for i in $(seq 12); do
  echo "$(date +%T) replicas=$(az containerapp replica list --name $WORKER --resource-group $RG --query 'length(@)' -o tsv)"
  sleep 30
done
```

`replicas=0` になったら止めて構いません（Ctrl+C）。worker のレプリカが 0 のあいだは、worker が使うリソースの料金はかかりません（Service Bus や ACR など、ほかのリソースの料金は別です）。

### 12. 後片付け

```bash
az group delete --name $RG --yes
az group exists --name $RG
```

`false` と出れば、削除できています。`az group delete` が終わってプロンプトが戻るまで、20〜30分かかることがあります。
