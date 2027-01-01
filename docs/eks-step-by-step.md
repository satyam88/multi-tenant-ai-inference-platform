# Run it on AWS EKS: step by step

This guide builds the multi-tenant AI platform on **AWS EKS**, from the first check to the clean-up. Two customers, **Tenant A** and **Tenant B**, share one model. Each has its own virtual cluster, key, limits, monitoring and web addresses.

> **Status (1 January 2027):** the files and Helm charts were checked, and the platform was tested on a laptop with kind. These steps have **not been run on AWS yet**. Use the check after each step, and stop if it does not match.

## 1. What we build

![Users connect over HTTPS to a load balancer with an ACM certificate. Route 53 points the names to the load balancer. It sends the traffic to the EKS cluster: host gateway, two tenant vClusters and LiteLLM on two normal nodes, and vLLM on a GPU node in Part 2](eks.png)

*Figure 1: The platform on AWS*

In **Part 1** vLLM and the GPUs are simulated and run on the normal nodes. In **Part 2** we add a GPU node with a real NVIDIA T4 and the real vLLM.

### What does it cost?

Prices for Oregon (us-west-2), December 2026, without tax and data transfer:

|  | Per hour | If left on for a day |
|---|---|---|
| **Part 1:** cluster, 2 nodes, load balancer, disks | 0.55 USD | 13 USD |
| **Part 1 and 2:** with the GPU node | 1.09 USD | 26 USD |

**The cost starts in Step 3 and stops only when you finish Step 18.** Plan about 3 hours and delete everything on the same day.

## 2. Before you start

| You need | Why |
|---|---|
| **AWS account** | A user that may create EKS, EC2, IAM, CloudFormation, ACM and Route 53 resources |
| **Domain in Route 53** | For the web addresses and the HTTPS certificate. The files use `example.com`; you change it in Step 1 |
| **Tools** | AWS CLI, eksctl, kubectl, Helm, Python 3 and OpenSSL. On Windows, use **Git Bash** |
| **Quota for Part 1** | 8 vCPUs of **Running On-Demand Standard instances** |
| **Quota for Part 2** | 4 vCPUs of **Running On-Demand G and VT instances**. New accounts have 0, so ask some days before |

Check the account, the tools and the two quotas:

```bash
aws sts get-caller-identity
eksctl version
kubectl version --client
helm version --short
aws service-quotas get-service-quota --region us-west-2 --service-code ec2 --quota-code L-1216C47A --query Quota.Value
aws service-quotas get-service-quota --region us-west-2 --service-code ec2 --quota-code L-DB2E81BA --query Quota.Value
```

**Check:** the first command shows the account you want to use. The last two show at least 8, and at least 4 for Part 2.

## 3. Part 1: the platform with simulated GPUs

### Step 1: Get the project

Clone the repo and put your own domain in the files:

```bash
git clone https://github.com/satyam88/multi-tenant-ai-inference-platform.git
cd multi-tenant-ai-inference-platform
MY_DOMAIN=your-domain.com
grep -rl 'example\.com' eks host-cluster tenants --include='*.yaml' | xargs perl -pi -e "s/example\.com/$MY_DOMAIN/g"
```

If the laptop lab is running, stop it. It uses the same ports:

```bash
docker stop tenant-lab-worker tenant-lab-control-plane
```

### Step 2: Load the settings

<details><summary>eks/env.sh</summary>

```bash
# env.sh - settings for the EKS lab. Run this in EVERY new terminal, from the project folder:
#   source eks/env.sh
export AWS_REGION=us-west-2 AWS_PAGER=""           # no pager: every answer is printed at once
export KUBECONFIG="$PWD/eks-kubeconfig.yaml"      # its own file, so no command can reach another cluster by mistake
export DOMAIN=$(sed -n 's/^ *DomainName: "\*\.\([^"]*\)".*/\1/p' eks/certificate.yaml | head -1)

# random passwords, made once and kept in *.key files (git ignores them)
[ -s platform.key ] || (umask 077; openssl rand -hex 12 > platform.key)
[ -s master.key ]   || (umask 077; echo "sk-$(openssl rand -hex 16)" > master.key)
export PLATFORM_PASSWORD=$(cat platform.key) LITELLM_MASTER_KEY=$(cat master.key)

echo "region: $AWS_REGION   domain: $DOMAIN   kubeconfig: $KUBECONFIG"
```

</details>

```bash
source eks/env.sh
```

**Check:** the line shows your region, your domain and a kubeconfig file inside this folder.

