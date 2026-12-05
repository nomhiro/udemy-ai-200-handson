# L3-5 接続を最適化する

このレクチャーでは、接続のしかたで、待ち時間と、同時に開ける接続の数がどう変わるかを確かめます。まず、1回ごとに接続を開く場合と、接続プールで使い回す場合の待ち時間を比べます。次に、同時に多くの接続を開いて、サーバーの上限に当たるのを見ます。最後に、サーバーを General Purpose に上げて、組み込みの PgBouncer を有効にし、同じ本数を開き直します。

- 作るもの: ありません（L3-2 のサーバーの SKU を変え、PgBouncer を有効にします）
- 使うもの: L3-2 のサーバー・データベース `docsdb`・ロール `ai200dev`
- General Purpose は、Burstable より料金が高くなります。料金はリージョンと SKU で変わるので、料金のページで確かめてください。このレクチャーの最後に、リソースグループごと削除します
- 待ち時間があります。General Purpose への変更に、7分ほどかかります。変更の間、サーバーは再起動します
- コードは [conn.py](conn.py) です

## 前提

- L3-2 を終えていること（サーバー、ロール `ai200dev`）

### 1. 変数を決める

```bash
cd 03_postgres/L3-5_connections
RG=rg-ai200-postgres
SERVER=$(az postgres flexible-server list --resource-group $RG --query "[0].name" -o tsv)
export PGHOST=$(az postgres flexible-server show --resource-group $RG --name $SERVER --query fullyQualifiedDomainName -o tsv)
echo $SERVER
```

### 2. 事前準備：パッケージを入れる

```bash
pip install -r requirements.txt
```

L3-2 の3つに、接続プールの `psycopg-pool` が加わります。

### 3. 毎回接続する場合と、接続プールの場合を比べる

```bash
python conn.py single 20
python conn.py pool 20
```

- `single` は、`SELECT 1` を20回実行します。1回ごとに接続を開いて閉じます
- `pool` は、`psycopg_pool` の接続プールを作り、プールの接続を使い回して、同じ20回を実行します。プールは、接続を開くたびに、Entra ID の新しいトークンをパスワードに入れます
- 1回あたりの時間を比べると、プールのほうがずっと短くなります。接続を新しく開くたびに、Entra ID のトークンの取得や、サーバーでの新しいプロセスの起動などが要ります。プールは、開いた接続を閉じずに次のクエリで使い回すので、これを毎回くり返さずに済みます

### 4. 同時に60本の接続を開いてみる

```bash
python conn.py many 60
```

`remaining connection slots are reserved ...` というエラーで、一部の接続が開けません。B1ms の `max_connections` は50で、そのうち15本は、レプリケーションと監視のために予約されています。開けた接続は、どれもサーバー側の接続を1本ずつ使うので、最後の行の「サーバー側の接続」の数は、開けた本数と同じになります。

同時に何十本も開くので、`many` は Entra ID のトークンを最初に1回だけ取り、どの接続にも同じトークンを入れます。接続ごとに取ると、トークンを取る処理（Azure CLI）が同時に何十回も動いて、取得に失敗します。

### 5. サーバーを General Purpose に上げる

```bash
az postgres flexible-server update --resource-group $RG --name $SERVER \
  --tier GeneralPurpose --sku-name Standard_D2ds_v5 --yes --only-show-errors -o none
az postgres flexible-server show --resource-group $RG --name $SERVER --query "{tier:sku.tier, sku:sku.name}" -o table
az postgres flexible-server parameter show --resource-group $RG --server-name $SERVER --name max_connections --query value -o tsv
```

- 1つ目で、2 vCore の General Purpose（D2ds_v5）に変えます。変更の間、サーバーは再起動します。`--yes` で、再起動の確認を飛ばします
- 3つ目の `max_connections` は、50 のままです。`max_connections` の既定値は、サーバーを作ったときの SKU で決まり、あとで SKU を変えても変わりません。SKU を変えたら、この値も見直します
- PgBouncer は、Burstable では使えません。General Purpose に上げたのは、次の手順で PgBouncer を使うためです

### 6. PgBouncer を有効にして、60本を開き直す

```bash
az postgres flexible-server parameter set --resource-group $RG --server-name $SERVER \
  --name pgbouncer.enabled --value true --query value -o tsv
python conn.py many 60 6432
```

- サーバーのパラメーター `pgbouncer.enabled` を `true` にすると、組み込みの PgBouncer が有効になります。再起動は要りません
- アプリは、同じホスト名で、ポートだけを 6432 に変えて接続します
- 60本とも開けます。サーバー側の `ai200dev` の接続は、数本だけです。PgBouncer は、既定の transaction モードでは、トランザクションやクエリを実行している間だけ、サーバー側の接続を使います

### 7. 後片付け

第3章のハンズオンはここまでです。リソースグループごと削除します。

```bash
az group delete --name $RG --yes --no-wait
az group exists --name $RG
```

削除には数分かかります。しばらくしてから `az group exists` を実行し、`false` と出れば消えています。
