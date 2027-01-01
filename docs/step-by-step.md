# Multi-tenant AI inference platform: step by step

From an empty cluster to the clean-up, on a laptop or on AWS EKS. The idea and the architecture are in the [README](../README.md).

> The sample outputs come from the laptop lab, which used other tenant names. The names are changed here to match this repo.

## 1. Choose where to run it

There is **one set of steps** for both places. Where a command is different, you see two headings: **On the laptop** and **On AWS EKS**. Use only yours. All other commands are the same.

| Part | Laptop | AWS EKS |
|---|---|---|
| **Cost** | Free | **Paid every hour** |
| **Cluster** | kind | EKS with 2 nodes, made with **eksctl** |
| **Network rules** | Work in kind | **Calico** |
| **Disks** | Laptop disk | EBS gp3 |
| **Front door** | Port 8080, HTTP | **Network Load Balancer**, HTTPS with an ACM certificate |
| **Names** | `tenant-a.localhost` | `tenant-a.example.com` in **Route 53** |
| **GPU** | Simulated | Simulated first, then a real **T4** in Step 23 |
| **Status** | Tested | Files and charts checked, **not run on AWS yet** |

![Users connect over HTTPS to a load balancer with an ACM certificate. Route 53 points the names to the load balancer. It sends the traffic to the EKS cluster: host gateway, two tenant vClusters and LiteLLM on two normal nodes, and vLLM on a GPU node in Part 2](eks.png)

*The platform on AWS. Part 2 is Step 23*

### What does EKS cost?

Prices for Oregon (us-west-2), December 2026, without tax and data transfer:

|  | Per hour | For 3 hours (rounded) |
|---|---|---|
| EKS control plane | 0.100 USD | 0.30 USD |
| 2 nodes, m6i.xlarge | 0.384 USD | 1.15 USD |
| Load balancer, IP addresses, disks | 0.061 USD | 0.18 USD |
| **Total with simulated GPUs** | **0.545 USD** | **1.64 USD** |
| GPU node, g4dn.xlarge, with its disk and IP address | 0.542 USD | 1.63 USD |
| **Total with the real GPU** | **1.087 USD** | **3.26 USD** |

**The cost starts in Step 2 and stops only when you finish Step 24.** If you forget it for one day, it costs about 13 USD, or 26 USD with the GPU node.

### What you need

- **kubectl**, **Helm**, **Python 3** and **OpenSSL**. On Windows, use **Git Bash**.
- This repo. Run every command from its root folder:

  ```bash
  git clone https://github.com/satyam88/multi-tenant-ai-inference-platform.git
  cd multi-tenant-ai-inference-platform
  ```

- Free ports on your computer: **4000, 8443 and 8444**, and **8080** for the laptop lab.

| Only for the laptop | Only for AWS EKS |
|---|---|
| **Docker** with at least **10 GB** of memory. The lab used about 8 GB in our test | **AWS CLI** and **eksctl**, and a user that may create EKS, EC2, IAM, CloudFormation, ACM and Route 53 resources |
| **kind** | A **domain in Route 53**. The files use `example.com`, and you change it in Step 1 |
| Stop your other kind clusters first, for example with `docker stop <name>-control-plane` | Quota: 8 vCPUs of **Running On-Demand Standard instances**. For Step 23 also 4 vCPUs of **Running On-Demand G and VT instances**. New accounts have 0, so ask some days before |

For EKS, check the account and the two quotas:

```bash
aws sts get-caller-identity
aws service-quotas get-service-quota --region us-west-2 --service-code ec2 --quota-code L-1216C47A --query Quota.Value
aws service-quotas get-service-quota --region us-west-2 --service-code ec2 --quota-code L-DB2E81BA --query Quota.Value
```

**Check:** the first command shows the account you want to use. The others show at least 8, and at least 4 for Step 23.

## 2. Deploy the host cluster

### Step 1: Load the settings

The later commands read the passwords from here. Do this again in **every new terminal**.

**On the laptop**

```bash
export PLATFORM_PASSWORD=platform-1234 LITELLM_MASTER_KEY=sk-platform-1234
```

**On AWS EKS**

Use a **second clone**, so the keys of your laptop lab are not overwritten. Put your own domain in the files:

```bash
git clone https://github.com/satyam88/multi-tenant-ai-inference-platform.git eks-lab
cd eks-lab
MY_DOMAIN=your-domain.com
grep -rl 'example\.com' eks host-cluster tenants --include='*.yaml' | xargs perl -pi -e "s/example\.com/$MY_DOMAIN/g"
```

EKS is on the internet, so this file makes **random passwords**. It also keeps kubectl on this cluster only:

<details><summary><code>eks/env.sh</code></summary>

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

If the laptop lab is running, stop it. It uses the same ports:

```bash
docker stop tenant-lab-worker tenant-lab-control-plane
```

### Step 2: Create the cluster

**On the laptop**

<details><summary><code>host-cluster/kind.yaml</code></summary>