> Run `source eks/env.sh` again in **every new terminal**. It keeps kubectl on this cluster only.

### Step 3: Create the cluster

**The cost starts here.** It takes about 20 minutes. `eks/cluster.yaml` asks for Kubernetes 1.36, two `m6i.xlarge` nodes, and a GPU node group with 0 nodes.

```bash
eksctl create cluster -f eks/cluster.yaml --install-nvidia-plugin=false
kubectl get nodes
```

**Check:** two nodes are `Ready`.

### Step 4: Disks and network rules

EKS has no default disk type, and its network rules do nothing until something enforces them. **Calico** does that. Without it, Tenant A could reach Tenant B.

```bash
kubectl apply -f eks/storageclass.yaml
kubectl create -f https://raw.githubusercontent.com/projectcalico/calico/v3.33.1/manifests/v3_projectcalico_org.yaml
kubectl create -f https://raw.githubusercontent.com/projectcalico/calico/v3.33.1/manifests/tigera-operator.yaml
kubectl wait --for=condition=Established crd/installations.operator.tigera.io --timeout=2m
kubectl apply -f eks/calico.yaml
kubectl get tigerastatus
```

**Check:** after a few minutes, `calico` shows `True` under `AVAILABLE`. Repeat the last command until it does.

### Step 5: The load balancer controller

It creates the AWS load balancer for us in Step 7:

```bash
VPC=$(aws eks describe-cluster --name tenant-lab-eks --query cluster.resourcesVpcConfig.vpcId --output text)
helm upgrade -i aws-load-balancer-controller aws-load-balancer-controller --repo https://aws.github.io/eks-charts --version 3.8.0 -n kube-system --set clusterName=tenant-lab-eks --set region=$AWS_REGION --set vpcId=$VPC --set serviceAccount.create=false --set serviceAccount.name=aws-load-balancer-controller
kubectl rollout status deployment/aws-load-balancer-controller -n kube-system
```

**Check:** the last line says `successfully rolled out`.

### Step 6: The HTTPS certificate

One free certificate covers every address. CloudFormation adds the proof record to Route 53 and waits:

```bash
ZONE=$(aws route53 list-hosted-zones-by-name --dns-name $DOMAIN --query "HostedZones[?Name=='$DOMAIN.']|[0].Id" --output text | cut -d/ -f3)
echo $ZONE
```

**Check:** you see an ID that starts with `Z`. If you see **None**, this account does not have the domain. Stop here.

```bash
aws cloudformation deploy --stack-name tenant-lab-cert --template-file eks/certificate.yaml --parameter-overrides HostedZoneId=$ZONE
CERT=$(aws cloudformation describe-stacks --stack-name tenant-lab-cert --query 'Stacks[0].Outputs[0].OutputValue' --output text)
echo $CERT
```

**Check:** you see an address that starts with `arn:aws:acm`.

### Step 7: Simulated GPUs and the host gateway

One node will pretend to have 4 GPUs:

```bash
kubectl label node $(kubectl get nodes -o jsonpath='{.items[0].metadata.name}') run.ai/simulated-gpu-node-pool=t4
helm upgrade -i gpu-operator oci://ghcr.io/run-ai/fake-gpu-operator/fake-gpu-operator --version 0.2.1 -n gpu-operator --create-namespace -f host-cluster/1-gpu/fake-gpu-values.yaml
kubectl get nodes -o custom-columns='NODE:.metadata.name,GPUS:.status.allocatable.nvidia\.com/gpu'
```

**Check:** after about a minute, one node shows `4`.

Now the **host gateway**, the front door of the platform. Only your own IP address can open it:

```bash
kubectl apply --server-side -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.0/standard-install.yaml
MY_IP=$(curl -s https://checkip.amazonaws.com)
sed "s|CERT_ARN|$CERT|; s|MY_IP|$MY_IP|" eks/gateway-values.yaml | helm upgrade -i traefik traefik --repo https://traefik.github.io/charts --version 43.4.0 -n traefik --create-namespace -f host-cluster/2-gateway/values.yaml -f -
kubectl get svc traefik -n traefik
```

**Check:** `EXTERNAL-IP` shows a name that ends with `amazonaws.com`.

### Step 8: The web addresses

Six names in Route 53, all for the same load balancer:

```bash
aws elbv2 wait load-balancer-available --names tenant-lab-eks
LB_DNS=$(aws elbv2 describe-load-balancers --names tenant-lab-eks --query 'LoadBalancers[0].DNSName' --output text)
LB_ZONE=$(aws elbv2 describe-load-balancers --names tenant-lab-eks --query 'LoadBalancers[0].CanonicalHostedZoneId' --output text)
aws cloudformation deploy --stack-name tenant-lab-dns --template-file eks/dns.yaml --parameter-overrides HostedZoneId=$ZONE LoadBalancerDns=$LB_DNS LoadBalancerZone=$LB_ZONE
curl -s -o /dev/null -w '%{http_code}\n' https://tenant-a.$DOMAIN
```

**Check:** the last command shows **404**. That is correct: the door is open, but there is no tenant yet. If it shows `000`, wait a few minutes.

### Step 9: The model and the AI gateway

The laptop lab has a fixed admin key. Here we replace it with the random one from Step 2:

```bash
kubectl create namespace ai-platform
sed "s|sk-platform-1234|$LITELLM_MASTER_KEY|" host-cluster/3-ai-service/litellm.yaml | kubectl apply -f -
kubectl apply -f host-cluster/3-ai-service/vllm.yaml -f host-cluster/3-ai-service/network.yaml
kubectl rollout status deployment/litellm -n ai-platform --timeout=10m
kubectl get pods -n ai-platform
```

**Check:** four pods are `Running`: two vLLM, one LiteLLM and one Postgres.

### Step 10: Monitoring and tracing

```bash
kubectl create namespace monitoring
kubectl create secret generic grafana-login -n monitoring --from-literal=admin-user=admin --from-literal=admin-password=$PLATFORM_PASSWORD
helm upgrade -i monitoring kube-prometheus-stack --repo https://prometheus-community.github.io/helm-charts --version 94.6.0 -n monitoring -f host-cluster/4-monitoring/values.yaml
kubectl apply -f host-cluster/4-monitoring/monitors.yaml
kubectl apply -n monitoring -f host-cluster/4-monitoring/dashboard.yaml -f host-cluster/4-monitoring/dashboard-gpu.yaml
helm upgrade -i tempo tempo --repo https://grafana-community.github.io/helm-charts --version 3.2.2 -n monitoring -f host-cluster/4-monitoring/tempo-values.yaml
helm upgrade -i otel-collector opentelemetry-collector --repo https://open-telemetry.github.io/opentelemetry-helm-charts --version 0.185.0 -n monitoring -f host-cluster/4-monitoring/otel-collector-values.yaml
kubectl get pods -n monitoring
```

**Check:** all pods are `Running`.

### Step 11: The vCluster Platform UI

```bash
kubectl create namespace vcluster-platform
kubectl create secret generic platform-admin -n vcluster-platform --from-literal=password=$PLATFORM_PASSWORD
helm upgrade -i vcluster-platform vcluster-platform --repo https://charts.loft.sh --version 5.0.1 -n vcluster-platform -f host-cluster/5-vcluster-platform/values.yaml -f eks/platform-values.yaml
kubectl rollout status deployment/loft -n vcluster-platform --timeout=10m
kubectl apply -f host-cluster/2-gateway/routes.yaml
```

- Open `https://platform.example.com`. The user is `admin`, and the password is in the file `platform.key`.
- The first time, activate it with your **email address**. The Free plan needs an account but no card.

> The platform contacts the vendor's licence server and sends usage data.

### Step 12: Open the tunnel

The admin key page and the tenants' Kubernetes APIs are not on the internet. This script brings them to your laptop. Open a **second terminal** in the same folder and leave it running:

```bash
source eks/env.sh
./eks/port-forward.sh
```

> It shows nothing, and the tenant ports work only after Step 13 creates the tenants. Go back to the **first terminal** for the next steps.

### Step 13: Deploy the tenants

Run **A to E** for Tenant A. Then set `T=tenant-b` and run A to E again.

```bash
T=tenant-a
```

**A. The virtual cluster**

```bash
helm upgrade -i $T vcluster --repo https://charts.loft.sh --version 0.38.1 -n $T --create-namespace -f tenants/$T/vcluster.yaml
kubectl rollout status statefulset/$T -n $T --timeout=10m
kubectl get secret vc-$T -n $T -o jsonpath='{.data.config}' | base64 -d > $T-kubeconfig.yaml
kubectl --kubeconfig $T-kubeconfig.yaml get namespaces
```

**Check:** you see only a few namespaces, and not `ai-platform`. You are now inside the tenant's own cluster.

**B. The tenant's own gateway**

