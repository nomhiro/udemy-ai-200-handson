# L1-2 ACR でイメージをビルドし、管理する

このレクチャーでは、Azure Container Registry（ACR）を作り、第1章のサンプルアプリのイメージを、ACR の上でビルドします。タグでバージョンを分け、Azure Container Registry タスクで、決まった時刻にビルドするしくみも作ります。

- 作るもの: リソースグループ 1つ（`rg-ai200-l1-2`）、ACR 1つ（Basic）。最後に、リソースグループごと削除します
- 手元に Docker が無くても進められます。ビルドは ACR の上で動きます
- サンプルアプリは [../app](../app) です。第1章のほかのハンズオン（App Service・Container Apps・AKS）でも、同じアプリを使います

## 前提

- [L0-2](../../00_intro/L0-2_setup/README.md) の手順で、Azure にサインインしていること
- 無料のクレジットだけのサブスクリプションでは、ACR タスクの実行が一時的に止められていることがあります。そのときは手順4のビルドが始まりません

### 1. 変数を決める

```bash
cd 01_containers/app
RG=rg-ai200-l1-2
LOCATION=japaneast
ACR_NAME=ai200acr$RANDOM
echo $ACR_NAME
```

ACR の名前は Azure 全体で重ならない名前にします。使えるのは英数字だけで、5〜50 文字です（ハイフンは使えません）。`$RANDOM` で末尾に数字を付けています。

ターミナルを開き直すと変数は消えます。そのときは、表示された名前を `ACR_NAME=` に入れて、手順1をやり直します。

### 2. ACR を作る

```bash
az group create --name $RG --location $LOCATION --query properties.provisioningState -o tsv
```

```bash
az acr create --resource-group $RG --name $ACR_NAME --sku Basic --query "{loginServer:loginServer, sku:sku.name, adminUserEnabled:adminUserEnabled}" -o table
```

- `Basic` は、学び始めの用途に向いた、費用を抑えた SKU です。Premium だけの機能（タスクの専用エージェント プールなど）もありますが、このハンズオンのビルドとタスクは Basic で動きます
- `adminUserEnabled` が `False` になっています。ACR の管理者ユーザーは、既定で無効です。このハンズオンでは有効にしません

### 3. Dockerfile を読む

エディターで [Dockerfile](../app/Dockerfile) と [.dockerignore](../app/.dockerignore) を開きます。

- `ARG APP_VERSION` と `ENV APP_VERSION`: ビルドのときに渡したバージョンを、動いているアプリが返します
- `ENV PORT=8000` と `--bind 0.0.0.0`: 待ち受けるポートは 8000 です。`0.0.0.0` で待ち受けるので、コンテナーの外から届きます
- `.dockerignore`: ビルドに送らないファイルです。秘密の値を入れたファイル（`.env` など）を、イメージに入れないようにします

### 4. ACR の上でビルドする（クイック タスク）

```bash
az acr build --registry $ACR_NAME --image webapp:v1 --build-arg APP_VERSION=v1 .
```

- 末尾の `.` は、今いるフォルダー（`01_containers/app`）をビルドに使う、という意味です
- ビルドと、ACR への push が、1回のコマンドで済みます。最後に `Run ID: ... was successful` と出れば成功です
- `Waiting for an agent...` と出て、ビルドが始まるまで数分待つことがあります
- `--build-arg` に、パスワードなどの秘密の値を入れないでください。コマンドの値は、ACR の記録に残ることがあります

### 5. リポジトリとタグを確かめる

```bash
az acr repository list --name $ACR_NAME -o table
az acr repository show-tags --name $ACR_NAME --repository webapp -o table
```

リポジトリ `webapp` に、タグ `v1` があれば OK です。

### 6. イメージを ACR の上で動かして確かめる

```bash
az acr run --registry $ACR_NAME --cmd '$Registry/webapp:v1 printenv APP_VERSION' /dev/null
```

`$Registry` は、このレジストリの名前（`<ACR の名前>.azurecr.io`）に置き換わります。出力の終わりのほうに `v1` と出れば、ビルドのときに渡したバージョンが、イメージに入っています。

### 7. 新しいバージョンを、2つのタグでビルドする

```bash
az acr build --registry $ACR_NAME --image webapp:v2 --image webapp:latest --build-arg APP_VERSION=v2 .
```

```bash
az acr repository show-tags --name $ACR_NAME --repository webapp --detail --query "[].{tag:name, digest:digest}" -o table
```

- `v2` と `latest` のダイジェスト（イメージの中身から決まる値）が同じです。同じイメージに、2つのタグが付いています
- `v1` は残っています。新しいタグを付けても、古いバージョンは消えません

### 8. ACR タスクで、決まった時刻にビルドする

```bash
az acr task create --registry $ACR_NAME --name webapp-nightly --image 'webapp:{{.Run.ID}}' --context https://github.com/nomhiro/udemy-ai-200-handson.git#main:01_containers/app --file Dockerfile --schedule "0 21 * * *" --commit-trigger-enabled false --query "{name:name, timer:trigger.timerTriggers[0].schedule, baseImage:trigger.baseImageTrigger.status}" -o table
```

- `--context`: ビルドに使うソースです。GitHub のこのリポジトリの `01_containers/app` を使います
- `--image 'webapp:{{.Run.ID}}'`: タグに、実行ごとの ID が入ります。実行のたびに、違うタグのイメージができます
- `--schedule "0 21 * * *"`: 毎日 21:00 に動きます。時刻は UTC（協定世界時）なので、日本時間では毎朝 6:00 です
- `baseImage` が `Enabled` になっています。タイマーだけを指定しても、ベース イメージ（`python:3.12-slim`）が更新されたときに動くトリガーが、既定で付きます
- コミットで動くトリガーは、GitHub の個人用アクセス トークンが要るので、ここでは `--commit-trigger-enabled false` で付けません

### 9. タスクを手で動かして、実行の記録を見る

```bash
az acr task run --registry $ACR_NAME --name webapp-nightly
```

```bash
az acr task list-runs --registry $ACR_NAME -o table
az acr repository show-tags --name $ACR_NAME --repository webapp -o table
```

実行の記録に、手順4・6・7と、いまのタスクの実行が並びます。タグには、タスクの実行の ID（`ce4` のような値）が増えています。

### 10. ポータルで確かめる

1. [Azure ポータル](https://portal.azure.com) の上の検索欄に `container registries` と入れ、サービスの候補の **Container registries** を選ぶ（日本語の表示でも、サービス名は英語のままです）
2. 一覧の絞り込みの欄に `ai200` と入れ、作った ACR を選ぶ
3. 左のメニューの **サービス** → **リポジトリ** を選び、`webapp` を選んで、タグの一覧を見る
4. 左のメニューの **サービス** → **タスク** を選び、**実行** タブで、実行の記録を見る。手順4・6・7の実行は、タスクの列に「（クイック タスク）」と出ます

### 11. 後片付け

```bash
az group delete --name $RG --yes
az group exists --name $RG
```

`false` と出れば削除できています。ポータルの Container registries の一覧も更新して、0 件になったことを確かめます。タスクも ACR と一緒に消えます。

次のハンズオン（L1-3）では、最初に、このイメージを作り直す手順があります。ACR を残しておく必要はありません。
