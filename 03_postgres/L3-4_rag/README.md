# L3-4 メタデータで絞り込む RAG の検索

このレクチャーでは、RAG の取得の部分を作ります。質問に意味の近い塊を取り出すとき、分類や更新日といったメタデータの条件も付けます。1つの SQL の中で、`WHERE` で条件を付け、`ORDER BY` で意味の近い順に並べます。最後に、取り出した塊から、モデルに渡す文脈を組みます。

- 作るもの: ありません
- 使うもの: L3-2 のサーバー・表 `chunks`（L3-3 で埋め込みを入れたもの）・ロール `ai200dev`、L3-3 の Azure OpenAI の埋め込みモデル。L3-3 を終えてから始めます
- このレクチャーでは、回答を作るモデルは呼びません。モデルに渡す文脈を組むところまでです
- コードは [rag.py](rag.py) です

## 前提

- L3-3 を終えていること（表 `chunks` の埋め込み、Azure OpenAI のリソースと、自分に付けたロール）

### 1. 変数を決める

```bash
cd 03_postgres/L3-4_rag
RG=rg-ai200-postgres
LOCATION=japaneast
SERVER=$(az postgres flexible-server list --resource-group $RG --query "[0].name" -o tsv)
export PGHOST=$(az postgres flexible-server show --resource-group $RG --name $SERVER --query fullyQualifiedDomainName -o tsv)
AOAI=$(az cognitiveservices account list --resource-group $RG --query "[0].name" -o tsv)
export AOAI_ENDPOINT=https://$AOAI.openai.azure.com/openai/v1/
echo $SERVER $AOAI
```

`SERVER` と `AOAI` には、L3-2 と L3-3 で作ったリソースの名前が入ります。

### 2. 事前準備：パッケージを入れる

```bash
pip install -r requirements.txt
```

L3-3 と同じ4つです。

### 3. 絞らずに取り出す

```bash
python rag.py "経費の申請は、いつまでに出せばいいですか？"
```

意味の近い順に3件が出ます。規程は改訂されていて、2025年版と2026年版の両方が上に来ます。このまま文脈に入れると、古い規程をもとにした回答になるおそれがあります。

### 4. 更新日で絞ってから取り出す

```bash
python rag.py "経費の申請は、いつまでに出せばいいですか？" --since 2026-01-01
```

- `--since` を付けると、SQL に `WHERE updated_at >= %s` が加わります。2026年以降に更新された塊の中から、近い順に3件を取り出します
- 取り出す3件から2025年版が消え、2026年版だけが残ります

### 5. 分類と更新日で絞り、モデルに渡す文脈を見る

```bash
python rag.py "料金は、どう決まりますか？" --category 料金 --since 2026-01-01
```

- `--category` で `category = %s` が加わり、2つの条件が `AND` でつながります。条件の値は、どちらも `%s` のパラメーターで渡します
- 「モデルに渡す文脈」には、取り出した塊の題名・更新日・本文が、番号付きで並びます。回答を作るモデルには、この文脈と質問を渡します。題名と更新日があると、回答の出典を示せます

### 6. 後片付け

L3-5 では、埋め込みモデルを使いません。Azure OpenAI のリソースは、ここで消します。削除したリソースは、しばらく削除済みとして残り、その間は同じ名前で作り直せません。最後に完全に消します（purge）。

```bash
az cognitiveservices account delete --name $AOAI --resource-group $RG
az cognitiveservices account purge --name $AOAI --resource-group $RG --location $LOCATION
az cognitiveservices account list-deleted --query "[?name=='$AOAI'].name" -o tsv
```

最後のコマンドで何も出なければ、完全に消えています。サーバーは L3-5 で使うので残します。ここで終えるときは、L3-2 の手順9でリソースグループごと削除します。