```yaml
# kind.yaml - the host cluster: 1 control plane + 1 worker that will pretend to have 4 GPUs
kind: Cluster
apiVersion: kind.x-k8s.io/v1alpha4
name: tenant-lab
nodes:
  - role: control-plane
    extraPortMappings:                       # laptop port -> cluster port
      - { hostPort: 8080, containerPort: 30080 }     # host gateway: every web address
      - { hostPort: 4000, containerPort: 30400 }     # LiteLLM, for the platform admin
      - { hostPort: 8443, containerPort: 30443 }     # tenant-a's Kubernetes API
      - { hostPort: 8444, containerPort: 30444 }     # tenant-b's Kubernetes API
  - role: worker
```

</details>

```bash
kind create cluster --config host-cluster/kind.yaml
kubectl label node tenant-lab-worker run.ai/simulated-gpu-node-pool=t4
kubectl get nodes
```

**On AWS EKS**

**The cost starts here.** It takes about 20 minutes. `eks/cluster.yaml` asks for Kubernetes 1.36, two `m6i.xlarge` nodes, and a GPU node group with 0 nodes.

```bash
eksctl create cluster -f eks/cluster.yaml --install-nvidia-plugin=false
kubectl label node $(kubectl get nodes -o jsonpath='{.items[0].metadata.name}') run.ai/simulated-gpu-node-pool=t4
kubectl get nodes
```

**Check:** in both places, two nodes are `Ready`. The label tells one of them to pretend that it has 4 GPUs.

### Step 3: Prepare AWS (only EKS)

On the laptop, go to Step 4.

**A. Disks and network rules**

EKS has no default disk type, and a NetworkPolicy does **nothing** until something enforces it. **Calico** does that. Without it, Tenant A could reach Tenant B.

```bash
kubectl apply -f eks/storageclass.yaml
kubectl create -f https://raw.githubusercontent.com/projectcalico/calico/v3.33.1/manifests/v3_projectcalico_org.yaml
kubectl create -f https://raw.githubusercontent.com/projectcalico/calico/v3.33.1/manifests/tigera-operator.yaml
kubectl wait --for=condition=Established crd/installations.operator.tigera.io --timeout=2m
kubectl apply -f eks/calico.yaml
kubectl get tigerastatus
```

**Check:** after a few minutes, `calico` shows `True` under `AVAILABLE`. Repeat the last command until it does.

**Why Calico?** The AWS network plugin can also enforce rules, but it needs the same port on the Service and the container. vCluster uses 443 and 8443.

**B. The load balancer controller**

It creates the AWS load balancer when we install the host gateway in Step 5:

```bash
VPC=$(aws eks describe-cluster --name tenant-lab-eks --query cluster.resourcesVpcConfig.vpcId --output text)
helm upgrade -i aws-load-balancer-controller aws-load-balancer-controller --repo https://aws.github.io/eks-charts --version 3.8.0 -n kube-system --set clusterName=tenant-lab-eks --set region=$AWS_REGION --set vpcId=$VPC --set serviceAccount.create=false --set serviceAccount.name=aws-load-balancer-controller
kubectl rollout status deployment/aws-load-balancer-controller -n kube-system
```

**Check:** the last line says `successfully rolled out`.

**C. The HTTPS certificate**

One free certificate covers `*.example.com`. CloudFormation also adds the proof record to Route 53:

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

### Step 4: GPU Operator and DCGM (simulated)

```bash
helm upgrade -i gpu-operator oci://ghcr.io/run-ai/fake-gpu-operator/fake-gpu-operator --version 0.2.1 -n gpu-operator --create-namespace -f host-cluster/1-gpu/fake-gpu-values.yaml
kubectl get nodes -o custom-columns='NODE:.metadata.name,GPUS:.status.allocatable.nvidia\.com/gpu'
```

**Check:** after about a minute, one node shows `4`.

### Step 5: Gateway API and the host gateway

**Gateway API** is the newer replacement for Ingress. The platform team owns the **Gateway** (the door), and each app has an **HTTPRoute** (the sign on the door). **Traefik** does the work.

```bash
kubectl apply --server-side -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.0/standard-install.yaml
```

**On the laptop**

```bash
helm upgrade -i traefik traefik --repo https://traefik.github.io/charts --version 43.4.0 -n traefik --create-namespace -f host-cluster/2-gateway/values.yaml
```

**On AWS EKS**

The file `eks/gateway-values.yaml` adds the load balancer and HTTPS. Only **your own IP address** can open it:

```bash
MY_IP=$(curl -s https://checkip.amazonaws.com)
sed "s|CERT_ARN|$CERT|; s|MY_IP|$MY_IP|" eks/gateway-values.yaml | helm upgrade -i traefik traefik --repo https://traefik.github.io/charts --version 43.4.0 -n traefik --create-namespace -f host-cluster/2-gateway/values.yaml -f -
kubectl get svc traefik -n traefik
```