```bash
kubectl --kubeconfig $T-kubeconfig.yaml apply --server-side -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.0/standard-install.yaml
helm --kubeconfig $T-kubeconfig.yaml upgrade -i gateway traefik --repo https://traefik.github.io/charts --version 43.4.0 -n gateway --create-namespace -f tenants/$T/gateway-values.yaml
```

**C. The tenant's own Prometheus and Grafana**, with its own random password:

```bash
openssl rand -hex 12 > $T-grafana.key
kubectl --kubeconfig $T-kubeconfig.yaml create namespace monitoring
kubectl --kubeconfig $T-kubeconfig.yaml create secret generic grafana-login -n monitoring --from-literal=admin-user=admin --from-literal=admin-password=$(cat $T-grafana.key)
helm --kubeconfig $T-kubeconfig.yaml upgrade -i monitoring kube-prometheus-stack --repo https://prometheus-community.github.io/helm-charts --version 94.6.0 -n monitoring -f tenants/$T/monitoring-values.yaml
```

**D. The tenant's key and app.** The key has no limits yet:

```bash
python3 host-cluster/3-ai-service/tenant_key.py create $T
kubectl --kubeconfig $T-kubeconfig.yaml create secret generic ai-key --from-literal=TENANT=$T --from-literal=API_KEY=$(cat $T.key)
kubectl --kubeconfig $T-kubeconfig.yaml create configmap app-code --from-file=tenants/$T/app.py --from-file=tenants/$T/load_client.py
kubectl --kubeconfig $T-kubeconfig.yaml apply -f tenants/$T/app.yaml -f tenants/$T/monitor.yaml
kubectl --kubeconfig $T-kubeconfig.yaml apply -n monitoring -f tenants/$T/dashboard.yaml
```

**E. The web addresses**

```bash
kubectl apply -f tenants/$T/host-route.yaml
kubectl --kubeconfig $T-kubeconfig.yaml apply -f tenants/$T/routes.yaml
kubectl --kubeconfig $T-kubeconfig.yaml rollout status deployment/chat-app
curl "https://$T.$DOMAIN/ask?q=Hello"
```

**Check:** the answer has the tenant's name in it. The text itself is only sample text, because the model is simulated.

### Step 14: Register both in vCluster Platform

```bash
kubectl apply -f host-cluster/5-vcluster-platform/tenants.yaml
python3 host-cluster/5-vcluster-platform/connect_tenant.py tenant-a
python3 host-cluster/5-vcluster-platform/connect_tenant.py tenant-b
```

**Check:** in the UI, under **Clusters**, both tenants are Running.

## 4. Test it

### Step 15: Addresses, isolation and limits

| Address | What opens | Password file |
|---|---|---|
| `https://grafana-tenant-a.example.com` | Tenant A's Grafana | `tenant-a-grafana.key` |
| `https://grafana-tenant-b.example.com` | Tenant B's Grafana | `tenant-b-grafana.key` |
| `https://grafana-platform.example.com` | The platform team's Grafana | `platform.key` |

The user is always `admin`.

**Test 1: can Tenant A go around the AI gateway and call vLLM directly?**

```bash
VLLM=$(kubectl get svc vllm -n ai-platform -o jsonpath='{.spec.clusterIP}')
kubectl --kubeconfig tenant-a-kubeconfig.yaml exec deploy/chat-app -- python -c "import urllib.request as u; u.urlopen('http://$VLLM:8000/health', timeout=4)"
```

**Check:** it fails with `timed out`. If it works, Calico is not enforcing the rules: go back to Step 4.

**Test 2: can a noisy Tenant A slow down Tenant B?** First Tenant B alone:

```bash
kubectl --kubeconfig tenant-b-kubeconfig.yaml exec deploy/chat-app -- python /app/load_client.py 2 12
```

