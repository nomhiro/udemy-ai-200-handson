# L1-3 App Service にコンテナーをデプロイする

このレクチャーでは、第1章のサンプルアプリのイメージを、Azure App Service で動かします。イメージは、ACR の管理者ユーザーを使わずに、アプリのマネージド ID で取得します。アプリ設定で環境変数を渡し、シークレットは Key Vault 参照で渡します。

- 作るもの: リソースグループ 1つ（`rg-ai200-l1-3`）、ACR 1つ（Basic）、App Service プラン 1つ（Linux・B1）、Web アプリ 1つ、Key Vault 1つ。最後に、リソースグループごと削除し、Key Vault を完全に消します
- リソースグループを消すまで、料金がかかることがあります。料金はリージョンや SKU で変わるので、料金のページで確かめてください
- 手元に Docker が無くても進められます。イメージのビルドは ACR の上で動きます
- サンプルアプリは [../app](../app) です。`/` にアクセスすると、環境変数 `GREETING` の文、イメージのバージョン、コンテナーのホスト名、`API_KEY` が渡されたかどうかを返します

## 前提

- [L0-2](../../00_intro/L0-2_setup/README.md) の手順で、Azure にサインインしていること
- [L1-2](../L1-2_acr/README.md) を終えていること（ACR は消してあって構いません。手順2で作り直します）

### 1. 変数を決める

```bash
cd 01_containers/app
RG=rg-ai200-l1-3
LOCATION=japaneast
SUFFIX=$RANDOM
ACR_NAME=ai200acr$SUFFIX
APP_NAME=ai200-app-$SUFFIX
KV_NAME=ai200-kv-$SUFFIX
echo $SUFFIX
```

ACR・Web アプリ・Key Vault の名前は、Azure 全体で重ならない名前にします。`$RANDOM` で末尾に数字を付けています。

ターミナルを開き直すと変数は消えます。そのときは、表示された数字を `SUFFIX=` に入れて、手順1をやり直します。

Windows の Git Bash で進めるときは、先に `export MSYS_NO_PATHCONV=1` を実行します。`--scope` や `az rest` の URL に渡すリソースの ID（`/subscriptions/...`）が、Windows のパスに書き換えられるのを防ぎます。Codespaces では要りません。

### 2. 事前準備：ACR を作り、イメージを作り直す

L1-2 と同じイメージを作ります。

```bash
az group create --name $RG --location $LOCATION --query properties.provisioningState -o tsv
az acr create --resource-group $RG --name $ACR_NAME --sku Basic --query "{loginServer:loginServer, adminUserEnabled:adminUserEnabled}" -o table
az acr build --registry $ACR_NAME --image webapp:v1 --build-arg APP_VERSION=v1 .
```

最後に `Run ID: ... was successful` と出れば、ACR に `webapp:v1` ができています。`adminUserEnabled` は `False` のままにします。

### 3. 事前準備：Key Vault にシークレットを置く

Key Vault の作り方と権限は、第6章で詳しく扱います。ここでは、アプリに渡すシークレットを1つ置くだけにします。

```bash
az keyvault create --name $KV_NAME --resource-group $RG --location $LOCATION --enable-rbac-authorization true --query "{name:name, rbac:properties.enableRbacAuthorization}" -o table
KV_ID=$(az keyvault show --name $KV_NAME --query id -o tsv)
MY_ID=$(az ad signed-in-user show --query id -o tsv)
az role assignment create --assignee-object-id $MY_ID --assignee-principal-type User --role "Key Vault Secrets Officer" --scope $KV_ID -o none
az keyvault secret set --vault-name $KV_NAME --name api-key --value "$(openssl rand -hex 16)" -o none
```

- 自分に「Key Vault Secrets Officer」のロールを付けて、シークレットを書けるようにしています
- シークレットの値は、`openssl rand` で作った乱数です。`-o none` で、値を画面に出しません
- 最後のコマンドが `Forbidden` で失敗したら、ロールが行き渡るまで1〜5分待って、もう一度実行します

### 4. App Service プランを作る

```bash
az appservice plan create --name plan-ai200-l1-3 --resource-group $RG --is-linux --sku B1 --query "{name:name, sku:sku.name, kind:kind}" -o table
```

App Service プランは、アプリを動かすマシンの大きさを決めます。このイメージは Linux のコンテナーなので、Linux のプランにします。

### 5. Web アプリを作る（マネージド ID で ACR から取得する）

```bash
ACR_ID=$(az acr show --name $ACR_NAME --query id -o tsv)
az webapp create --resource-group $RG --plan plan-ai200-l1-3 --name $APP_NAME \
  --container-image-name $ACR_NAME.azurecr.io/webapp:v1 \
  --assign-identity '[system]' --role AcrPull --scope $ACR_ID \
  --acr-use-identity --acr-identity '[system]' \
  --query "{name:name, state:state, host:defaultHostName}" -o table
```

- `--container-image-name`: 動かすイメージです（`<ACR の名前>.azurecr.io/webapp:v1`）
- `--assign-identity '[system]'`: アプリに、システム割り当てのマネージド ID を付けます
- `--role AcrPull --scope $ACR_ID`: その ID に、この ACR からイメージを取得するだけのロール（AcrPull）を付けます。`--role` を省くと、共同作成者（Contributor）になります
- `--acr-use-identity --acr-identity '[system]'`: イメージの取得に、その ID を使います

`Retrying role assignment creation` と出ることがあります。ロールの割り当てを、CLI が自動でやり直しています。

イメージの取得にマネージド ID を使う設定になったかを確かめます。

```bash
az webapp config show --resource-group $RG --name $APP_NAME --query "{acrUseManagedIdentityCreds:acrUseManagedIdentityCreds, image:linuxFxVersion}" -o json
```

