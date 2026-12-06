# L6-2 Key Vault でシークレットを取得し、ローテーションする

このレクチャーでは、Azure Key Vault の保管庫を作り、外部の API のキーに見立てたシークレットを置きます。Python から最新の値を読み、新しい値を置いて（ローテーション）、バージョンを省いた取得が新しい値を返すことを確かめます。最後に、古いバージョンを無効にすると読めなくなることを見ます。

- 作るもの: リソースグループ `rg-ai200-secure`、Key Vault の保管庫 1つ（Standard）
- 保管庫は、L6-3 でも使います。L6-3 に進むなら、ここでは消しません
- Key Vault は、操作の数に応じた料金です。料金はリージョンで変わるので、料金のページで確かめてください
- コードは [vault.py](vault.py) です

## 前提

- L6-1 の座学で、バージョン、データ プレーンのロール、論理的な削除と消去保護を見ていること

### 1. 変数を決める

```bash
cd 06_secure-monitor/L6-2_keyvault
RG=rg-ai200-secure
LOCATION=japaneast
SUFFIX=$RANDOM
KV=kv-ai200-$SUFFIX
echo $SUFFIX
```

表示された数字は、L6-3 でも使います。控えておいてください。保管庫の名前は Azure 全体で一意なので、数字を付けています。

### 2. パッケージを入れる

```bash
pip install -r requirements.txt
```

パッケージは2つです。`azure-keyvault-secrets` がシークレットを読み書きするクライアント、`azure-identity` がサインインした資格情報を使うためのライブラリです。

### 3. リソースグループと保管庫を作る

```bash
az group create --name $RG --location $LOCATION -o none
az keyvault create --name $KV --resource-group $RG --location $LOCATION \
  --enable-rbac-authorization true --retention-days 7 \
  --query "{rbac:properties.enableRbacAuthorization, retentionDays:properties.softDeleteRetentionInDays, purgeProtection:properties.enablePurgeProtection}" -o yaml
```

1分ほどで、`rbac: true`・`retentionDays: 7` と出ます。

- `--enable-rbac-authorization true`: データ プレーンの権限を Azure のロールで与える形にします。新しい版の Azure CLI では既定でこの形ですが、版によらず同じになるよう明示します
- `--retention-days 7`: 論理的な削除の保持期間を7日にします（7〜90日。作るときにしか決められません）
- 消去保護（`--enable-purge-protection`）は付けません。付けると、あとから無効にできず、保持期間が過ぎるまで消去できないためです。`purgeProtection: null` は、付けていないという意味です

### 4. ロールを割り当てる前に、シークレットを置いてみる

```bash
az keyvault secret set --vault-name $KV --name partner-api-key --value key-v1 -o none
```

`(Forbidden) Caller is not authorized to perform action on resource.` と出て、置けません。保管庫を作っただけでは、中身を読み書きするデータ プレーンのロールは付かないためです。

### 5. 自分に Key Vault Secrets Officer を割り当てる

```bash
MY_ID=$(az ad signed-in-user show --query id -o tsv)
KV_ID=$(az keyvault show --name $KV --query id -o tsv)
az role assignment create --assignee-object-id $MY_ID --assignee-principal-type User \
  --role "Key Vault Secrets Officer" --scope $KV_ID -o none
```

シークレットの読み書きと削除ができるロールを、この保管庫の範囲で割り当てます。効くまで1分ほどかかります。

### 6. シークレットを置いて、Python で読む

```bash
az keyvault secret set --vault-name $KV --name partner-api-key --value key-v1 --query "{name:name, version:id}" -o yaml
export KEYVAULT_NAME=$KV
python vault.py get
```

- 手順4と同じコマンドが、今度は通ります。`Forbidden` と出たら、1分ほど待ってからやり直してください
- `vault.py get` は、バージョンを指定せずに読みます。`value: key-v1` と、そのバージョンが表示されます

### 7. 新しい値を置く（ローテーション）

```bash
az keyvault secret set --vault-name $KV --name partner-api-key --value key-v2 -o none
python vault.py get
python vault.py versions
```

- 同じ名前で値を置き直すと、新しいバージョンができます。バージョンを省いた `get` は、新しい値 `key-v2` を返します
- `versions` は、バージョンの一覧です（値は含みません）。2つ並びます

古いほうのバージョン（一覧の1行目）を指定して読みます。

```bash
V1=<一覧の1行目の version>
python vault.py get $V1
```

古い値 `key-v1` が返ります。

### 8. 古いバージョンを無効にする

```bash
az keyvault secret set-attributes --vault-name $KV --name partner-api-key --version $V1 --enabled false -o none
python vault.py get $V1
python vault.py versions
```

- 無効にしたバージョンを読むと、`Operation get is not allowed on a disabled secret.` のエラーになります
- 一覧には `enabled=False` で残ります。古いバージョンは消せませんが、無効にはできます

### 9. 後片付け

L6-3 でも、この保管庫を使います。続けて進むなら、ここでは何も消さずに L6-3 へ進みます。

ここで終えるときは、リソースグループを削除してから、論理的に削除された保管庫を消去（purge）します。

```bash
az group delete --name $RG --yes
az keyvault list-deleted --resource-type vault --query "[?name=='$KV'].name" -o tsv
az keyvault purge --name $KV
az keyvault list-deleted --resource-type vault --query "[?name=='$KV'].name" -o tsv
```

- リソースグループを消しても、保管庫は削除された状態で7日間残ります。1回目の `list-deleted` に名前が出ます
- `purge` のあと、2回目の `list-deleted` で何も出なければ、完全に消えています
