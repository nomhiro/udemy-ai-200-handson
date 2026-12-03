# L1-8 AKS と Container Apps のトラブルを調べる

このレクチャーでは、Container Apps と AKS で、わざと4つの失敗を起こし、症状から、どこを見れば原因が分かるかを確かめてから直します。

| | 起こす失敗 | 症状 | 見る所 |
|---|---|---|---|
| Container Apps | 無いタグのイメージでデプロイする | コマンドは成功するのに、新しいリビジョンが動かない | リビジョンの状態、system ログ |
| Container Apps | 環境変数の名前を間違える | レプリカが再起動を繰り返す | レプリカの再起動の回数、console ログ |
| AKS | 無いタグのイメージに更新する | 新しい Pod が `ImagePullBackOff` | `kubectl describe pod` の Events |
| AKS | Service のセレクターを間違える | 外部 IP に届かない | `kubectl describe service` の Endpoints、`kubectl port-forward` |

- 作るもの: リソースグループ 1つ（`rg-ai200-l1-8`）に、ACR 1つ（Basic）、Container Apps の環境 1つとコンテナー アプリ 2つ、Service Bus の名前空間 1つ（Basic）、AKS のクラスター 1つ（ノード 1台）。最後に、リソースグループごと削除します
- リソースグループを消すまで、料金がかかることがあります。AKS のノードは仮想マシンとして料金がかかります。料金はリージョンや SKU で変わるので、料金のページで確かめてください
- 事前準備に10〜15分ほどかかります。失敗が画面に出るまで、2〜3分待つ手順もあります。後片付けの削除には、20分以上かかることがあります

## 前提

- [L0-2](../../00_intro/L0-2_setup/README.md) の手順で、Azure にサインインしていること
- [L1-5](../L1-5_container-apps/README.md) と [L1-7](../L1-7_aks/README.md) を終えていること（リソースは消してあって構いません。この手順で作り直します）
- ロールを割り当てられる権限（サブスクリプションの所有者など）があること

### 1. 変数を決める

```bash
cd 01_containers/app
RG=rg-ai200-l1-8
LOCATION=japaneast
SUFFIX=$RANDOM
ACR_NAME=ai200acr$SUFFIX
ENV_NAME=ai200-env
APP=ai200-web
WORKER=ai200-worker
SB_NAME=ai200-sb-$SUFFIX
AKS_NAME=ai200-aks
echo $SUFFIX
```

### 2. 事前準備：イメージ、Container Apps、Service Bus、AKS を作る

L1-5 と L1-7 で作ったものを、まとめて作り直します。一つ一つのコマンドの意味は、L1-5 と L1-7 の README を見てください。

```bash
az extension add --name containerapp --upgrade
az group create --name $RG --location $LOCATION --query properties.provisioningState -o tsv
az acr create --resource-group $RG --name $ACR_NAME --sku Basic --query loginServer -o tsv
az acr build --registry $ACR_NAME --image webapp:v1 --build-arg APP_VERSION=v1 .
az containerapp env create --name $ENV_NAME --resource-group $RG --location $LOCATION --logs-destination azure-monitor --query properties.provisioningState -o tsv
az containerapp create --name $APP --resource-group $RG --environment $ENV_NAME \
  --image $ACR_NAME.azurecr.io/webapp:v1 --revision-suffix v1 \
  --registry-server $ACR_NAME.azurecr.io --registry-identity system \
  --ingress external --target-port 8000 --min-replicas 1 --query properties.latestRevisionName -o tsv
FQDN=$(az containerapp show --name $APP --resource-group $RG --query properties.configuration.ingress.fqdn -o tsv)
az servicebus namespace create --name $SB_NAME --resource-group $RG --location $LOCATION --sku Basic --query provisioningState -o tsv
az servicebus queue create --name orders --namespace-name $SB_NAME --resource-group $RG --query name -o tsv
SB_CONN=$(az servicebus namespace authorization-rule keys list --name RootManageSharedAccessKey --namespace-name $SB_NAME --resource-group $RG --query primaryConnectionString -o tsv)
az aks create --resource-group $RG --name $AKS_NAME \
  --node-count 1 --node-vm-size Standard_D2s_v5 --tier free \
  --generate-ssh-keys --attach-acr $ACR_NAME --query provisioningState -o tsv
```

最後のコマンドが `Succeeded` と出たら、次に進みます。Web アプリは、最小のレプリカ数を 1 にしています。0 にならないので、待ったあとでも、すぐに答えが返ります。

## Container Apps

### 3. 正常なときの、ログと状態を見る