**Check:** on EKS, `EXTERNAL-IP` shows a name that ends with `amazonaws.com`.

### Step 6: The names in Route 53 (only EKS)

On the laptop, go to Step 7. The names `*.localhost` work without any setup.

```bash
aws elbv2 wait load-balancer-available --names tenant-lab-eks
LB_DNS=$(aws elbv2 describe-load-balancers --names tenant-lab-eks --query 'LoadBalancers[0].DNSName' --output text)
LB_ZONE=$(aws elbv2 describe-load-balancers --names tenant-lab-eks --query 'LoadBalancers[0].CanonicalHostedZoneId' --output text)
aws cloudformation deploy --stack-name tenant-lab-dns --template-file eks/dns.yaml --parameter-overrides HostedZoneId=$ZONE LoadBalancerDns=$LB_DNS LoadBalancerZone=$LB_ZONE
curl -s -o /dev/null -w '%{http_code}\n' https://tenant-a.$DOMAIN
```

**Check:** the last command shows **404**. That is correct: the door is open, but there is no tenant yet. If it shows `000`, wait a few minutes.

- All six names point to **one** load balancer. The host gateway reads the name and picks the tenant, so you pay for one only.
- We write `grafana-tenant-a`, not `grafana.tenant-a`, because a wildcard certificate covers only **one** level.

### Step 7: The model and the AI gateway

`sed` puts the admin key from Step 1 into the file:

```bash
kubectl create namespace ai-platform
sed "s|sk-platform-1234|$LITELLM_MASTER_KEY|" host-cluster/3-ai-service/litellm.yaml | kubectl apply -f -
kubectl apply -f host-cluster/3-ai-service/vllm.yaml -f host-cluster/3-ai-service/network.yaml
kubectl get pods -n ai-platform
```

**Check:** all four pods are `Running`. On the laptop it took about 4 minutes, mostly for the images.

| File | What it creates |
|---|---|
| `vllm.yaml` | 2 vLLM pods (simulated), 1 GPU and 4 batch slots each: **8 requests at a time** |
| `litellm.yaml` | LiteLLM with the limits every tenant gets, and Postgres with a small disk for the tenant keys and spend |
| `network.yaml` | Only LiteLLM and the platform's Prometheus can reach vLLM |

### Step 8: Monitoring and tracing for the platform team

```bash
kubectl create namespace monitoring
kubectl create secret generic grafana-login -n monitoring --from-literal=admin-user=admin --from-literal=admin-password=$PLATFORM_PASSWORD
helm upgrade -i monitoring kube-prometheus-stack --repo https://prometheus-community.github.io/helm-charts --version 94.6.0 -n monitoring -f host-cluster/4-monitoring/values.yaml
kubectl apply -f host-cluster/4-monitoring/monitors.yaml
kubectl apply -n monitoring -f host-cluster/4-monitoring/dashboard.yaml -f host-cluster/4-monitoring/dashboard-gpu.yaml
```

**OpenTelemetry** is the open standard for traces. A **trace** follows one request through every part of the platform. The **Collector** receives the traces, and **Tempo** stores them:

```bash
helm upgrade -i tempo tempo --repo https://grafana-community.github.io/helm-charts --version 3.2.2 -n monitoring -f host-cluster/4-monitoring/tempo-values.yaml
helm upgrade -i otel-collector opentelemetry-collector --repo https://open-telemetry.github.io/opentelemetry-helm-charts --version 0.185.0 -n monitoring -f host-cluster/4-monitoring/otel-collector-values.yaml
kubectl get pods -n monitoring
```

**Check:** all pods are `Running`.

### Step 9: The vCluster Platform UI

```bash
kubectl create namespace vcluster-platform
kubectl create secret generic platform-admin -n vcluster-platform --from-literal=password=$PLATFORM_PASSWORD
```

**On the laptop**

<details><summary><code>host-cluster/5-vcluster-platform/values.yaml</code></summary>

```yaml
# values.yaml - vCluster Platform: one web UI for all the tenant clusters
admin:
  username: admin
  passwordSecretRef: { name: platform-admin, key: password }
env:
  DISABLE_LOFT_ROUTER: "true"                # do not publish this UI on the internet through the vendor's domain
config:
  loftHost: platform.localhost:8080          # the address of the UI; on AWS: platform.example.com
resources:                                   # smaller than the default, for a laptop
  requests: { cpu: 100m, memory: 512Mi }
  limits: { cpu: "2", memory: 2Gi }
```

</details>

```bash
helm upgrade -i vcluster-platform vcluster-platform --repo https://charts.loft.sh --version 5.0.1 -n vcluster-platform -f host-cluster/5-vcluster-platform/values.yaml
```

**On AWS EKS**

One more file sets the address to `platform.example.com`:

```bash
helm upgrade -i vcluster-platform vcluster-platform --repo https://charts.loft.sh --version 5.0.1 -n vcluster-platform -f host-cluster/5-vcluster-platform/values.yaml -f eks/platform-values.yaml
```

