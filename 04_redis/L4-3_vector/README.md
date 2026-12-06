# L4-3 Azure Managed Redis のベクトル インデックスで、意味の近い FAQ を探す

このレクチャーでは、L4-2 で作った Azure Managed Redis に、RediSearch のベクトル インデックスを作ります。FAQ の質問と答えを Azure OpenAI の埋め込みモデルでベクトルにしてハッシュに入れ、質問に意味の近い FAQ を KNN（近い順に K 件）で探します。最後に、カテゴリで絞ってから近い順に探します。

- 作るもの: Azure OpenAI のリソース 1つと、埋め込みモデル `text-embedding-3-small` のデプロイ 1つ、Redis のインデックス 1つ（`idx:faq`）
- 使うもの: L4-2 のインスタンス（RediSearch つき）と、自分へのアクセス ポリシーの割り当て。L4-2 のリソースグループを消した人は、L4-2 の手順1〜4と6の割り当てをやり直してから始めます
- 埋め込みモデルは、使ったトークンの量で料金がかかります。料金はリージョンとデプロイの種類で変わるので、料金のページで確かめてください
- 待ち時間があります。Azure OpenAI のリソースとデプロイの作成に、それぞれ1分ほどかかります
- コードは [vector.py](vector.py) です

## 前提

- L4-2 を終えていること
- L4-1 の座学で、ベクトル インデックス（HNSW と FLAT、距離の種類）を見ていること

### 1. 変数を決める

```bash
cd 04_redis/L4-3_vector
RG=rg-ai200-redis
LOCATION=japaneast
REDIS=$(az redisenterprise list --resource-group $RG --query "[0].name" -o tsv)
export REDIS_HOST=$(az redisenterprise show --cluster-name $REDIS --resource-group $RG --query hostName -o tsv)
AOAI=ai200-aoai-$RANDOM
echo $REDIS $AOAI
```

`REDIS` には L4-2 で作ったインスタンスの名前が入ります。`AOAI` は、これから作る Azure OpenAI のリソースの名前です。

### 2. 事前準備：パッケージを入れる

```bash
pip install -r requirements.txt
```

L4-2 の3つに、Azure OpenAI を呼ぶための `openai` と、ベクトルをバイト列にするための `numpy` が加わります。

### 3. Azure OpenAI のリソースを作り、埋め込みモデルをデプロイする

```bash
az cognitiveservices account create --name $AOAI --resource-group $RG --location $LOCATION \
  --kind OpenAI --sku S0 --custom-domain $AOAI --query properties.provisioningState -o tsv
az cognitiveservices account deployment create --name $AOAI --resource-group $RG \
  --deployment-name text-embedding-3-small --model-name text-embedding-3-small --model-version 1 \
  --model-format OpenAI --sku-name Standard --sku-capacity 10 --query properties.provisioningState -o tsv
MY_ID=$(az ad signed-in-user show --query id -o tsv)
AOAI_ID=$(az cognitiveservices account show --name $AOAI --resource-group $RG --query id -o tsv)
az role assignment create --assignee $MY_ID --role "Cognitive Services OpenAI User" --scope $AOAI_ID -o none
export AOAI_ENDPOINT=https://$AOAI.openai.azure.com/openai/v1/
```

- 2つのコマンドとも、1分ほどで `Succeeded` と出ます
- 「Cognitive Services OpenAI User」は、埋め込みモデルを呼ぶためのロールです。`-o none` で結果を表示しません（結果には、サブスクリプションの ID を含む長い ID が出るためです）
- 手順5で 401 や 403 が出たら、ロールがまだ効いていないことがあります。数分待ってからやり直します

### 4. ベクトル インデックスを作る

```bash
python vector.py create-index
python vector.py info
```

- `create-index` は、`FT.CREATE` で、`doc:` で始まるハッシュを対象にしたインデックス `idx:faq` を作ります。フィールドは、カテゴリ（TAG）、質問と答え（TEXT）、ベクトル（VECTOR）の4つです
- ベクトルのフィールドは、アルゴリズムが HNSW、型が FLOAT32、次元が 1536、距離がコサインです。次元は、埋め込みモデル `text-embedding-3-small` の出す次元に合わせます
- `info` は、まだ `文書 0 件` です

### 5. FAQ を埋め込んで入れる

```bash
python vector.py load
python vector.py info
```

- `load` は、10件の FAQ の「質問 答え」を埋め込み、ハッシュ `doc:f01`〜`doc:f10` に入れます。ベクトルは FLOAT32 のバイト列で入れるので、1件 6144 バイト（1536 × 4）です
- インデックスは、`doc:` で始まるハッシュが書かれると、自動で取り込みます。`info` は `文書 10 件` になります

### 6. 意味の近い FAQ を探す

```bash
python vector.py search "スマホを買い替えた"
```

- 質問を同じデプロイで埋め込み、`KNN 3` で近い順に3件を出します
- 左の数は、コサイン距離です。**0 に近いほど、意味の近い FAQ です**。いちばん上は、多要素認証の端末を新しいスマートフォンに移す FAQ です。「スマホ」「買い替え」という語は、FAQ には書いてありません

### 7. カテゴリで絞ってから探す

```bash
python vector.py search "なくしてしまったときは"
python vector.py search "なくしてしまったときは" アカウント
```

- 1つ目は、すべての FAQ から探します。いちばん上は、総務の入館証の FAQ です
- 2つ目は、`@category:{アカウント}` で、カテゴリがアカウントの FAQ だけに絞ってから、近い順に探します。入館証の FAQ は出なくなり、パスワードの FAQ がいちばん上になります

### 8. 後片付け

インデックスと `doc:` のキーを消し、Azure OpenAI のリソースを消してから、リソースグループごと削除します。

```bash
python vector.py drop
az cognitiveservices account delete --name $AOAI --resource-group $RG
az cognitiveservices account purge --name $AOAI --resource-group $RG --location $LOCATION
az cognitiveservices account list-deleted --query "[?name=='$AOAI'].name" -o tsv
az group delete --name $RG --yes --no-wait
az group exists --name $RG
```

- Azure OpenAI のリソースは、削除すると、しばらく削除済みとして残ります。`purge` で完全に消します。`list-deleted` で何も出なければ消えています
- リソースグループの削除には数分かかります。しばらくしてから `az group exists` を実行し、`false` と出れば消えています