```bash
curl -s -m 10 https://$FQDN/
az containerapp logs show --name $APP --resource-group $RG --tail 5 --format text
az containerapp revision list --name $APP --resource-group $RG \
  --query "[].{name:name, provisioning:properties.provisioningState, running:properties.runningState, health:properties.healthState}" -o table
```

- `az containerapp logs show` は、`--type` を省くと console ログを出します。console ログは、コンテナーが標準出力と標準エラーに書いたものです。ここでは、gunicorn が `Listening at: http://0.0.0.0:8000` と書いています
- もう1つの system ログは、Container Apps のサービスが書くログで、`--type system` で出します
- リビジョンの状態は、作られたか（`provisioning`）、動いているか（`running`）、正常か（`health`）の3つで見ます

### 4. 失敗1：無いタグのイメージでデプロイする

ACR に無い `webapp:v9` を指定して、更新します。

```bash
az containerapp update --name $APP --resource-group $RG --image $ACR_NAME.azurecr.io/webapp:v9 --revision-suffix v9 --query properties.provisioningState -o tsv
```

コマンドは `Succeeded` で返ります。成功と出ても、新しいリビジョンが動いたとは限りません。リビジョンの状態を見ます。

```bash
az containerapp revision list --name $APP --resource-group $RG \
  --query "[].{name:name, running:properties.runningState, traffic:properties.trafficWeight}" -o table
```

`ai200-web--v9` は `Activating` のまま進みません（時間がたつと `ActivationFailed` に変わることもあります）。一覧の `traffic` は、v9 が 100、v1 が 0 と出ます。ところが、curl すると、v1 が答えます。リビジョンのモードはシングルなので、新しいリビジョンの準備ができるまで、トラフィックは v1 に残ります。一覧の割合は設定で、実際に答えているリビジョンは、応答で確かめます。

```bash
curl -s -m 10 https://$FQDN/
```

原因は、system ログで分かります。system ログは JSON の形でだけ出せるので、`v9` を含む行の、メッセージの部分だけを取り出します。

```bash
az containerapp logs show --name $APP --resource-group $RG --type system --tail 100 --format json | grep v9 | grep -o '"Msg": "[^"]*' | sort | uniq -c
```

`Image ... webapp:v9 not found in registry.` と出ます。何も出ないときは、1分ほど待ってからやり直します。ACR に、そのタグのイメージがありません。正しいタグで更新し直して直します。

```bash
az containerapp update --name $APP --resource-group $RG --image $ACR_NAME.azurecr.io/webapp:v1 --revision-suffix v1fix --query properties.latestRevisionName -o tsv
```

### 5. 失敗2：環境変数の名前を間違える

worker を、環境変数の名前を間違えて作ります。`worker.py` が読むのは `SERVICEBUS_CONNECTION` ですが、`SERVICEBUS_CONN` と書きます。様子を見やすくするため、最小のレプリカ数を 1 にします。

```bash
az containerapp create --name $WORKER --resource-group $RG --environment $ENV_NAME \
  --image $ACR_NAME.azurecr.io/webapp:v1 \
  --registry-server $ACR_NAME.azurecr.io --registry-identity system \
  --command python --args worker.py \
  --secrets "sb-conn=$SB_CONN" \
  --env-vars SERVICEBUS_CONN=secretref:sb-conn QUEUE_NAME=orders \
  --min-replicas 1 --max-replicas 1 --query properties.latestRevisionName -o tsv
```

2〜3分待ってから、レプリカの状態と、再起動の回数を見ます。

```bash
az containerapp replica list --name $WORKER --resource-group $RG \
  --query "[].{name:name, state:properties.runningState, restarts:properties.containers[0].restartCount}" -o table
```

`restarts` が増えていきます。コンテナーが起動してすぐ終わり、再起動を繰り返しています。原因は console ログで分かります。

```bash
az containerapp logs show --name $WORKER --resource-group $RG --tail 10 --format text
```

Python の Traceback と、`KeyError: 'SERVICEBUS_CONNECTION'` が出ます。環境変数の名前を直します。環境変数の変更は、新しいリビジョンを作ります。

```bash
az containerapp update --name $WORKER --resource-group $RG \
  --remove-env-vars SERVICEBUS_CONN --set-env-vars SERVICEBUS_CONNECTION=secretref:sb-conn \
  --query properties.latestRevisionName -o tsv
```

1〜2分待ってから、もう一度 console ログを見ます。`waiting for messages on orders` と出れば、直っています。

```bash
az containerapp logs show --name $WORKER --resource-group $RG --tail 5 --format text
```

## AKS

### 6. マニフェストでデプロイする