**In both places**

```bash
kubectl rollout status deployment/loft -n vcluster-platform --timeout=10m
kubectl apply -f host-cluster/2-gateway/routes.yaml
```

- Open `http://platform.localhost:8080`, or on EKS `https://platform.example.com`.
- The user is `admin`. The password is `platform-1234`, or on EKS the text in the file `platform.key`.
- The first time, activate it with your **email address**. The Free plan needs an account but no card.

> The platform contacts the vendor's licence server and sends usage data. A new install must be activated again.

### Step 10: Open the tunnel (only EKS)

On the laptop, go to Step 11. On EKS, the admin page of LiteLLM and the tenants' Kubernetes APIs are not on the internet. This script brings them to your laptop. Open a **second terminal** in the same folder and leave it running:

```bash
source eks/env.sh
./eks/port-forward.sh
```

> It shows nothing, and the tenant ports work only after Step 11 creates the tenants. Go back to the **first terminal** for the next steps.

## 3. Deploy the tenants

Do Steps 11 to 15 for **Tenant A**. Then set `T=tenant-b` and do them again for **Tenant B**.

```bash
T=tenant-a
```

### Step 11: Create the virtual cluster

<details><summary><code>tenants/tenant-a/vcluster.yaml</code></summary>

```yaml
# vcluster.yaml - Tenant A's virtual cluster (installed by the platform team on the HOST cluster)
controlPlane:
  service:
    spec:
      type: NodePort                         # lab only: the tenant reaches its API from the laptop
    httpsNodePort: 30443
  statefulSet:
    persistence:
      volumeClaim:
        size: 1Gi

exportKubeConfig:
  context: tenant-a
  server: https://localhost:8443

networking:
  replicateServices:
    fromHost:                                # the AI gateway appears inside the virtual cluster
      - from: ai-platform/litellm
        to: default/ai-gateway
      - from: monitoring/otel-collector      # and the place to send traces
        to: default/otel-collector

policies:
  resourceQuota:                             # the most this tenant can take from the host cluster
    enabled: true
    quota:
      requests.nvidia.com/gpu: 1
      requests.cpu: 4
      requests.memory: 8Gi
      count/pods: 20
      services.nodeports: 2                  # the virtual cluster's own Service uses both
  networkPolicy:                             # the tenant's own pods can always talk to each other
    enabled: true
    controlPlane:
      egress:                                # the virtual cluster reports to vCluster Platform
        - to:
            - namespaceSelector:
                matchLabels: { kubernetes.io/metadata.name: vcluster-platform }
    workload:
      publicEgress:
        enabled: false
      ingress:                               # in: only from the host gateway
        - from:
            - namespaceSelector:
                matchLabels: { kubernetes.io/metadata.name: traefik }
      egress:                                # out: only to the AI gateway and the trace collector
        - to:
            - namespaceSelector:
                matchLabels: { kubernetes.io/metadata.name: ai-platform }
              podSelector:
                matchLabels: { app: litellm }
          ports:
            - { port: 4000, protocol: TCP }
        - to:
            - namespaceSelector:
                matchLabels: { kubernetes.io/metadata.name: monitoring }
              podSelector:
                matchLabels: { app.kubernetes.io/name: opentelemetry-collector }
          ports:
            - { port: 4318, protocol: TCP }
```

</details>

- `replicateServices`: puts the AI gateway and the trace collector inside the virtual cluster, as ai-gateway and otel-collector
- `resourceQuota`: the most a tenant can take: 1 GPU, 4 CPUs and 8 GB of memory
- `networkPolicy`: closes the network, except the host gateway (in), and the AI gateway and trace collector (out)

```bash
helm upgrade -i $T vcluster --repo https://charts.loft.sh --version 0.38.1 -n $T --create-namespace -f tenants/$T/vcluster.yaml
kubectl rollout status statefulset/$T -n $T --timeout=10m
```

vCluster saves a kubeconfig in a Secret. Save it to a file, as you would before giving it to the tenant:

```bash
kubectl get secret vc-$T -n $T -o jsonpath='{.data.config}' | base64 -d > $T-kubeconfig.yaml
kubectl --kubeconfig $T-kubeconfig.yaml get namespaces
```

**Check:** you see only a few namespaces, and not `ai-platform`. You are now inside the tenant's own cluster.

CoreDNS is already inside. From here on, `--kubeconfig $T-kubeconfig.yaml` means **we work as the tenant**.

### Step 12: The tenant's own gateway

```bash
kubectl --kubeconfig $T-kubeconfig.yaml apply --server-side -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.0/standard-install.yaml
helm --kubeconfig $T-kubeconfig.yaml upgrade -i gateway traefik --repo https://traefik.github.io/charts --version 43.4.0 -n gateway --create-namespace -f tenants/$T/gateway-values.yaml
```

With plain namespaces, a tenant could not install these CRDs by itself. In its own cluster it can.

### Step 13: The tenant's own Prometheus and Grafana

