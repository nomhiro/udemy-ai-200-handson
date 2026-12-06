# L4-2 Azure Managed Redis で、キャッシュ・有効期限・無効化を実装する

このレクチャーでは、Azure Managed Redis を作り、FAQ の答えをキャッシュします。正本（データベースの代わり）から読むと1秒かかるようにしてあり、キャッシュに入ると、同じ答えを数十ミリ秒で返します。キーには有効期限（TTL）を付け、期限が切れると正本から読み直すことを見ます。最後に、正本を書き換えたあとキャッシュに古い答えが残ることと、キーを消して無効化すると新しい答えに変わることを見ます。

- 作るもの: リソースグループ 1つ（`rg-ai200-redis`）、Azure Managed Redis 1つ（Balanced B0・高可用性なし）
- このインスタンスは、L4-3 でも使います。続けて進むなら、手順9の削除はしないで残してください
- Azure Managed Redis は、インスタンスがある間、SKU に応じた料金がかかります。料金はリージョンで変わるので、料金のページで確かめてください。高可用性を付けないと、料金は安くなります（ただし SLA の対象外で、開発とテストのための構成です）
- 待ち時間があります。インスタンスの作成に8分ほどかかります
- コードは [cache.py](cache.py)、FAQ の正本は [../data/faq.json](../data/faq.json) です

## 前提

- [L0-2](../../00_intro/L0-2_setup/README.md) の手順で、Azure にサインインしていること
- L4-1 の座学で、cache-aside、有効期限、無効化、立ち退きを見ていること

### 1. 変数を決める

```bash
cd 04_redis/L4-2_cache
RG=rg-ai200-redis
LOCATION=japaneast
SUFFIX=$RANDOM
REDIS=ai200-redis-$SUFFIX
echo $SUFFIX
```

インスタンスの名前は、同じリージョンのほかのインスタンスと重ならない名前にします。`$RANDOM` で末尾に数字を付けています。ターミナルを開き直すと変数は消えます。そのときは、表示された数字を `SUFFIX=` に入れて、手順1をやり直します。

### 2. 事前準備：CLI の拡張とパッケージを入れる

```bash
az extension add --name redisenterprise --only-show-errors
pip install -r requirements.txt
```

- Azure Managed Redis を操作する `az redisenterprise` のコマンドは、拡張機能 `redisenterprise` に入っています
- パッケージは3つです。`redis` が Redis のクライアント、`redis-entraid` が Microsoft Entra ID で接続するための拡張、`azure-identity` がサインインした資格情報を使うためのライブラリです

### 3. リソースグループとインスタンスを作る

```bash
az group create --name $RG --location $LOCATION -o none
az redisenterprise create --cluster-name $REDIS --resource-group $RG --location $LOCATION \
  --sku Balanced_B0 --high-availability Disabled \
  --clustering-policy EnterpriseCluster --modules name=RediSearch \
  --public-network-access Enabled --query provisioningState -o tsv
```

8分ほどで `Succeeded` と出ます。引数の意味は次のとおりです。モジュールとクラスタリング ポリシーは作るときにしか決められないので、L4-3 で使うものまでここで決めます。

- `--sku Balanced_B0`: いちばん小さいサイズです。`--high-availability Disabled` で、レプリカを持たない構成にします。高可用性は、あとから有効にはできますが、無効には戻せません
- `--modules name=RediSearch`: L4-3 のベクトル検索で使うモジュールです。モジュールは、作ったあとに足せません
- `--clustering-policy EnterpriseCluster`: 指定しないと OSS になり、OSS では RediSearch を使えません。クラスタリング ポリシーも、作ったあとに変えられません
- `--public-network-access Enabled`: Codespaces から接続するため、パブリック エンドポイントを開けます。今の版の CLI では、この指定を省くとエラーになります

### 4. 作ったデータベースの設定を見る

```bash
az redisenterprise database show --cluster-name $REDIS --resource-group $RG \
  --query "{port:port, clustering:clusteringPolicy, modules:modules[].name, eviction:evictionPolicy, accessKeys:accessKeysAuthentication}" -o yaml
export REDIS_HOST=$(az redisenterprise show --cluster-name $REDIS --resource-group $RG --query hostName -o tsv)
echo $REDIS_HOST
```

- `port` は 10000 です。接続は TLS で行います
- `eviction` の `VolatileLRU` は、メモリが足りなくなったとき、有効期限の付いたキーのうち、最近使われていないものから消す（立ち退かせる）既定の設定です
- `accessKeys` が `Disabled` なのは、アクセス キーでの接続が既定で無効だからです。接続には Microsoft Entra ID を使います
- `REDIS_HOST` には、`<名前>.<リージョン>.redis.azure.net` の形のホスト名が入ります

### 5. そのまま接続してみる

```bash
python cache.py get f01
```

最後の行に `AuthenticationError: invalid username-password pair` と出て、接続できません。サインインはしていても、このキャッシュのデータにアクセスできる Redis のユーザーに、まだ自分が入っていないためです。

### 6. 自分をアクセス ポリシーに割り当てて、読む

```bash
MY_ID=$(az ad signed-in-user show --query id -o tsv)
az redisenterprise database access-policy-assignment create --cluster-name $REDIS --resource-group $RG \
  --database-name default --access-policy-assignment-name me \
  --access-policy-name default --object-id $MY_ID -o none
python cache.py get f01
python cache.py get f01
```

- `access-policy-assignment create` で、自分（サインインしているユーザーのオブジェクト ID）を、アクセス ポリシー `default` に割り当てます。権限を絞る指定をしないので、すべてのキーとコマンドを使えます。30秒ほどかかります。コマンドの群はプレビューなので、その旨の WARNING が出ることがあります
- 1回目の `get` は `正本（MISS）` で、1秒ほどかかります。キャッシュに無いので正本から読み、有効期限60秒を付けてキャッシュに入れます
- 2回目は `キャッシュ（HIT）` で、数十ミリ秒で返ります

### 7. 有効期限を見る

```bash
python cache.py ttl f01
```

残りの秒数が出ます。60秒が過ぎてからもう一度実行すると `-2`（キーが無い）になり、`python cache.py get f01` は、また `正本（MISS）` になります。

### 8. 正本を書き換えて、無効化する

```bash
python cache.py get f01
python cache.py update f01 "使った容量に応じた従量課金です。2027年4月から、毎月末日に請求します。" --keep
python cache.py get f01
python cache.py update f01 "使った容量に応じた従量課金です。2027年4月から、毎月末日に請求します。"
python cache.py get f01
```

- 1行目で、キャッシュに入れ直します
- `--keep` を付けた `update` は、正本だけを書き換えて、キャッシュはそのままにします。続く `get` は `キャッシュ（HIT）` で、書き換える前の古い答えが返ります。有効期限が切れるまで、古い答えが返り続けます
- `--keep` を付けない `update` は、正本を書き換えたあと、キャッシュのキー `faq:f01` を消します（無効化）。続く `get` は `正本（MISS）` になり、新しい答えが返ります

### 9. 後片付け

L4-3 でも、このインスタンスを使います。続けて進むなら、正本とキャッシュを元に戻すだけにして、L4-3 へ進みます。

```bash
python cache.py reset
```

ここで終えるときは、リソースグループごと削除します。

```bash
az group delete --name $RG --yes --no-wait
az group exists --name $RG
```

削除には数分かかります。しばらくしてから `az group exists` を実行し、`false` と出れば消えています。
