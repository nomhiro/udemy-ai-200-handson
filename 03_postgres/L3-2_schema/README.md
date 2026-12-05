# L3-2 SDK で PostgreSQL に接続し、表を作る

このレクチャーでは、Azure Database for PostgreSQL フレキシブル サーバーを作り、Python から Microsoft Entra ID で接続します。パスワードは使いません。サーバーの管理者とは別に、アプリが使うロールを作り、そのロールで、社内の文書の塊を入れる表を作ります。最後に、塊を入れて、分類で絞って読みます。

- 作るもの: リソースグループ 1つ（`rg-ai200-postgres`）、フレキシブル サーバー 1つ（Burstable の B1ms）、データベース 1つ（`docsdb`）、表 1つ（`chunks`）
- このサーバーは、L3-3・L3-4・L3-5 でも使います。続けて進むなら、手順9の削除はしないで残してください
- サーバーは、動いている間はコンピューティングの料金が、停止している間もストレージの料金がかかります。料金はリージョンと SKU で変わるので、料金のページで確かめてください
- 待ち時間があります。サーバーの作成に5分ほどかかります
- コードは [setup_role.py](setup_role.py) と [schema.py](schema.py)、入れる文書の塊は [../data/chunks.json](../data/chunks.json) です

## 前提

- [L0-2](../../00_intro/L0-2_setup/README.md) の手順で、Azure にサインインしていること
- L3-1 の座学で、拡張 vector を有効にする2つの段階と、`vector(n)` の列を見ていること

### 1. 変数を決める

```bash
cd 03_postgres/L3-2_schema
RG=rg-ai200-postgres
LOCATION=japaneast
SUFFIX=$RANDOM
SERVER=ai200-pg-$SUFFIX
echo $SUFFIX
```

サーバーの名前は、Azure 全体で重ならない名前にします。`$RANDOM` で末尾に数字を付けています。

ターミナルを開き直すと変数は消えます。そのときは、表示された数字を `SUFFIX=` に入れて、手順1をやり直します。

### 2. 事前準備：パッケージを入れる

```bash
pip install -r requirements.txt
```

使うのは、PostgreSQL のドライバー（`psycopg`）、Entra ID でサインインするための `azure-identity`、そのトークンで PostgreSQL に接続するための `azure-postgresql-auth` の3つです。

### 3. サーバーを作る

```bash
az group create --name $RG --location $LOCATION --query properties.provisioningState -o tsv
MY_ID=$(az ad signed-in-user show --query id -o tsv)
MY_UPN=$(az ad signed-in-user show --query userPrincipalName -o tsv)
az postgres flexible-server create --resource-group $RG --name $SERVER --location $LOCATION \
  --tier Burstable --sku-name Standard_B1ms --storage-size 32 --version 17 \
  --microsoft-entra-auth Enabled --password-auth Disabled \
  --admin-object-id $MY_ID --admin-display-name "$MY_UPN" --admin-type User \
  --public-access Enabled --yes --only-show-errors -o none
az postgres flexible-server show --resource-group $RG --name $SERVER \
  --query "{state:state, tier:sku.tier, sku:sku.name, entra:authConfig.activeDirectoryAuth, password:authConfig.passwordAuth}" -o table
```

- `--tier Burstable --sku-name Standard_B1ms` で、いちばん小さい Burstable のサーバーにします。`--tier` を省くと、既定の General Purpose になります
- `--microsoft-entra-auth Enabled --password-auth Disabled` で、Entra ID の認証だけを使い、パスワードの認証を止めます
- `--admin-object-id` などで、自分を Entra ID の管理者にします。最初に Entra ID で接続できるのは、この管理者だけです
- `--public-access Enabled` で、パブリック アクセスにします。ファイアウォールの規則は、手順4で自分の IP アドレスの分だけ足します
- `-o none` と `--only-show-errors` で、作成の結果を表示しません。結果と警告には、サインインしたアカウントの名前やサブスクリプションの ID が入るためです。作ったサーバーは、最後の `show` で確かめます

作り終わるまで5分ほどかかります。`entra` が `Enabled`、`password` が `Disabled` と出れば、手順どおりです。