Each tenant gets its own random password, saved in a file:

```bash
openssl rand -hex 12 > $T-grafana.key
kubectl --kubeconfig $T-kubeconfig.yaml create namespace monitoring
kubectl --kubeconfig $T-kubeconfig.yaml create secret generic grafana-login -n monitoring --from-literal=admin-user=admin --from-literal=admin-password=$(cat $T-grafana.key)
helm --kubeconfig $T-kubeconfig.yaml upgrade -i monitoring kube-prometheus-stack --repo https://prometheus-community.github.io/helm-charts --version 94.6.0 -n monitoring -f tenants/$T/monitoring-values.yaml
```

### Step 14: The tenant's key and app

The platform team creates the key in LiteLLM. For now it has **no limits**:

```bash
python3 host-cluster/3-ai-service/tenant_key.py create $T
```

The tenant deploys a small web app that sends questions to `http://ai-gateway:4000`:

```bash
kubectl --kubeconfig $T-kubeconfig.yaml create secret generic ai-key --from-literal=TENANT=$T --from-literal=API_KEY=$(cat $T.key)
kubectl --kubeconfig $T-kubeconfig.yaml create configmap app-code --from-file=tenants/$T/app.py --from-file=tenants/$T/load_client.py
kubectl --kubeconfig $T-kubeconfig.yaml apply -f tenants/$T/app.yaml -f tenants/$T/monitor.yaml
kubectl --kubeconfig $T-kubeconfig.yaml apply -n monitoring -f tenants/$T/dashboard.yaml
```

### Step 15: The web addresses

There are two doors. The **host gateway** sends all Tenant A addresses to Tenant A's own gateway:

<details><summary><code>tenants/tenant-a/host-route.yaml</code></summary>

```yaml
# host-route.yaml - Tenant A's addresses (applied by the platform team on the HOST cluster)
# host gateway -> Tenant A's own gateway
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: tenant-a
  namespace: tenant-a
spec:
  parentRefs:
    - { name: host-gateway, namespace: traefik }
  hostnames: ["tenant-a.example.com", "grafana-tenant-a.example.com", "tenant-a.localhost", "grafana-tenant-a.localhost"]
  rules:
    - backendRefs:
        - { name: gateway-x-gateway-x-tenant-a, port: 80 }
```

</details>

`gateway-x-gateway-x-tenant-a` is the name vCluster gives Tenant A's gateway Service on the host: **service-x-namespace-x-vcluster**. Here the Service and its namespace are both called `gateway`.

**Tenant A's gateway** decides what each address opens:

<details><summary><code>tenants/tenant-a/routes.yaml</code></summary>

```yaml
# routes.yaml - Tenant A decides what each of its addresses opens (inside the virtual cluster)
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: chat-app
  namespace: default
spec:
  parentRefs:
    - { name: tenant-gateway, namespace: gateway }
  hostnames: ["tenant-a.example.com", "tenant-a.localhost"]
  rules:
    - backendRefs:
        - { name: chat-app, port: 8000 }
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: grafana
  namespace: monitoring
spec:
  parentRefs:
    - { name: tenant-gateway, namespace: gateway }
  hostnames: ["grafana-tenant-a.example.com", "grafana-tenant-a.localhost"]
  rules:
    - backendRefs:
        - { name: monitoring-grafana, port: 80 }
```

</details>

```bash
kubectl apply -f tenants/$T/host-route.yaml
kubectl --kubeconfig $T-kubeconfig.yaml apply -f tenants/$T/routes.yaml
kubectl --kubeconfig $T-kubeconfig.yaml rollout status deployment/chat-app
```

Ask a question, **on the laptop**:

```bash
curl "http://$T.localhost:8080/ask?q=Hello"
```

or **on AWS EKS**:

```bash
curl "https://$T.$DOMAIN/ask?q=Hello"
```

**Check:** the answer has the tenant's name in it. The text itself is only sample text, because the model is simulated.

**Now set** `T=tenant-b` **and repeat Steps 11 to 15.**

### Step 16: Register both in vCluster Platform

<details><summary><code>host-cluster/5-vcluster-platform/tenants.yaml</code></summary>

```yaml
# tenants.yaml - registers the tenants' virtual clusters in vCluster Platform
# external: true = the platform shows and opens them; Helm still installs and upgrades them
apiVersion: management.loft.sh/v1
kind: VirtualClusterInstance
metadata:
  name: tenant-a
  namespace: p-default                       # the project "Default Project"
spec:
  displayName: Tenant A
  external: true
  template:
    helmRelease:
      chart: { version: 0.38.1 }
  owner: { user: admin }
  clusterRef: { cluster: loft-cluster, namespace: tenant-a, virtualCluster: tenant-a }
---
apiVersion: management.loft.sh/v1
kind: VirtualClusterInstance
metadata:
  name: tenant-b
  namespace: p-default
spec:
  displayName: Tenant B
  external: true
  template:
    helmRelease:
      chart: { version: 0.38.1 }
  owner: { user: admin }
  clusterRef: { cluster: loft-cluster, namespace: tenant-b, virtualCluster: tenant-b }
```

