# udemy-ai-200-handson

Udemy 講座「【AI-200対策】Azure AI Cloud Developer 座学＋ハンズオン講座」の**ハンズオンの教材**です。レクチャーごとのフォルダに、手順の README と、Python のコード、Azure のリソースを作る Bicep・Azure CLI のコマンドが入っています。

ハンズオンでは、コードをゼロから書くのではなく、用意したコードを動かし、結果を見てから、コードが何をしているかを読み解きます。

## 環境の選び方

| | GitHub Codespaces（推奨） | ローカルの環境 |
|---|---|---|
| 準備 | ブラウザだけ。Python と Azure CLI は入った状態で開く | Python と Azure CLI を自分で入れる |
| 動画との違い | 動画と同じ画面 | OS によってコマンドや画面が少し違う |
| 費用 | GitHub の無料の使用枠を超えると、Codespaces の料金がかかる | かからない |

講座の動画は Codespaces で撮っています。

### Codespaces で開く

1. このリポジトリのページで、緑の **Code** ボタンを押す
2. **Codespaces** タブで **Create codespace on main** を押す
3. ブラウザに VS Code の画面が開き、下のターミナルが使えるようになるまで待つ（作るときは少し時間がかかります）
4. 「このフォルダー内のファイルの作成者を信頼しますか?」と聞かれたら、**フォルダーを信頼して続行** を押す

Fork しなくても Codespace は作れます。自分の変更を GitHub に残したいときは、先に Fork して、Fork したリポジトリから Codespace を作ってください。
Codespaces の利用は、Codespace を作った人の GitHub アカウントに課金されます。無料の使用枠と料金は [GitHub のドキュメント](https://docs.github.com/billing/managing-billing-for-your-products/managing-billing-for-github-codespaces/about-billing-for-github-codespaces)で確かめてください。

### ローカルの環境で開く

次を入れてから、このリポジトリを clone します。

- Python 3.12 以上（https://www.python.org/downloads/ ）
- Azure CLI（https://learn.microsoft.com/cli/azure/install-azure-cli ）
- Bicep（Azure CLI を入れたあと `az bicep install`）
- Git、VS Code（推奨）

```bash
git clone https://github.com/<あなたのアカウント>/udemy-ai-200-handson.git
cd udemy-ai-200-handson
```

README のコマンドは bash で書いています。Windows では Git Bash か WSL で実行してください。

## 最初にやること

[00_intro/L0-2_setup](00_intro/L0-2_setup/README.md) の手順で、サインイン・予算とアラート・後片付けの練習を済ませてください。

## 費用の注意

- ハンズオンでは、ご自分の Azure サブスクリプションにリソースを作るので、利用料がかかります
- レクチャーごとに `rg-ai200-` で始まるリソースグループを作り、終わったら丸ごと削除します。削除するまで料金はかかり続けることがあります
- 予算のアラートは知らせるだけで、リソースを止めません

## フォルダの構成

```
udemy-ai-200-handson/
├── .devcontainer/        # Codespaces の環境（Python 3.12・Azure CLI・Bicep）
├── 00_intro/
│   └── L0-2_setup/       # 環境の準備（予算とアラート・後片付けの練習）
├── 01_containers/
│   ├── app/              # 第1章のサンプルアプリ（Flask の Web アプリと、Service Bus の worker）
│   ├── L1-2_acr/         # ACR でイメージをビルドし、管理する
│   ├── L1-3_app-service/ # App Service にコンテナーをデプロイする
│   ├── L1-5_container-apps/ # Container Apps のリビジョンと KEDA
│   ├── L1-7_aks/         # AKS にデプロイし、更新と戻しを試す
│   └── L1-8_troubleshoot/ # コンテナーの失敗を、ログとイベントで切り分ける
├── 02_cosmos/
│   ├── data/             # 第2章の会話のメッセージ（messages.json）
│   ├── L2-2_sdk/         # Python の SDK で Cosmos DB に接続し、書いて読む
│   ├── L2-3_indexing/    # インデックスポリシーを変えて、RU を測る
│   ├── L2-5_vector/      # Cosmos DB でベクトル検索する
│   └── L2-6_changefeed/  # 変更フィードで新しいメッセージを受け取る
├── 03_postgres/
│   ├── data/             # 第3章の社内の文書の塊（chunks.json）
│   ├── L3-2_schema/      # SDK で PostgreSQL に接続し、表を作る
│   ├── L3-3_vector/      # pgvector でベクトル検索し、インデックスで速くする
│   ├── L3-4_rag/         # メタデータで絞り込む RAG の検索
│   └── L3-5_connections/ # 接続を最適化する
├── 04_redis/
│   ├── data/             # 第4章の FAQ（faq.json）
│   ├── L4-2_cache/       # キャッシュ・有効期限・無効化を実装する
│   └── L4-3_vector/      # ベクトル インデックスで、意味の近い FAQ を探す
├── 05_connect/
│   ├── L5-2_servicebus/  # Service Bus で処理を受け渡す（キュー・配信不能キュー・トピック）
│   ├── L5-3_eventgrid/   # Event Grid でイベントを流す（フィルター・再試行）
│   └── L5-5_functions/   # Functions でサーバーレス API を作り、デプロイする
└── 06_secure-monitor/
    ├── L6-2_keyvault/    # Key Vault でシークレットを取得し、ローテーションする
    ├── L6-3_appconfig/   # App Configuration で構成を取得する
    ├── L6-5_opentelemetry/ # OpenTelemetry でトレースする
    └── L6-6_kql/         # KQL でログとメトリックを分析する
```

レクチャーは講座の進みに合わせて足していきます。
