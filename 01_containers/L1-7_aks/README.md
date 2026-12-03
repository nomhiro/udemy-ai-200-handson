# L1-7 AKS にマニフェストでデプロイし、更新する

このレクチャーでは、第1章のサンプルアプリを、Azure Kubernetes Service（AKS）のクラスターで動かします。マニフェストを `kubectl apply` で渡して3つの Pod で動かし、イメージを v2 に変えてローリング更新します。更新の途中もアプリが答え続けることを確かめてから、`kubectl rollout undo` で v1 に戻します。

- 作るもの: リソースグループ 1つ（`rg-ai200-l1-7`）、ACR 1つ（Basic）、AKS のクラスター 1つ（ノード 1台）。クラスターのノードなどは、AKS が別のリソースグループ（名前が `MC_` で始まる）に作ります。最後に、リソースグループごと削除します
- ノードは仮想マシンとして料金がかかります。ロード バランサーや、LoadBalancer の Service に付く外部 IP アドレスにも、料金がかかることがあります。料金はリージョンや SKU で変わるので、料金のページで確かめてください
- クラスターの作成に約6分かかります
- マニフェストは、このフォルダーの [deployment.yaml](deployment.yaml) と [service.yaml](service.yaml) です

## 前提

- [L0-2](../../00_intro/L0-2_setup/README.md) の手順で、Azure にサインインしていること
- L1-6 の座学で、クラスターの部品と、Deployment・Service を見ていること
- ロールを割り当てられる権限（サブスクリプションの所有者など）があること。手順3の `--attach-acr` が、クラスターに ACR のロールを割り当てます

### 1. 変数を決める

```bash
cd 01_containers/app
RG=rg-ai200-l1-7
LOCATION=japaneast
SUFFIX=$RANDOM
ACR_NAME=ai200acr$SUFFIX
AKS_NAME=ai200-aks
echo $SUFFIX
```

ターミナルを開き直すと変数は消えます。そのときは、表示された数字を `SUFFIX=` に入れて、手順1をやり直します。

### 2. 事前準備：ACR を作り、イメージを作る

```bash
az group create --name $RG --location $LOCATION --query properties.provisioningState -o tsv
az acr create --resource-group $RG --name $ACR_NAME --sku Basic --query "{loginServer:loginServer, mode:roleAssignmentMode}" -o table
az acr build --registry $ACR_NAME --image webapp:v1 --build-arg APP_VERSION=v1 .
az acr build --registry $ACR_NAME --image webapp:v2 --build-arg APP_VERSION=v2 .
```

`mode` の列が `LegacyRegistryPermissions` なら、手順3の `--attach-acr` が使えます。`AbacRepositoryPermissions`（ABAC のモード）の ACR では、`--attach-acr` は使えません。

### 3. AKS のクラスターを作る

```bash
az aks create --resource-group $RG --name $AKS_NAME \
  --node-count 1 --node-vm-size Standard_D2s_v5 --tier free \
  --generate-ssh-keys --attach-acr $ACR_NAME \
  --query "{state:provisioningState, version:kubernetesVersion, nodeResourceGroup:nodeResourceGroup}" -o table
```

- ノードの数と VM のサイズは、明示します。VM のサイズを省くと、AKS が空きとクォータから選ぶので、費用が読めません
- `--attach-acr` は、ノードが使うマネージド ID に、ACR からの取得だけを許す AcrPull のロールを割り当てます。そのため、ACR のパスワードを使わずに、イメージを取れます
- `nodeResourceGroup` の列は、ノードなどが入るリソースグループの名前です

### 4. kubectl で、クラスターにつなぐ

```bash
sudo az aks install-cli
az aks get-credentials --resource-group $RG --name $AKS_NAME
kubectl get nodes
```

- `az aks install-cli` は、`kubectl` を入れます。入っている環境では要りません
- `az aks get-credentials` は、クラスターにつなぐための情報を、`~/.kube/config` に書きます
- ノードが1台、`Ready` と出ます

### 5. マニフェストでデプロイする

```bash
cd ../L1-7_aks
sed "s/<ACR_NAME>/$ACR_NAME/" deployment.yaml | kubectl apply -f -
kubectl apply -f service.yaml
kubectl rollout status deployment/webapp
kubectl get pods
kubectl get service webapp
```

- `deployment.yaml` のイメージは `<ACR_NAME>.azurecr.io/webapp:v1` と書いてあります。`sed` で ACR の名前に置き換えてから、`kubectl apply -f -` に渡しています
- Deployment は、Pod を3つ（`replicas: 3`）動かします。Service は `type: LoadBalancer` で、外部の IP アドレスの 80 番を、Pod の 8000 番につなぎます
- `EXTERNAL-IP` が `<pending>` のときは、少し待ってから `kubectl get service webapp` をやり直します

```bash
IP=$(kubectl get service webapp -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
curl -s -m 10 http://$IP/
```

`"version":"v1"` が返ります。`host` は、答えた Pod の名前です。

### 6. v2 にローリング更新する

`deployment.yaml` のイメージのタグを v2 に変えて、apply し直します。apply した直後から、30回 curl して、答えたバージョンを並べます。

```bash
sed -i 's/webapp:v1/webapp:v2/' deployment.yaml
sed "s/<ACR_NAME>/$ACR_NAME/" deployment.yaml | kubectl apply -f -
for i in $(seq 30); do curl -s -m 10 http://$IP/ | grep -o '"version":"v[0-9]"'; sleep 0.5; done | uniq -c
kubectl rollout status deployment/webapp
kubectl get pods
```

- apply すると `deployment.apps/webapp configured` と出ます。すでにある Deployment を、マニフェストの内容に合わせて更新します
- 答えは v1 から v2 に切り替わり、最後は v2 だけになります。v1 が何回答えるかや、v1 と v2 が交互に出るかは、実行のたびに変わります
- `deployment.yaml` の `maxSurge: 1` は、更新の途中で、3つより1つ多く作ってよいという意味です。`maxUnavailable: 0` は、止めてよい Pod が 0 という意味なので、答える Pod は3つより減りません。新しい Pod の準備ができてから、古い Pod を1つずつ止めます
- 準備ができたかどうかは、`readinessProbe` で決めた `/health` が答えるかで見ます
- Pod の名前が、すべて新しい名前に入れ替わります

### 7. v1 に戻す

```bash
kubectl rollout undo deployment/webapp
kubectl rollout status deployment/webapp
for i in $(seq 5); do curl -s -m 10 http://$IP/ | grep -o '"version":"v[0-9]"'; done | uniq -c
```

v1 に戻ります。`kubectl rollout undo` は、クラスターの Deployment の Pod のテンプレート（イメージなど）を、1つ前に戻すだけで、手元の `deployment.yaml` は v2 のままです。マニフェストを正として管理するなら、ファイルも戻しておきます。

```bash
sed -i 's/webapp:v2/webapp:v1/' deployment.yaml
```

### 8. 後片付け

```bash
NODE_RG=$(az aks show --resource-group $RG --name $AKS_NAME --query nodeResourceGroup -o tsv)
az group delete --name $RG --yes
az group exists --name $RG
az group exists --name $NODE_RG
```

2つとも `false` と出れば、削除できています。クラスターを消すと、`MC_` で始まるリソースグループも一緒に消えます。削除には10分ほどかかることがあります。