</details>

`connect_tenant.py` gives each virtual cluster its own connection key and restarts it:

```bash
kubectl apply -f host-cluster/5-vcluster-platform/tenants.yaml
python3 host-cluster/5-vcluster-platform/connect_tenant.py tenant-a
python3 host-cluster/5-vcluster-platform/connect_tenant.py tenant-b
```

Open **Clusters** in the UI. Both tenants are Running.

## 4. Look from both sides

### Step 17: See the platform and open it

**As Tenant A**, in its own cluster:

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml get pods -A
```

Output:

```text
NAMESPACE     NAME                                                   READY   STATUS
default       chat-app-8449c6b7f8-xncr4                              1/1     Running
gateway       gateway-7c77cb6cdd-vzbsq                               1/1     Running
kube-system   coredns-df8c87f55-dszp8                                1/1     Running
monitoring    monitoring-grafana-6ffc5ffb4d-fww9r                    3/3     Running
monitoring    monitoring-kube-prometheus-operator-86c6466949-snc2d   1/1     Running
monitoring    monitoring-kube-state-metrics-599b97c458-sxg92         1/1     Running
monitoring    prometheus-monitoring-kube-prometheus-prometheus-0     2/2     Running
```

Tenant A cannot see Tenant B, vLLM or any host namespace. **As the platform team**, on the host:

```bash
kubectl get pods -n tenant-a
```

Output:

```text
NAME                                                              READY   STATUS
tenant-a-0                                                             1/1     Running
chat-app-8449c6b7f8-xncr4-x-default-x-tenant-a                         1/1     Running
coredns-df8c87f55-dszp8-x-kube-system-x-tenant-a                       1/1     Running
gateway-7c77cb6cdd-vzbsq-x-gateway-x-tenant-a                          1/1     Running
monitoring-grafana-6ffc5ffb4d-fww9r-x-monitoring-x-tenant-a            3/3     Running
monitoring-kube-prometheus-operator-86c6466949-snc2d-5c6cca6a93   1/1     Running
monitoring-kube-state-metrics-599b97c458-sxg92-x-mon-ce5bbf9293   1/1     Running
prometheus-monitoring-kube-prometheus-prometheus-0-x-833d438382   2/2     Running
```

- `tenant-a-0` is the virtual control plane.
- vCluster copied the tenant's pods to the host and renamed them: **pod-x-namespace-x-cluster**. Long names are cut short.

**How does a request find its tenant?**

All users come in through the same door. The **hostname** in the web address decides which tenant gets the request.

| Step | What happens |
|---|---|
| **1. Entry point** | On the laptop, kind sends port 8080 to the host gateway. On EKS, Route 53 points every address to one load balancer, which sends the traffic to the host gateway. |
| **2. Host gateway** | It reads the hostname, for example `tenant-a.localhost`, and finds the matching route in `host-route.yaml`. |
| **3. Tenant's gateway** | It reads the hostname again. The tenant's `routes.yaml` sends `tenant-a.localhost` to the chat app and `grafana-tenant-a.localhost` to Grafana. |

> The hostname only chooses the route. It is **not a login**: anyone who can reach the host gateway can open Tenant B's address. On a real platform, every app also needs its own login.

**Open the addresses**

| What opens | On the laptop (http, port 8080) | On AWS EKS (https) |
|---|---|---|
| Tenant A's app | `tenant-a.localhost:8080/ask?q=Hello` | `tenant-a.example.com/ask?q=Hello` |
| Tenant B's app | `tenant-b.localhost:8080/ask?q=Hello` | `tenant-b.example.com/ask?q=Hello` |
| Tenant A's Grafana | `grafana-tenant-a.localhost:8080` | `grafana-tenant-a.example.com` |
| Tenant B's Grafana | `grafana-tenant-b.localhost:8080` | `grafana-tenant-b.example.com` |
| The platform team's Grafana | `grafana-platform.localhost:8080` | `grafana-platform.example.com` |
| vCluster Platform | `platform.localhost:8080` | `platform.example.com` |

The user is always `admin`. The passwords are in `tenant-a-grafana.key` and `tenant-b-grafana.key`. For the two platform pages use the password from Step 9.

> On the laptop: if `tenant-a.localhost` does not open (Safari and some older systems), add this line to `/etc/hosts`, or on Windows to `C:\Windows\System32\drivers\etc\hosts`:

```text
127.0.0.1 tenant-a.localhost tenant-b.localhost grafana-tenant-a.localhost grafana-tenant-b.localhost grafana-platform.localhost platform.localhost
```

On the laptop the `example.com` names work too. They do not point to the laptop, so we tell curl where to go:

```bash
curl --resolve tenant-a.example.com:8080:127.0.0.1 "http://tenant-a.example.com:8080/ask?q=What+is+Kubernetes"
curl --resolve tenant-c.example.com:8080:127.0.0.1 "http://tenant-c.example.com:8080/"
```

Output:

```text
{"tenant": "tenant-a", "answer": "The rest is silence. Today it is ...", "first_token_s": 0.56, "trace_id": "ea749d03cd6cc939941ba2dd686a0449"}
404 page not found
```

- There is no tenant called tenant-c, so it gets 404.
- The model is simulated, so the answers are sample text and not real answers.

## 5. Test the isolation

### Step 18: Can a tenant take more GPUs than its share?

Tenant A asks for 2 GPUs, but its quota is 1:

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml apply -f tenants/tenant-a/gpu-pods.yaml
kubectl --kubeconfig tenant-a-kubeconfig.yaml get pods
```

