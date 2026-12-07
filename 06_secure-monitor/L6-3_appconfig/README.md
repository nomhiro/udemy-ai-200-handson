# L6-3 App Configuration で構成を取得する

このレクチャーでは、Azure App Configuration のストアを作り、チャット アプリの設定（使うモデルの名前・最大トークン数）を、ラベル無しと本番用のラベル `prod` で置きます。L6-2 のシークレットを指す Key Vault 参照も置きます。Python のプロバイダーで、ラベル無しの値に prod の値を重ねて読み、Key Vault 参照が Key Vault の値に置き換わることを確かめます。最後に、値を変えたことを、アプリが refresh で読み直すところを見ます。

- 作るもの: App Configuration のストア 1つ（Free）。L6-2 のリソースグループ `rg-ai200-secure` の中に作ります
- L6-2 の保管庫を使います。L6-2 を終えてから進んでください
- Free の層は、料金がかかりません。1つのサブスクリプション・1つのリージョンに3つまでです。作れないときは、手順4の `--sku Free` を `--sku Developer`（有料）にしてください
- コードは [config_app.py](config_app.py) です

## 前提

- L6-2 を終えていて、保管庫とシークレット `partner-api-key` が残っていること
- L6-1 の座学で、キーとラベル、App Configuration の Key Vault 参照、refresh を見ていること

### 1. 変数を決める

```bash
cd 06_secure-monitor/L6-3_appconfig
RG=rg-ai200-secure
LOCATION=japaneast
SUFFIX=<L6-2 の手順1で表示された数字>
KV=kv-ai200-$SUFFIX
AC=appcs-ai200-$SUFFIX
ENDPOINT=https://$AC.azconfig.io
```

L6-2 と同じターミナルで続けているなら、`SUFFIX=` の行は不要です（変数が残っています）。`cd` の行は、リポジトリの直下から打つときの形です。L6-2 のフォルダから続けているときは、`cd ../L6-3_appconfig` で移ります。

### 2. 事前準備：パッケージと、リソース プロバイダー

```bash
pip install -r requirements.txt
az provider show --namespace Microsoft.AppConfiguration --query registrationState -o tsv
```

- パッケージは2つです。`azure-appconfiguration-provider` が App Configuration から設定を読むプロバイダー、`azure-identity` がサインインした資格情報を使うためのライブラリです
- サブスクリプションで初めて App Configuration を使うときは、リソース プロバイダーの登録が要ります。`Registered` と出れば、そのまま進みます。`NotRegistered` と出たら、`az provider register --namespace Microsoft.AppConfiguration --wait` を実行します（数分かかることがあります）

### 3. 自分に App Configuration Data Owner を割り当てる（ストアを作る前に）

```bash
MY_ID=$(az ad signed-in-user show --query id -o tsv)
RG_ID=$(az group show --name $RG --query id -o tsv)
az role assignment create --assignee-object-id $MY_ID --assignee-principal-type User \
  --role "App Configuration Data Owner" --scope $RG_ID -o none
```

- 設定を読み書きするデータのロールを、リソースグループの範囲で割り当てます
- ストアを範囲にして、ストアを作ったあとで割り当てると、効くまでに時間がかかります（Learn の目安は最大15分。試走では通り始めるまで約15分かかり、そのあとも約20分のあいだ権限のエラーが混ざりました）。このハンズオン用のリソースグループの範囲で先に割り当てておくと、作ったストアをすぐに使えます

### 4. ストアを作る

```bash
az appconfig create --name $AC --resource-group $RG --location $LOCATION \
  --sku Free --disable-local-auth true \
  --query "{sku:sku.name, disableLocalAuth:disableLocalAuth, endpoint:endpoint}" -o yaml
```

1分ほどで、`sku: free`・`disableLocalAuth: true` と出ます。

- `--sku Free`: 層を Free にします。省くと Standard（有料）になります
- `--disable-local-auth true`: アクセス キーでの認証（ローカル認証）を止め、Entra ID だけで読み書きさせます。そのため、このあとの `az appconfig kv` のコマンドには、毎回 `--auth-mode login` を付けます

### 5. 設定を置く

