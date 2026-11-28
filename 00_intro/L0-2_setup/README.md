# L0-2 ハンズオンの環境を準備する

このレクチャーでは、ハンズオンで使う道具を確かめ、サブスクリプションに予算とアラートを置き、後片付けの手順を一度練習します。

- 予算のアラートは**知らせるだけ**です。リソースは止まらず、課金も続きます。費用を止めるのは、リソースグループの削除です。
- 作るもの: 予算 1つ（講座の間は残します）、練習用のリソースグループ 1つ（このレクチャーの中で削除します）

## 前提

- Codespaces（推奨）か、ローカルの環境で、このリポジトリを開いていること（開き方はリポジトリ直下の [README](../../README.md)）
- 予算を作れる権限（サブスクリプションの所有者・共同作成者・Cost Management 共同作成者のどれか）
- 作ったばかりのサブスクリプションでは、予算を作れるようになるまで最大 48 時間かかることがあります

### 1. Azure にサインインする

```bash
az login
```

Codespaces では URL とコードが表示されます。ブラウザーでその URL を開き、コードを入れてサインインします（ローカルの環境では、サインインの画面が開きます）。サブスクリプションの選択を聞かれたら、ハンズオンで使うサブスクリプションの番号を入れます。

`No subscriptions found` と出て、多要素認証（MFA）を求めるメッセージにテナント ID が書かれているときは、そのテナントを指定してサインインし直します。

```bash
az login --tenant <テナント ID>
```

### 2. 使うサブスクリプションを確かめる

```bash
az account show --query "{name:name, state:state}" -o table
```

`state` が `Enabled` で、ハンズオンで使うサブスクリプションの名前が出れば OK です。違うときは、次で切り替えます。

```bash
az account set --subscription "<サブスクリプションの名前>"
```

### 3. 道具の版を確かめる

```bash
python --version
az version --query '"azure-cli"' -o tsv
az bicep version
```

3つとも版が表示されれば OK です。

### 4. 予算とアラートを作る

予算の定義は [budget.bicep](budget.bicep) です。月の予算の金額に対して、使った金額が 80% を超えたとき（実績）と、月末までに 100% を超えそうなとき（予測）に、メールで知らせます。

```bash
cd 00_intro/L0-2_setup
read -p "アラートを受け取るメールアドレス: " EMAIL
```

```bash
az deployment sub create --name budget-ai200 --location japaneast --template-file budget.bicep --parameters amount=5000 contactEmail="$EMAIL" --query "properties.provisioningState" -o tsv
```

`Succeeded` と出れば作成できています。`amount=5000` は例です。金額は、サブスクリプションの請求の通貨で、ご自分で決めてください。

### 5. ポータルで予算を確かめる

1. [Azure ポータル](https://portal.azure.com) の上の検索欄に「サブスクリプション」と入れ、候補の **サブスクリプション** を選ぶ
2. ハンズオンで使うサブスクリプションを選ぶ
3. 左のメニューの **コスト管理** → **予算** を選び、「名前で検索」の欄に `ai200` と入れる
4. `budget-ai200-handson` を選び、金額とアラートの条件（80% の実績・100% の予測）を確かめる

検索欄で「予算」を選ぶと、請求アカウントの範囲で一覧が開き、サブスクリプションに作った予算が出ないことがあります。そのときは上の手順でサブスクリプションから開きます。

### 6. 後片付けを練習する（リソースグループを作って消す）

この講座のハンズオンでは、レクチャーごとにリソースグループを作り、終わったら丸ごと削除します。ここでは、空のリソースグループで一度練習します。

```bash
az group create --name rg-ai200-l0-2 --location japaneast --query "properties.provisioningState" -o tsv
```

ポータルの検索欄で「リソース グループ」を開き、一覧の絞り込み欄に `ai200` と入れて、`rg-ai200-l0-2` があることを確かめます。

```bash
az group delete --name rg-ai200-l0-2 --yes
```

```bash
az group list --query "[?starts_with(name, 'rg-ai200')].name" -o tsv
```

何も表示されなければ削除できています。ポータルの一覧も更新して、0 件になったことを確かめます。

### 7. Codespace を止める

使い終わったら、Codespace を止めます。[github.com/codespaces](https://github.com/codespaces) の一覧で、この Codespace の右の「…」から **Stop codespace** を選びます。

## 講座を終えたら

予算は講座の間は残しておきます。講座を終えて不要になったら、次で削除します。

```bash
az consumption budget delete --budget-name budget-ai200-handson
```