Output:

```text
NAME                        READY   STATUS    RESTARTS   AGE
chat-app-8449c6b7f8-xncr4   1/1     Running   0          3m
notebook-649bdc56f9-8jg7k   0/1     Pending   0          12s
notebook-649bdc56f9-55hkj   1/1     Running   0          12s
```

The second pod stays Pending. The reason is in the events:

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml get events --field-selector type=Warning
```

Output:

```text
Error syncing to host cluster: ... exceeded quota: vc-tenant-a, requested: requests.nvidia.com/gpu=1,
used: requests.nvidia.com/gpu=1, limited: requests.nvidia.com/gpu=1
```

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml delete -f tenants/tenant-a/gpu-pods.yaml
```

### Step 19: Can Tenant A reach something it should not?

We tried these addresses from inside Tenant A's app pod:

| From Tenant A to | Result |
|---|---|
| The AI gateway | **Reached** (200) |
| vLLM directly | **Blocked** (timed out) |
| Tenant B's app, gateway and Prometheus | **Blocked** (timed out) |
| The platform's Prometheus and Grafana | **Blocked** (timed out) |
| The AI gateway's `/metrics` page, with Tenant A's key | **Refused** (401) |
| Tenant B's Grafana, with Tenant A's password | **Refused** (401) |

The `/metrics` page shows the usage of **every** tenant. That is why a tenant key may only call the chat API and list the models.

Try vLLM yourself. The first command saves its address:

```bash
VLLM=$(kubectl get svc vllm -n ai-platform -o jsonpath='{.spec.clusterIP}')
kubectl --kubeconfig tenant-a-kubeconfig.yaml exec deploy/chat-app -- python -c "import urllib.request as u; u.urlopen('http://$VLLM:8000/health', timeout=4)"
```

**Check:** it fails with `timed out`. On EKS, if it works, Calico is not enforcing the rules: go back to Step 3.

### Step 20: Can a noisy tenant slow down the others?

This is the most important test. `load_client.py` sends requests and measures the **time to first token**. First, Tenant B alone with 2 users for 12 seconds:

```bash
kubectl --kubeconfig tenant-b-kubeconfig.yaml exec deploy/chat-app -- python /app/load_client.py 2 12
```

