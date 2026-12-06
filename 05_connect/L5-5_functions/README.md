# L5-5 Functions でサーバーレス API を作り、デプロイする

このレクチャーでは、注文を受け付ける API を Azure Functions で作り、Flex Consumption プランの関数アプリにデプロイします。API は HTTP トリガーで呼ばれ、出力バインドで、L5-2 の Service Bus のキュー `orders` に注文を入れます。最後に、L5-2 の受信側のプログラムで、その注文を処理します。

- 作るもの: ストレージ アカウント 1つ、関数アプリ 1つ（Flex Consumption）。関数アプリと一緒に、Application Insights とプランもできます
- Application Insights のデータの置き場（Log Analytics ワークスペース）は、`rg-ai200-connect` ではなく、`DefaultResourceGroup-<リージョンの略号>` という別のリソースグループにできることがあります。手順9で確かめます
- L5-2 の名前空間（`rg-ai200-connect` の中）を使います。L5-2 を終えてから進んでください
- 第5章の最後のハンズオンなので、手順9でリソースグループごと削除します
- Flex Consumption は、実行した分に応じた料金です。料金はリージョンで変わるので、料金のページで確かめてください
- コードは [function_app.py](function_app.py) と [host.json](host.json) です

## 前提

- L5-2 を終えていて、Service Bus の名前空間とキュー `orders` が残っていること
- L5-4 の座学で、トリガーとバインド、ホスティング プラン、アプリ設定、デプロイを見ていること

### 1. 変数を決める

```bash
cd 05_connect/L5-5_functions
RG=rg-ai200-connect
LOCATION=japaneast
SUFFIX=<L5-2 の手順1で表示された数字>
SB=sb-ai200-$SUFFIX
ST=stai200$SUFFIX
APP=func-ai200-$SUFFIX
```

L5-2・L5-3 と同じターミナルで続けているなら、`SUFFIX=` の行は不要です。

`cd` の行は、リポジトリの直下から打つときの形です。L5-3 のフォルダから続けているときは、`cd ../L5-5_functions` で移ります。ストレージ アカウントの名前は、小文字と数字だけで、Azure 全体で重ならない名前にします。

### 2. 事前準備：Azure Functions Core Tools を入れる

```bash
curl -sSL https://packages.microsoft.com/keys/microsoft.asc | gpg --dearmor | sudo tee /etc/apt/trusted.gpg.d/microsoft.gpg > /dev/null
. /etc/os-release
echo "deb [arch=amd64] https://packages.microsoft.com/debian/${VERSION_ID}/prod ${VERSION_CODENAME} main" | sudo tee /etc/apt/sources.list.d/dotnetdev.list > /dev/null
sudo apt-get update -qq
sudo apt-get install -y -qq azure-functions-core-tools-4
func --version
```

Core Tools は、関数をローカルで動かしたり、Azure にデプロイしたりするコマンド（`func`）です。Ubuntu・Debian（Codespaces を含む）では、Microsoft のパッケージのリポジトリを足してから、APT で入れます。ほかの OS の入れ方は、Learn の「Develop Azure Functions locally by using Core Tools」を見てください。最後に `4.` で始まる版が出れば入っています。

### 3. ストレージ アカウントと関数アプリを作る

```bash
az storage account create --name $ST --resource-group $RG --location $LOCATION \
  --sku Standard_LRS --allow-blob-public-access false -o none
az functionapp create --name $APP --resource-group $RG --storage-account $ST \
  --flexconsumption-location $LOCATION --runtime python --runtime-version 3.12 --only-show-errors -o none
az functionapp show --name $APP --resource-group $RG \
  --query "{state:properties.state, host:properties.defaultHostName}" -o yaml
```

- 関数アプリには、ストレージ アカウントが要ります。Flex Consumption でも同じです
- `--flexconsumption-location` を付けると、Flex Consumption プランの関数アプリになります。サーバーレスで動かすときに勧められているプランです
- 作成には1分ほどかかります。Application Insights も一緒にでき、関数アプリにつながります
- `--only-show-errors` で、作成の途中の案内を表示しません。案内に出る Application Insights の URL には、サブスクリプションの ID が入るためです

### 4. マネージド ID・ロール・アプリ設定

```bash
APP_PID=$(az functionapp identity assign --name $APP --resource-group $RG --query principalId -o tsv)
SB_ID=$(az servicebus namespace show --name $SB --resource-group $RG --query id -o tsv)
az role assignment create --assignee-object-id $APP_PID --assignee-principal-type ServicePrincipal \
  --role "Azure Service Bus Data Sender" --scope $SB_ID -o none
az functionapp config appsettings set --name $APP --resource-group $RG \
  --settings ServiceBusConnection__fullyQualifiedNamespace=$SB.servicebus.windows.net \
  --query "[?name=='ServiceBusConnection__fullyQualifiedNamespace'].name" -o tsv
```