`acrUseManagedIdentityCreds` が `true` なら、ACR の管理者ユーザーもパスワードも使わずに、マネージド ID でイメージを取得する設定です。取得できたかは、手順6の `curl` で確かめます。

### 6. ポートを伝えて、アクセスする

サンプルアプリは、ポート 8000 で待ち受けます。App Service の既定のポート（80）と違うので、アプリ設定 `WEBSITES_PORT` で、App Service に伝えます。

```bash
az webapp config appsettings set --resource-group $RG --name $APP_NAME --settings WEBSITES_PORT=8000 -o table
HOST=$(az webapp show --resource-group $RG --name $APP_NAME --query defaultHostName -o tsv)
curl https://$HOST/
```

`"version":"v1"` と `"message":"Hello from a container"` が返れば、ACR のイメージが App Service で動いています。返らないとき（エラーやタイムアウト）は、1分ほど待ってから、もう一度 `curl` を実行します。

### 7. 環境変数を渡す

```bash
az webapp config appsettings set --resource-group $RG --name $APP_NAME --settings GREETING="Hello from App Service" -o table
curl https://$HOST/
```

- アプリ設定は、環境変数として、コンテナーに渡されます。アプリは `GREETING` を読んで返します
- 設定を変えると、アプリが再起動します。`message` が変わるまで、1分ほどかかることがあります。古い値のときは、少し待ってから `curl` をやり直します
- `host` の値が変わっていれば、新しいコンテナーに入れ替わっています

### 8. Key Vault 参照を書く（まだ権限を付けない）

アプリ設定の値に、シークレットの値ではなく、Key Vault 参照を書きます。ここでは、わざと、アプリの ID に Key Vault を読む権限を付ける前に書きます。

```bash
az webapp config appsettings set --resource-group $RG --name $APP_NAME --settings "API_KEY=@Microsoft.KeyVault(VaultName=$KV_NAME;SecretName=api-key)" -o table
curl https://$HOST/
```

- 参照の形は `@Microsoft.KeyVault(VaultName=<Key Vault の名前>;SecretName=<シークレットの名前>)` です。アプリのコードは、ふつうの環境変数として `API_KEY` を読むだけです
- 1〜2分で、`"api_key_set":true` になります。まだ権限が無いのに true になるのは、参照が解決できないと、参照の文字列（`@Microsoft.KeyVault(...)`）が、そのまま環境変数に入るからです。`true` だけでは、解決できたとは言えません

### 9. ポータルで、参照の状態を見る

1. [Azure ポータル](https://portal.azure.com) の上の検索欄に `app services` と入れ、サービスの候補の **App Services** を選ぶ
2. 一覧の絞り込みの欄に `ai200` と入れ、作った Web アプリを選ぶ
3. 左のメニューの **設定** → **環境変数** を選び、**アプリ設定** タブを見る。`API_KEY` のソースの列が **キー コンテナー** で、赤い ✕ が付いています
4. その **キー コンテナー** のリンクを選ぶと、**Key Vault 参照の詳細** が開きます。状態は `AccessToKeyVaultDenied` で、アプリが Key Vault へのアクセスを拒否されたことが分かります

### 10. アプリの ID に権限を付けて、参照を読み直させる

アプリの ID に、シークレットを読むだけのロール「Key Vault Secrets User」を付けてから、Key Vault 参照を読み直させます。

```bash
APP_PRINCIPAL=$(az webapp identity show --resource-group $RG --name $APP_NAME --query principalId -o tsv)
az role assignment create --assignee-object-id $APP_PRINCIPAL --assignee-principal-type ServicePrincipal --role "Key Vault Secrets User" --scope $KV_ID -o none
APP_ID=$(az webapp show --resource-group $RG --name $APP_NAME --query id -o tsv)
az rest --method post --url "$APP_ID/config/configreferences/appsettings/refresh?api-version=2022-03-01" --query "value[].{name:name, status:properties.status}" -o table
```

- App Service は、参照で取ってきた値を覚えておき、24 時間ごとに取り直します（アプリの設定を変えたときも、すぐに取り直します）。最後のコマンドで、今すぐ読み直させます。`API_KEY` の `Status` が `Resolved` なら、参照が解決できています
- `AccessToKeyVaultDenied` のままなら、ロールが行き渡るまで数分かかることがあります（手順3と同じです）。少し待って、最後のコマンドをもう一度実行します
- 1分ほど待ってから、`curl https://$HOST/` を実行します。`api_key_set` は、解決できなかった手順8と同じ `true` です。アプリの応答だけでは区別できないので、参照の状態（`Status` やポータルの印）で確かめます
- ポータルの環境変数の画面で **更新** を押すと、**キー コンテナー** に緑のチェックが付きます。リンクを選ぶと、状態は `Resolved` です
- 左のメニューの **デプロイ** → **デプロイ センター** を選ぶと、使っているレジストリ・イメージ・イメージ タグと、認証にマネージド ID を使っていることが見られます

### 11. 後片付け

```bash
az group delete --name $RG --yes
az group exists --name $RG
```

`false` と出れば、リソースグループは削除できています。

Key Vault は、リソースグループを消しても、論理削除の状態で残ります（既定で 90 日。そのあいだ、同じ名前を使えません）。完全に消します。

```bash
az keyvault list-deleted --query "[?name=='$KV_NAME'].name" -o tsv
az keyvault purge --name $KV_NAME --location $LOCATION
az keyvault list-deleted --query "[?name=='$KV_NAME'].name" -o tsv
```

1回目に名前が出て、purge のあとの2回目に何も出なければ、完全に消えています。ポータルの App Services の一覧も更新して、0 件になったことを確かめます。