Now start 40 users from Tenant A in a **new terminal**, and run Tenant B for 25 seconds while Tenant A is busy:

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml exec deploy/chat-app -- python /app/load_client.py 40 32
kubectl --kubeconfig tenant-b-kubeconfig.yaml exec deploy/chat-app -- python /app/load_client.py 2 25
```

Tenant B becomes very slow, because Tenant A fills all 8 slots. Set the limits and repeat the same test:

```bash
python3 host-cluster/3-ai-service/tenant_key.py limit tenant-a
python3 host-cluster/3-ai-service/tenant_key.py limit tenant-b
```

Our results **on the laptop**. On a busy laptop every wait is longer, and on EKS your numbers will be different:

|  | Tenant B alone | Noisy Tenant A, no limits | Noisy Tenant A, with limits |
|---|---|---|---|
| **Tenant B: typical wait** | 0.40 s | **7.59 s** | **0.38 s** |
| **Tenant B: worst wait** | 0.83 s | 7.62 s | 1.35 s |
| **Tenant B: answers** | 12 in 12 s | 6 in 25 s | 27 in 25 s |
| **Tenant A: blocked (429)** | - | 0 | 2,094 |

**With limits, Tenant B gets its answers quickly again.** Tenant A still gets 4 requests at a time, and the rest are refused with error 429.

- `max_parallel_requests`: 4 requests at the same time
- `tpm_limit`: 20,000 tokens per minute
- `max_budget`: 5 USD every 30 days, then the key stops working
- `max_output_tokens`: 200 tokens in one answer

> The first three are built into LiteLLM. `max_output_tokens` is **our own** setting: LiteLLM only stores it, and our small script `limits.py` checks it.

## 6. Watch it

### Step 21: Open the dashboards

Open the three Grafana pages from Step 17:

- **Tenant A's and Tenant B's Grafana** show only that tenant. You can see the 429 errors start when the limit is set.
- **The platform team's Grafana** shows every tenant, the spend, the vLLM queue and the GPUs. With simulated GPUs, temperature and power say **No data**.

### Step 22: Follow one request with OpenTelemetry

Every answer from the app has a `trace_id`. In the platform team's Grafana open **Explore**, choose **Tempo** and **TraceQL**, and paste the ID. You see the time spent in both gateways, the app, LiteLLM and the model call.

You can also search. Slow Tenant B requests, and Tenant A requests that were refused:

```text
{resource.service.name="tenant-b-app" && trace:duration>2s}
{resource.k8s.namespace.name="tenant-a" && span.http.response.status_code=429}
```

## 7. Use a real GPU (only EKS)

### Step 23: Change to the NVIDIA T4

Skip this step if you do not need a real GPU. It adds about 0.54 USD per hour. Remove the simulated GPUs, start the GPU node and install the real GPU Operator:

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

> Helm does not delete CRDs. The simulated operator leaves a cut-down copy of two of them, so we delete these before the real operator installs its own.

Start the real vLLM. The first start downloads a large image and the model (about 3 GB):

```bash
kubectl apply -f eks/vllm-gpu.yaml
kubectl rollout status deployment/vllm -n ai-platform --timeout=20m
curl "https://tenant-a.$DOMAIN/ask?q=What+is+Kubernetes"
```

**Check:** now the answer is **real**, from Qwen 2.5 on the T4. Repeat Step 20 to get real numbers.

- `enableServiceLinks: false` in the file is important. Our Service is called `vllm`, so Kubernetes would set `VLLM_PORT` to an address, and vLLM would stop with an error.
- The trace should show one more step, from **vLLM** itself.
- There is only **one** GPU, and vLLM uses all of it. So Step 18 works only with the simulated GPUs.
- A T4 has **no MIG**. To split a GPU between Tenant A and Tenant B you need an A100 or H100, which costs much more.

## 8. Pause or delete the lab

### Step 24: Clean up

**On the laptop**

To free the memory but **keep everything**, stop the cluster and start it later. Wait about 2 minutes after the start:

```bash
docker stop tenant-lab-worker tenant-lab-control-plane
docker start tenant-lab-control-plane tenant-lab-worker
```

This **deletes** the whole lab cluster, with both virtual clusters inside it:

```bash
kind delete cluster --name tenant-lab
rm -f tenant-a.key tenant-b.key tenant-a-grafana.key tenant-b-grafana.key tenant-a-kubeconfig.yaml tenant-b-kubeconfig.yaml
```

**On AWS EKS**

**Do not skip this step.** The load balancer and the disks must go **before** the cluster, or you keep paying for them. Stop the tunnel from Step 10 with Ctrl+C. Then check where you are:

```bash
source eks/env.sh
kubectl config current-context
```

**Check:** the name contains `tenant-lab-eks`. If not, **stop**. One command below deletes **every disk claim in the cluster**.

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

## 9. Common errors

| Problem | What to do |
|---|---|
| `port is already allocated` in Step 2 | Stop the program that uses it, or change `hostPort` |
| vLLM pods stay Pending | Check the node label in Step 2 and the pods in the `gpu-operator` namespace |
| vCluster Platform restarts with `loft host not set` | Add `config.loftHost` to its values, as in Step 9 |
| `503` or `404` from an address | Check both routes: `kubectl get httproute -A` on the host and in the tenant |
| `connection refused` on 8443 | The virtual cluster is still starting. Check `kubectl get pods -n tenant-a` |
| 401 from the AI gateway | The Secret has the wrong key. Create it again and restart the app |
| Grafana does not find a trace | Wait about 10 seconds. Tempo keeps the traces for 24 hours. Check `kubectl logs -n monitoring deploy/otel-collector` |
| The GPU panels show 0 after you restart Docker | Run `kubectl delete cm topology-tenant-lab-worker -n gpu-operator`, then `kubectl rollout restart deploy,ds -n gpu-operator`. After a minute run `kubectl delete pod -n ai-platform -l app=vllm` |
| EKS: pods stay Pending with `unbound PersistentVolumeClaims` | Apply `eks/storageclass.yaml` from Step 3 |
| EKS: `EXTERNAL-IP` stays `<pending>` | Run `kubectl logs -n kube-system deploy/aws-load-balancer-controller`. The reason is in the last lines |
| EKS: the certificate does not finish | The domain must use the name servers of this Route 53 zone. Compare them with `dig NS $DOMAIN` |
| EKS: the browser cannot open any address | Your IP address changed. Run `source eks/env.sh`, set `CERT` again (Step 3 C), and repeat Step 5 |
| EKS: `connection refused` on 8443, 8444 or 4000 | The tunnel from Step 10 is not running |
| EKS: the GPU node does not start | AWS may have no free T4 at the moment. Wait and try again, and check the G and VT quota |
| `401` from `tenant_key.py` | Load the settings from Step 1 again |
| A variable is empty in a new terminal | `ZONE`, `CERT`, `T` and the others live in one terminal only. Run the command that sets it again |