Start Tenant A in a **third terminal**, in the same folder, and Tenant B again in the first one:

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml exec deploy/chat-app -- python /app/load_client.py 40 32
kubectl --kubeconfig tenant-b-kubeconfig.yaml exec deploy/chat-app -- python /app/load_client.py 2 25
```

Set the limits, and repeat the last two commands:

```bash
python3 host-cluster/3-ai-service/tenant_key.py limit tenant-a
python3 host-cluster/3-ai-service/tenant_key.py limit tenant-b
```

For comparison, this is the **laptop** result. Your numbers on EKS will be different:

|  | Tenant B alone | Noisy Tenant A, no limits | Noisy Tenant A, with limits |
|---|---|---|---|
| **Tenant B: typical wait** | 0.40 s | **7.59 s** | **0.38 s** |

## 5. Part 2: a real GPU

Skip this part if you do not need a real GPU. It adds about 0.54 USD per hour.

### Step 16: Replace the simulated GPUs

```bash
kubectl delete deployment vllm -n ai-platform
helm uninstall gpu-operator -n gpu-operator
kubectl delete crd clusterpolicies.nvidia.com computedomains.resource.nvidia.com --ignore-not-found
kubectl label node --all run.ai/simulated-gpu-node-pool-
eksctl scale nodegroup --cluster tenant-lab-eks --name gpu --nodes 1
helm upgrade -i gpu-operator gpu-operator --repo https://helm.ngc.nvidia.com/nvidia --version v26.7.3 -n gpu-operator -f eks/gpu-operator-values.yaml
kubectl get nodes -o custom-columns='NODE:.metadata.name,GPUS:.status.allocatable.nvidia\.com/gpu'
```

**Check:** there are three nodes, and after a few minutes the new one shows `1`.

### Step 17: Start the real vLLM

The first start downloads a large image and the model (about 3 GB):

```bash
kubectl apply -f eks/vllm-gpu.yaml
kubectl rollout status deployment/vllm -n ai-platform --timeout=20m
curl "https://tenant-a.$DOMAIN/ask?q=What+is+Kubernetes"
```

**Check:** now you get a **real answer**, from Qwen 2.5 on the T4. Repeat Test 2 to get real numbers.

- There is one GPU, and vLLM uses all of it.
- A T4 has **no MIG**. To split a GPU between tenants you need an A100 or H100, which costs much more.

## 6. Delete everything

### Step 18: Delete the lab and check

**Do not skip this step.** The order is important: the load balancer and the disks must go **before** the cluster, or you keep paying for them. Stop the tunnel in the second terminal with Ctrl+C. Then check where you are:

```bash
source eks/env.sh
kubectl config current-context
```

**Check:** the name contains `tenant-lab-eks`. If not, **stop**. One command below deletes every disk claim in the cluster.

```bash
aws cloudformation delete-stack --stack-name tenant-lab-dns
kubectl delete -f host-cluster/5-vcluster-platform/tenants.yaml
helm uninstall traefik -n traefik
aws elbv2 wait load-balancers-deleted --names tenant-lab-eks
kubectl delete namespace tenant-a tenant-b ai-platform monitoring
kubectl delete pvc --all -A
kubectl get pv
```

**Check:** the last command says `No resources found`. Repeat it until it does.

```bash
eksctl delete cluster --name tenant-lab-eks --region us-west-2 --disable-nodegroup-eviction --wait
aws cloudformation delete-stack --stack-name tenant-lab-cert
```

Look for anything that is left:

```bash
aws eks list-clusters
aws elbv2 describe-load-balancers --query 'LoadBalancers[].LoadBalancerName'
aws ec2 describe-instances --filters Name=instance-state-name,Values=running --query 'Reservations[].Instances[].InstanceType'
aws ec2 describe-volumes --filters Name=status,Values=available --query 'Volumes[].VolumeId'
```

**Check:** nothing from this lab is in the lists. Look at **Billing** in the AWS console the next day too.

A record that starts with `_` may stay in Route 53. It is the certificate's proof record, it is free, and you can delete it.

## 7. Common errors

| Problem | What to do |
|---|---|
| `eksctl` says a quota or limit is exceeded | Check the two quotas in section 2 |
| `EXTERNAL-IP` stays `<pending>` | Run `kubectl logs -n kube-system deploy/aws-load-balancer-controller`. The reason is in the last lines |
| The certificate step does not finish | The domain must use the name servers of this Route 53 zone. Compare them with `dig NS $DOMAIN` |
| Pods stay Pending with `unbound PersistentVolumeClaims` | Apply `eks/storageclass.yaml` from Step 4 |
| The browser cannot open any address | Your IP address changed. Run `source eks/env.sh`, set `CERT` again with the command in Step 6, and repeat the gateway commands in Step 7 |
| `404` from a tenant's address | Check both routes: `kubectl get httproute -A`, on the host and in the tenant |
| `connection refused` on 8443, 8444 or 4000 | The tunnel from Step 12 is not running |
| `401` from `tenant_key.py` | Run `source eks/env.sh` first. It loads the admin key |
| A variable is empty in a new terminal | `ZONE`, `CERT`, `T` and the others live in one terminal only. Run the command that sets it again |
| The GPU node does not start | AWS may have no free T4 at the moment. Wait and try again, and check the G and VT quota |