### 4. 接続を許し、拡張を許可して、データベースを作る

```bash
MY_IP=$(curl -s https://api.ipify.org)
az postgres flexible-server firewall-rule create --resource-group $RG --server-name $SERVER \
  --name allow-my-ip --start-ip-address $MY_IP --end-ip-address $MY_IP -o none
az postgres flexible-server parameter set --resource-group $RG --server-name $SERVER \
  --name azure.extensions --value VECTOR --query value -o tsv
az postgres flexible-server db create --resource-group $RG --server-name $SERVER --name docsdb --query name -o tsv
```

- 1つ目は、いま使っている環境の IP アドレスからの接続を許す規則です。IP アドレスは変数に入れたまま、表示しません
- 2つ目は、サーバーのパラメーター `azure.extensions` に `VECTOR` を入れ、拡張 vector を使ってよい拡張にします。これが2つの段階の1つ目です。値は置き換わるので、ほかの拡張も使うときは、`VECTOR,PG_TRGM` のようにカンマで並べて指定します
- 3つ目で、データベース `docsdb` を作ります

Codespace を作り直すと、IP アドレスが変わることがあります。手順5以降で接続がタイムアウトしたら、`MY_IP` を取り直して、規則を作り直します。

### 5. アプリが使うロールを作る

```bash
export PGHOST=$(az postgres flexible-server show --resource-group $RG --name $SERVER --query fullyQualifiedDomainName -o tsv)
export MY_OBJECT_ID=$MY_ID
python setup_role.py role
```

- `setup_role.py` は、Entra ID の管理者として接続します。ユーザー名は、`azure-postgresql-auth` がトークンから読み、パスワードにはトークンそのものを入れます
- `pgaadauth_create_principal_with_oid` で、ロール `ai200dev` を作ります。このロールは、自分の Entra ID のオブジェクト ID と結びついています。最後の2つの `false` は、管理者にしないことと、多要素認証の要求を付けないことです
- そのあと、`docsdb` の `public` スキーマで、`ai200dev` が表を作れるようにします

管理者には、データベースを作る権限などが付いています。ふだんの読み書きは、管理者ではなく、このロールで行います。

### 6. 表を作ってみる

```bash
python schema.py create
```

`type "vector" does not exist` というエラーになります。手順4で拡張 vector を許可しましたが、`docsdb` で有効にはしていません。そのため、`vector(1536)` の列を持つ表を作れません。

### 7. 拡張を有効にして、表を作る

```bash
python setup_role.py extension
python schema.py create
```

- `setup_role.py extension` は、管理者として `docsdb` に接続し、`CREATE EXTENSION vector` を実行します。これが2つの段階の2つ目です
- `schema.py create` は、`ai200dev` で接続して、表 `chunks` を作ります。列と、インデックスの一覧が出ます

表には、題名・分類・更新日・本文と、埋め込みを入れる `embedding vector(1536)` を並べます。埋め込みは、次のレクチャーで入れます。

インデックスは2つです。`chunks_pkey` は、主キーに自動で付きます。`chunks_category_updated` は、分類で絞って更新日の順に並べるクエリのために作った、ふつうのインデックスです。

### 8. 塊を入れて、分類で絞って読む

```bash
python schema.py load
python schema.py find 手続き
```

- `load` は、18件の塊を入れます。値は SQL の文字列に埋め込まず、`%s` のパラメーターで渡します
- `find` は、分類が「手続き」の塊を、更新日の新しい順に読みます

### 9. 後片付け

L3-3 に続けて進むなら、ここでは削除しません。次に進むまで日が空くときは、サーバーを停止しておくと、コンピューティングの料金が止まります（ストレージとバックアップのストレージの料金はかかります。停止したサーバーは7日たつと自動で起動します）。

```bash
az postgres flexible-server stop --resource-group $RG --name $SERVER -o none
```

再開するときは `az postgres flexible-server start` で起動します。ここで終えるときは、リソースグループごと削除します。

```bash
az group delete --name $RG --yes --no-wait
az group exists --name $RG
```

削除には数分かかります。しばらくしてから `az group exists` を実行し、`false` と出れば消えています。