L1-7 のマニフェストを使います。

```bash
sudo az aks install-cli
az aks get-credentials --resource-group $RG --name $AKS_NAME --overwrite-existing
cd ../L1-7_aks
sed "s/<ACR_NAME>/$ACR_NAME/" deployment.yaml | kubectl apply -f -
kubectl apply -f service.yaml
kubectl rollout status deployment/webapp
IP=$(kubectl get service webapp -o jsonpath='{.status.loadBalancer.ingress[0].ip}')
curl -s -m 10 http://$IP/
```

`--overwrite-existing` は、L1-7 で同じ名前のクラスターの情報を `~/.kube/config` に書いたときに、確かめずに上書きするためです。付けないと `Overwrite? (y/n)` と聞かれます。`IP` が空のときは、少し待ってから `IP=` の行をやり直します。

### 7. 失敗3：無いタグのイメージに更新する

```bash
kubectl set image deployment/webapp webapp=$ACR_NAME.azurecr.io/webapp:v9
kubectl get pods
```

30秒ほど待って `kubectl get pods` をやり直すと、新しい Pod の `STATUS` が `ErrImagePull` か `ImagePullBackOff` になります。古い3つの Pod は `Running` のままで、アプリは答え続けます（`maxUnavailable: 0` なので、新しい Pod の準備ができるまで、古い Pod を止めません）。

```bash
curl -s -m 10 http://$IP/
```

原因は、Pod の Events で分かります。`Running` ではない Pod の名前を選んで、describe します。

```bash
POD=$(kubectl get pods --no-headers | awk '$3!="Running"{print $1}' | head -1)
kubectl describe pod $POD | sed -n '/^Events:/,$p'
```

`Failed to pull image ...webapp:v9` と、`NotFound` が出ます。ACR に、そのタグのイメージがありません。同じメッセージの後ろに `401 Unauthorized` も出ます。AKS はいつも認証なしでの取得も試すので、イメージの名前やタグが違うと、401 も一緒に出ることがあります。同じ ACR の v1 は取れているので、権限の問題ではありません。読むのは `NotFound` の部分です。Events は、起きてから1時間で消えます。

1つ前に戻して直します。

```bash
kubectl rollout undo deployment/webapp
kubectl rollout status deployment/webapp
```

`rollout undo` では `Warning: resource deployments/webapp was previously managed with 'kubectl apply'.` と出ます。`kubectl apply` で作った Deployment を `rollout undo` で戻しても、apply の記録（`last-applied-configuration`）は戻らない、という注意です。このあと Deployment を apply し直さないので、そのまま進みます。

### 8. 失敗4：Service のセレクターを間違える

セレクターを間違えた Service（[service-typo.yaml](service-typo.yaml)）で、上書きします。

```bash
kubectl apply -f ../L1-8_troubleshoot/service-typo.yaml
sleep 10
curl -s -m 10 -o /dev/null -w '%{http_code}\n' http://$IP/
```

apply のあと、変更が反映されるまで10秒待ってから curl しています。`000` と出ます。HTTP の応答を1つも受け取れなかった、という意味です。`200` と出たときは、まだ前の設定で届いています。数秒待ってから、curl の行をやり直します。Service が、どの Pod につながっているかを見ます。

```bash
kubectl describe service webapp | grep -E "Selector|Endpoints"
kubectl get pods --show-labels
```

- Service の `Selector` は `app=web-app` で、`Endpoints` には何も出ません。つながっている Pod がありません
- Pod のラベルは `app=webapp` です。Service のセレクターと Pod のラベルが合っていないので、Service は Pod を見つけられません

Pod そのものが答えるかを、Service を通さずに確かめます。`kubectl port-forward` は、手元のポートを、Pod のポートにつなぎます。

```bash
kubectl port-forward deployment/webapp 8080:8000 &
sleep 3
curl -s -m 10 http://localhost:8080/
kill %1
```

Pod は答えます。そのため、問題は Pod ではなく、Service の側にあると分かります。正しい Service で上書きして直します。

```bash
kubectl apply -f service.yaml
kubectl describe service webapp | grep -E "Selector|Endpoints"
curl -s -m 10 http://$IP/
```

`Endpoints` に Pod の IP アドレスが3つ並び、外部 IP から答えが返ります。

### 9. 後片付け

```bash
NODE_RG=$(az aks show --resource-group $RG --name $AKS_NAME --query nodeResourceGroup -o tsv)
az group delete --name $RG --yes
az group exists --name $RG
az group exists --name $NODE_RG
```

`az group delete` は、削除が終わるまで戻りません。2つとも `false` と出れば、削除できています。