```bash
az appconfig kv set --endpoint $ENDPOINT --auth-mode login --key chat:model --value gpt-4o-mini --yes -o none
az appconfig kv set --endpoint $ENDPOINT --auth-mode login --key chat:model --label prod --value gpt-4o --yes -o none
az appconfig kv set --endpoint $ENDPOINT --auth-mode login --key chat:maxTokens --value 500 --yes -o none
az appconfig kv set --endpoint $ENDPOINT --auth-mode login --key chat:maxTokens --label prod --value 1000 --yes -o none
az appconfig kv set --endpoint $ENDPOINT --auth-mode login --key sentinel --value 1 --yes -o none
az appconfig kv set-keyvault --endpoint $ENDPOINT --auth-mode login --key chat:partnerKey \
  --secret-identifier https://$KV.vault.azure.net/secrets/partner-api-key --yes -o none
```

- `chat:model` と `chat:maxTokens` は、ラベル無しの値と、ラベル `prod` の値を1つずつ置きます
- `sentinel` は、アプリが監視するキーです（手順7で使います）
- `chat:partnerKey` は、L6-2 のシークレットを指す Key Vault 参照です。バージョンを書かないので、最新のバージョンを指します

置いたものを一覧で見ます。

```bash
az appconfig kv list --endpoint $ENDPOINT --auth-mode login --query "[].{key:key, label:label, value:value}" -o table
az appconfig kv list --endpoint $ENDPOINT --auth-mode login --label '\0' --query "[].{key:key, label:label}" -o table
```

- 1つ目は、すべてのラベルの設定です。Key Vault 参照の値は、シークレットの値ではなく、シークレットを指す URI です
- 2つ目の `--label '\0'` は、ラベル無しの設定だけに絞ります。`\0` は引用符で囲みます（囲まないと、シェルがバックスラッシュを外して、`0` というラベルを探してしまいます）

### 6. Python で、ラベル無しに prod を重ねて読む

```bash
export AZURE_APPCONFIG_ENDPOINT=$ENDPOINT
python config_app.py show
```

`maxTokens = 1000`・`model = gpt-4o`・`partnerKey = key-v2` と出ます。

- `config_app.py` は、`selects` にラベル無し、`prod` の順で並べて読みます。同じキーは、後に並べた `prod` の値が勝ちます
- `trim_prefixes` で、キーの頭の `chat:` を外しています。そのため、コードでは `chat:model` を `config["model"]` で読みます
- `partnerKey` は、Key Vault 参照を、プロバイダーが Key Vault から読んだ値です。読むのはこのアプリ（自分の資格情報）なので、L6-2 で付けた Key Vault のロールが使われます

### 7. 値を変えて、refresh で読み直す

```bash
python config_app.py watch &
sleep 25
az appconfig kv set --endpoint $ENDPOINT --auth-mode login --key chat:model --label prod --value gpt-4.1-mini --yes -o none
sleep 20
az appconfig kv set --endpoint $ENDPOINT --auth-mode login --key sentinel --value 2 --yes -o none
wait
```

- `watch` は、10秒ごとに `refresh()` を呼んで、`model` を表示します（70秒ほどで終わります）
- `chat:model` の値を変えただけでは、表示は `gpt-4o` のままです。アプリが監視しているのは `sentinel` だからです
- `sentinel` を変えると、次の `refresh()` で、すべての設定を読み直し、`gpt-4.1-mini` に変わります

### 8. 後片付け

リソースグループごと削除してから、論理的に削除された保管庫を消去（purge）します。

```bash
az group delete --name $RG --yes
az group exists --name $RG
az keyvault list-deleted --resource-type vault --query "[?name=='$KV'].name" -o tsv
az keyvault purge --name $KV
az keyvault list-deleted --resource-type vault --query "[?name=='$KV'].name" -o tsv
az appconfig list-deleted --query "[?name=='$AC'].name" -o tsv
```

- `az group exists` で `false` と出れば、リソースグループは消えています
- 保管庫は、削除された状態で7日間残るので、1回目の `list-deleted` に名前が出ます。`purge` のあと、2回目には何も出ません
- Free のストアは論理的な削除が無いので、最後の `az appconfig list-deleted` には何も出ません