- 関数アプリに、システム割り当てのマネージド ID を付け、Service Bus にメッセージを送るロール（Azure Service Bus Data Sender）を割り当てます
- アプリ設定 `ServiceBusConnection__fullyQualifiedNamespace` に、名前空間のホスト名を入れます。出力バインドの `connection="ServiceBusConnection"` が、この設定を読み、マネージド ID で接続します（ID ベースの接続）。接続文字列やキーは使いません

### 5. コードを読む

- [function_app.py](function_app.py): Python の v2 プログラミング モデルです
  - `func.FunctionApp(http_auth_level=func.AuthLevel.FUNCTION)`: HTTP トリガーの認可レベルを `function` にします。呼ぶときに関数キーが要ります
  - `@app.route(route="orders", methods=["POST"])`: HTTP トリガーです。URL は `/api/orders` になります
  - `@app.service_bus_queue_output(...)`: 出力バインドです。`msg.set(...)` で渡した文字列が、キュー `orders` にメッセージとして入ります。Service Bus のクライアントのコードは書きません
  - 金額が正の数でなければ 400、正しければ注文の ID を付けて 202 を返します
- [host.json](host.json): 関数アプリ全体の設定です。`extensionBundle` で、Service Bus のバインドを含む拡張機能のバンドルを使います

### 6. デプロイする

```bash
func azure functionapp publish $APP --python
```

- コードをまとめて関数アプリに送ります。Python の場合は、requirements.txt に書いたライブラリを Azure 側で入れるビルド（リモート ビルド）が行われます。1〜2分かかります
- `--python` は、このフォルダに `local.settings.json` が無いので、言語を指定するために付けます
- 最後に `Invoke url: https://<関数アプリ名>.azurewebsites.net/api/orders` と出れば、デプロイできています

### 7. API を呼ぶ

```bash
URL=https://$APP.azurewebsites.net/api/orders
curl -s -w "\nHTTP %{http_code}\n" -X POST $URL -H "Content-Type: application/json" -d '{"amount": 4500}'
KEY=$(az functionapp function keys list --name $APP --resource-group $RG --function-name create_order --query default -o tsv)
curl -s -w "\nHTTP %{http_code}\n" -X POST "$URL?code=$KEY" -H "Content-Type: application/json" -d '{"amount": 4500}'
curl -s -w "\nHTTP %{http_code}\n" -X POST $URL -H "x-functions-key: $KEY" -H "Content-Type: application/json" -d '{"amount": -1}'
```

- キーを付けずに呼ぶと `HTTP 401` です。認可レベルが `function` なので、関数キーが要ります
- `?code=` に関数キーを付けると `HTTP 202` で、`{"accepted": "f-xxxxxx"}` のように、注文の ID が返ります
- キーは `x-functions-key` ヘッダーでも渡せます。金額が -1 の注文は `HTTP 400` です

### 8. キューに入った注文を、L5-2 の受信側で処理する

```bash
cd ../L5-2_servicebus
export SERVICEBUS_NAMESPACE=$SB
python orders.py process
cd ../L5-5_functions
```

関数がキュー `orders` に入れた注文（`f-` で始まる ID）が、L5-2 の受信側で処理されます。

### 9. 後片付け

第5章で作ったものを、リソースグループごと削除します。

```bash
az group delete --name $RG --yes --no-wait
az group exists --name $RG
```

削除には数分かかります。しばらくしてから `az group exists` を実行し、`false` と出れば消えています。

Application Insights のデータの置き場（Log Analytics ワークスペース）が、別のリソースグループにできていないかを確かめます。

```bash
az monitor log-analytics workspace list --query "[?starts_with(name,'DefaultWorkspace')].{resourceGroup:resourceGroup, created:createdDate}" -o table
```

- 何も出なければ、確かめることはありません
- 出たら、`created`（作成日時）を見ます。前からあったものは、ほかのリソースが使っていることがあるので残します
- この講座の手順3でできたもので、ほかで使っていなければ、そのワークスペースだけを削除してかまいません（Azure Portal で `DefaultResourceGroup-…` のリソースグループを開き、`DefaultWorkspace-` で始まるワークスペースを選んで削除します）。リソースグループには、ほかのワークスペースが入っていることがあるので、リソースグループごとは消しません
- ワークスペースの名前にはサブスクリプションの ID が入るので、上のコマンドでは名前を表示していません
