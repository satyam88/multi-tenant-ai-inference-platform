# Multi-tenant AI inference platform: step by step

From an empty cluster to the clean-up, on a laptop or on AWS EKS. Argo CD installs everything from Git. The idea and the architecture are in the [README](../README.md).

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
| **GPU** | Simulated | Simulated first, then a real **T4** in Step 21 |
| **Status** | Tested | Files checked, **not run on AWS yet** |

![Users connect over HTTPS to a load balancer with an ACM certificate. Route 53 points the names to the load balancer. It sends the traffic to the EKS cluster: host gateway, two tenant vClusters and LiteLLM on two normal nodes, and vLLM on a GPU node in Part 2](eks.png)

*The platform on AWS. Part 2 is Step 21*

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

**The cost starts in Step 3 and stops only when you finish Step 22.** If you forget it for one day, it costs about 13 USD, or 26 USD with the GPU node.

### What you need

- **Git**, **kubectl**, **Helm**, **Python 3** and **OpenSSL**. On Windows, use **Git Bash**.
- A free **GitHub account**. Argo CD reads the files from your own copy of the project.
- Free ports on your computer: **4000, 8443 and 8444**, and **8080** for the laptop lab.

| Only for the laptop | Only for AWS EKS |
|---|---|
| **Docker** with at least **12 GB** of memory. The running lab uses about 8 GB, and needs more while it starts | **AWS CLI** and **eksctl**, and a user that may create EKS, EC2, IAM, CloudFormation, ACM and Route 53 resources |
| **kind** | A **domain in Route 53**. The files use `example.com`, and you change it in Step 1 |
| Stop your other kind clusters first, for example with `docker stop <name>-control-plane` | Quota: 8 vCPUs of **Running On-Demand Standard instances**. For Step 21 also 4 vCPUs of **Running On-Demand G and VT instances**. New accounts have 0, so ask some days before |

For EKS, check the account and the two quotas:

```bash
aws sts get-caller-identity
aws service-quotas get-service-quota --region us-west-2 --service-code ec2 --quota-code L-1216C47A --query Quota.Value
aws service-quotas get-service-quota --region us-west-2 --service-code ec2 --quota-code L-DB2E81BA --query Quota.Value
```

**Check:** the first command shows the account you want to use. The others show at least 8, and at least 4 for Step 21.

## 2. Deploy the host cluster

### Step 1: Get your own copy of the project

Argo CD installs what it finds in **Git**. So you need your own copy on GitHub, which you can change:

- Open `https://github.com/satyam88/multi-tenant-ai-inference-platform` and press **Fork**. Keep the copy **public**, so Argo CD can read it without a password.

Download your copy, and put its address in the files:

```bash
GITHUB_USER=your-github-name
git clone https://github.com/$GITHUB_USER/multi-tenant-ai-inference-platform.git
cd multi-tenant-ai-inference-platform
grep -rl 'github.com/satyam88' argocd host-cluster | xargs perl -pi -e "s|github.com/satyam88|github.com/$GITHUB_USER|g"
```

**Only for EKS:** put your own domain in the files too. Use a **second clone** if you also keep the laptop lab, because each copy has its own passwords:

```bash
MY_DOMAIN=your-domain.com
grep -rl 'example\.com' eks host-cluster tenant-cluster --include='*.yaml' | xargs perl -pi -e "s/example\.com/$MY_DOMAIN/g"
```

Send the changes to GitHub:

```bash
git commit -am "use my own repository"
git push
```

**Check:** on GitHub, `argocd/root-laptop.yaml` shows your own name in `repoURL`.

### Step 2: Load the settings

This file makes **random passwords** and keeps kubectl on this lab only. Load it in **every new terminal**:

<details><summary><code>env.sh</code></summary>

```bash
# env.sh - settings for the lab. Run this in EVERY new terminal, from the root of the project:
#   source env.sh laptop       or       source env.sh eks
case "$1" in
  laptop) export KUBECONFIG="$PWD/laptop-kubeconfig.yaml" WEB=http DOMAIN=localhost:8080 ;;
  eks)    export KUBECONFIG="$PWD/eks-kubeconfig.yaml" WEB=https AWS_REGION=us-west-2 AWS_PAGER=""
          export DOMAIN=$(sed -n 's/^ *DomainName: "\*\.\([^"]*\)".*/\1/p' eks/certificate.yaml) ;;
  *)      echo "use: source env.sh laptop   or   source env.sh eks" ;;
esac
# each place has its own kubeconfig file, so no command can reach another cluster by mistake

# random passwords, made once and kept in *.key files (git ignores them)
[ -s platform.key ] || (umask 077; openssl rand -hex 12 > platform.key)
[ -s master.key ]   || (umask 077; echo "sk-$(openssl rand -hex 16)" > master.key)
export PLATFORM_PASSWORD=$(cat platform.key) LITELLM_MASTER_KEY=$(cat master.key)
echo "web: $WEB://...$DOMAIN   kubeconfig: $KUBECONFIG"
```

</details>

**On the laptop**

```bash
source env.sh laptop
```

**On AWS EKS**

```bash
source env.sh eks
```

**Check:** the last line shows your web address and a kubeconfig file inside this folder.

> The passwords are in files that end with `.key`. Git ignores them, so they never reach GitHub.

### Step 3: Create the cluster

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

**The cost starts here.** It takes about 20 minutes. `eks/cluster.yaml` asks for Kubernetes 1.36, two `m6i.xlarge` nodes, and a GPU node group with 0 nodes. If the laptop lab is running, stop it first, because it uses the same ports.

```bash
eksctl create cluster -f eks/cluster.yaml --install-nvidia-plugin=false
kubectl label node $(kubectl get nodes -o jsonpath='{.items[0].metadata.name}') run.ai/simulated-gpu-node-pool=t4
kubectl get nodes
```

**Check:** in both places, two nodes are `Ready`. The label tells one of them to pretend that it has 4 GPUs.

### Step 4: Prepare AWS (only EKS)

On the laptop, go to Step 5. These things belong to AWS, so we install them before Argo CD.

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

It creates the AWS load balancer in Step 8:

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

### Step 5: Install Argo CD

Argo CD is the only tool of the platform that we install by hand:

```bash
helm upgrade -i argocd argo-cd --repo https://argoproj.github.io/argo-helm --version 10.21.2 -n argocd --create-namespace -f argocd/values.yaml
kubectl rollout status deployment/argocd-server -n argocd
kubectl get pods -n argocd
```

**Check:** all pods are `Running`. One pod called `redis-secret-init` may say `Completed`.

The important settings in `argocd/values.yaml`:

- `--enable-helm`: Kustomize may use Helm charts. Most of our tools are charts
- `timeout.reconciliation`: look for changes in Git every minute
- `health check for Application`: wait until one application is healthy before the next one starts

### Step 6: Create the passwords

Everybody can read a public repository, so **passwords never go to Git**. This script creates them in the cluster:

<details><summary><code>host-cluster/create-secrets.sh</code></summary>

```bash
#!/usr/bin/env bash
# create-secrets.sh - the passwords of the platform team. They are not in Git, so we create them before Argo CD starts
set -euo pipefail
new() { kubectl create "$@" --dry-run=client -o yaml | kubectl apply -f -; }
for ns in ai-platform monitoring vcluster-platform; do new namespace $ns; done

new secret generic grafana-login -n monitoring --from-literal=admin-user=admin --from-literal=admin-password="$PLATFORM_PASSWORD"
new secret generic platform-admin -n vcluster-platform --from-literal=password="$PLATFORM_PASSWORD"

# the database keeps its first password, so this Secret is created only once
kubectl get secret litellm -n ai-platform >/dev/null 2>&1 || {
  DB=$(openssl rand -hex 12)
  new secret generic litellm -n ai-platform --from-literal=LITELLM_MASTER_KEY="$LITELLM_MASTER_KEY" \
    --from-literal=DB_PASSWORD="$DB" --from-literal=DATABASE_URL="postgresql://litellm:$DB@litellm-db:5432/litellm"
}
```

</details>

```bash
./host-cluster/create-secrets.sh
```

> In a company, a tool such as **External Secrets** brings the passwords from a safe store, for example AWS Secrets Manager.

### Step 7: Let Argo CD install the platform

Now we apply **one file**. It points to the overlay of your place, and Argo CD does the rest:

<details><summary><code>argocd/root-laptop.yaml</code></summary>

```yaml
# root-laptop.yaml - the only application we apply by hand. It creates all the others
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: root
  namespace: argocd
spec:
  project: default
  source:
    repoURL: https://github.com/satyam88/multi-tenant-ai-inference-platform.git
    targetRevision: main
    path: host-cluster/overlays/laptop
  destination: { name: in-cluster, namespace: argocd }
  syncPolicy:
    automated: { prune: true, selfHeal: true }
    retry: { limit: 10, refresh: true, backoff: { duration: 15s, factor: 1, maxDuration: 3m } }
```

</details>

**On the laptop**

```bash
kubectl apply -f argocd/root-laptop.yaml
```

**On AWS EKS**

```bash
kubectl apply -f argocd/root-eks.yaml
```

**In both places**

```bash
kubectl get applications -n argocd
```

Output:

```text
NAME                SYNC STATUS   HEALTH STATUS
ai-service          Synced        Healthy
gateway             Synced        Healthy
gateway-api         Synced        Healthy
gpu-operator        Synced        Healthy
monitoring          Synced        Healthy
root                Synced        Healthy
routes              Synced        Healthy
tenant-a-vcluster   OutOfSync     Degraded
tenant-b-vcluster   OutOfSync     Degraded
vcluster-platform   Synced        Healthy
```

**Check:** repeat the command until all of them are `Synced` and `Healthy`. On the laptop it took about 7 minutes, mostly for the images. The two `tenant` lines stay `Degraded` until Step 10. That is correct: the route is there, but the tenant's own gateway is not.

| Order | Application | What it installs |
|---|---|---|
| 0 | `gateway-api`, `gpu-operator` | The Gateway API types. The simulated GPU Operator and DCGM |
| 1 | `gateway` | **Traefik**, the host gateway. **Gateway API** is the newer replacement for Ingress |
| 2 | `monitoring` | Prometheus and Grafana. **OpenTelemetry Collector** receives the traces, and **Tempo** stores them |
| 3 | `ai-service` | 2 vLLM pods with 4 slots each, so **8 requests at a time**. LiteLLM with Postgres, and the network rules |
| 4 | `vcluster-platform`, `routes` | The web UI for the tenant clusters, and the web addresses |
| 5 | `tenant-a-vcluster`, `tenant-b-vcluster` | The two virtual clusters |

The order comes from `sync-wave` in `host-cluster/base/apps`. This is how one folder of the base looks:

<details><summary><code>host-cluster/base/gateway/kustomization.yaml</code></summary>

```yaml
# gateway - the host gateway (Traefik)
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
helmCharts:
  - name: traefik
    repo: https://traefik.github.io/charts
    version: 43.4.0
    releaseName: traefik
    namespace: traefik
    skipTests: true
    valuesFile: values.yaml
```

</details>

### Step 8: The load balancer and the names (only EKS)

On the laptop, go to Step 9. The names `*.localhost` work without any setup.

The certificate and your IP address are different for everybody, so this part is not in Git. Only **your own IP address** can open the lab:

```bash
MY_IP=$(curl -s https://checkip.amazonaws.com)
sed "s|CERT_ARN|$CERT|; s|MY_IP|$MY_IP|" eks/load-balancer.yaml | kubectl apply -f -
kubectl get svc public -n traefik
```

**Check:** `EXTERNAL-IP` shows a name that ends with `amazonaws.com`. Now point the names to it:

```bash
aws elbv2 wait load-balancer-available --names tenant-lab-eks
LB_DNS=$(aws elbv2 describe-load-balancers --names tenant-lab-eks --query 'LoadBalancers[0].DNSName' --output text)
LB_ZONE=$(aws elbv2 describe-load-balancers --names tenant-lab-eks --query 'LoadBalancers[0].CanonicalHostedZoneId' --output text)
aws cloudformation deploy --stack-name tenant-lab-dns --template-file eks/dns.yaml --parameter-overrides HostedZoneId=$ZONE LoadBalancerDns=$LB_DNS LoadBalancerZone=$LB_ZONE
curl -s -o /dev/null -w '%{http_code}\n' https://argocd.$DOMAIN
```

**Check:** the last command shows **200**. If it shows `000`, wait a few minutes.

- All seven names point to **one** load balancer. The host gateway reads the name and picks the tenant, so you pay for one only.
- We write `grafana-tenant-a`, not `grafana.tenant-a`, because a wildcard certificate covers only **one** level.

### Step 9: Open Argo CD

This prints the address and the first password. The user is `admin`:

```bash
echo $WEB://argocd.$DOMAIN
kubectl get secret argocd-initial-admin-secret -n argocd -o jsonpath='{.data.password}' | base64 -d; echo
```

**Check:** you see every application. The buttons at the top change between cards and a list. Open `root` to see how it created the others.

![Argo CD web page with the applications of the platform and of both tenants, all Synced and Healthy](argocd.png)

*The list in Argo CD after Step 10, when the tenants are connected too*

**Only for EKS:** the admin page of LiteLLM and the tenants' Kubernetes APIs are not on the internet. This script brings them to your laptop. Open a **second terminal** in the same folder and leave it running:

```bash
source env.sh eks
./eks/port-forward.sh
```

## 3. Deploy the tenant clusters

### Step 10: Connect the tenants

Argo CD has already created both virtual clusters. But it does not have their **keys** yet, so it cannot install anything inside them. This script does three things for one tenant:

<details><summary><code>tenant-cluster/connect.sh</code></summary>

```bash
#!/usr/bin/env bash
# connect.sh <tenant> - connects a new virtual cluster to Argo CD and creates the tenant's secrets
set -euo pipefail
T=$1; K="kubectl --kubeconfig $T-kubeconfig.yaml"
new() { "$@" --dry-run=client -o yaml; }
part() { kubectl get secret "vc-$T" -n "$T" -o jsonpath="{.data.$1}"; }

# 1. the tenant's kubeconfig
(umask 077; part config | base64 -d > "$T-kubeconfig.yaml")

# 2. the tenant's secrets, inside the virtual cluster. They are not in Git
[ -s "$T-grafana.key" ] || (umask 077; openssl rand -hex 12 > "$T-grafana.key")
new $K create namespace monitoring | $K apply -f -
new $K create secret generic grafana-login -n monitoring --from-literal=admin-user=admin --from-literal=admin-password="$(cat "$T-grafana.key")" | $K apply -f -
[ -s "$T.key" ] || python3 tenant-cluster/tenant_key.py create "$T"
new $K create secret generic ai-key --from-literal=TENANT="$T" --from-literal=API_KEY="$(cat "$T.key")" | $K apply -f -

# 3. register the virtual cluster in Argo CD. The label "type: tenant" starts the tenant's applications
kubectl apply -f - <<Y
apiVersion: v1
kind: Secret
metadata:
  name: cluster-$T
  namespace: argocd
  labels: { argocd.argoproj.io/secret-type: cluster, type: tenant }
stringData:
  name: $T
  server: https://$T.$T                     # a name that is in the certificate of the virtual cluster
  config: |
    { "tlsClientConfig": { "caData": "$(part 'certificate-authority')", "certData": "$(part 'client-certificate')", "keyData": "$(part 'client-key')" } }
Y
```

</details>

First **Tenant A**:

```bash
./tenant-cluster/connect.sh tenant-a
kubectl get applications -n argocd
```

**Check:** there is a new application, `tenant-a-apps`. Wait until it is `Synced` and `Healthy`, and then `tenant-a-vcluster` is `Healthy` too. It took 2 to 4 minutes. Then connect **Tenant B**:

```bash
./tenant-cluster/connect.sh tenant-b
kubectl get applications -n argocd
```

Output:

```text
NAME                SYNC STATUS   HEALTH STATUS
ai-service          Synced        Healthy
gateway             Synced        Healthy
gateway-api         Synced        Healthy
gpu-operator        Synced        Healthy
monitoring          Synced        Healthy
root                Synced        Healthy
routes              Synced        Healthy
tenant-a-apps       Synced        Healthy
tenant-a-vcluster   Synced        Healthy
tenant-b-apps       Synced        Healthy
tenant-b-vcluster   Synced        Healthy
vcluster-platform   Synced        Healthy
```

This one application installed the tenant's **own gateway**, its **own Prometheus and Grafana**, and its **chat app**. The same base is used for both tenants:

<details><summary><code>tenant-cluster/overlays/tenant-a/inside/kustomization.yaml</code></summary>

```yaml
# Tenant A's own tools and app, INSIDE its virtual cluster
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.0/standard-install.yaml
  - ../../../base/app
  - routes.yaml
helmCharts:
  - name: traefik
    repo: https://traefik.github.io/charts
    version: 43.4.0
    releaseName: gateway
    namespace: gateway
    skipTests: true
    valuesFile: ../../../base/gateway-values.yaml
    valuesInline:
      tracing: { serviceName: tenant-a-gateway }
  - name: kube-prometheus-stack
    repo: https://prometheus-community.github.io/helm-charts
    version: 94.6.0
    releaseName: monitoring
    namespace: monitoring
    includeCRDs: true
    skipTests: true
    valuesFile: ../../../base/monitoring-values.yaml
patches:
  - target: { kind: CustomResourceDefinition }    # install the resource types before the things that use them
    patch: |
      apiVersion: apiextensions.k8s.io/v1
      kind: CustomResourceDefinition
      metadata:
        name: all
        annotations: { argocd.argoproj.io/sync-wave: "-1", argocd.argoproj.io/sync-options: ServerSideApply=true }
```

</details>

The keys have **no limits** yet. We add the limits in Step 18.

### Step 11: What a tenant may do

The limits and the network rules of every virtual cluster are in one file:

<details><summary><code>tenant-cluster/base/vcluster-values.yaml</code></summary>

```yaml
# vcluster-values.yaml - the same for every tenant: limits, network rules, and the shared services it can see
controlPlane:
  # only one copy runs, so it needs no election. A lost one would restart the virtual cluster
  distro: { k8s: { controllerManager: { extraArgs: ["--leader-elect=false"] } } }
  service:
    spec:
      type: NodePort                         # lab only: the tenant reaches its API from the laptop
  statefulSet:
    resources: { limits: { cpu: "2" } }      # the first installation needs more than 1
    persistence:
      volumeClaim:
        size: 1Gi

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

There are two doors to an app. The **host gateway** sends all addresses of Tenant A to Tenant A's own gateway:

<details><summary><code>tenant-cluster/overlays/tenant-a/vcluster/host-route.yaml</code></summary>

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

`gateway-x-gateway-x-tenant-a` is the name vCluster gives the tenant's gateway Service on the host: **service-x-namespace-x-vcluster**. **Tenant A's gateway** decides what each address opens:

<details><summary><code>tenant-cluster/overlays/tenant-a/inside/routes.yaml</code></summary>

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

Ask a question:

```bash
curl "$WEB://tenant-a.$DOMAIN/ask?q=Hello"
curl "$WEB://tenant-b.$DOMAIN/ask?q=Hello"
```

**Check:** each answer has the tenant's name in it. The text itself is only sample text, because the model is simulated.

### Step 12: Show both in the vCluster Platform UI

- Print the address with `echo $WEB://platform.$DOMAIN` and open it.
- The user is `admin`. The password is in the file `platform.key`.
- The first time, activate it with your **email address**. The Free plan needs an account but no card.

> The platform contacts the vendor's licence server and sends usage data. A new install must be activated again.

After the activation, register both tenants. `connect_platform_ui.py` gives each virtual cluster its own connection key and restarts it:

```bash
kubectl apply -f tenant-cluster/platform-ui.yaml
python3 tenant-cluster/connect_platform_ui.py tenant-a
python3 tenant-cluster/connect_platform_ui.py tenant-b
```

**Check:** open **Clusters** in the UI. After about a minute both tenants are **Running**.

## 4. Work with GitOps

### Step 13: Change something in Git

From now on, a change is a **commit**. In `tenant-cluster/base/app/app.yaml` change `replicas: 1` to `replicas: 2`, and send it to GitHub:

```bash
perl -pi -e 's/replicas: 1 /replicas: 2 /' tenant-cluster/base/app/app.yaml
git commit -am "two copies of the chat app"
git push
```

Wait a minute or two, or press **Refresh** in Argo CD. Then look at both tenants:

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml get deployment chat-app
kubectl --kubeconfig tenant-b-kubeconfig.yaml get deployment chat-app
```

**Check:** both show `2/2`. One line in the **base** changed every tenant. For only one tenant, make the change in its **overlay**.

To go back, undo the commit. The history in Git shows who changed what, and when:

```bash
git revert --no-edit HEAD
git push
```

### Step 14: Change something by hand

Delete the app in Tenant A's cluster, as if it was a mistake, and look again after some seconds:

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml delete deployment chat-app
kubectl --kubeconfig tenant-a-kubeconfig.yaml get deployment chat-app
```

**Check:** the app is back. In our test it took 9 seconds. The setting `selfHeal: true` does this.

- **prune: true** also deletes things from the cluster when you delete them from Git.
- The passwords, the tenants' keys and their limits are **not** in Git, so Argo CD does not touch them.
- The project `tenants` in `host-cluster/base/apps/projects.yaml` may install only inside the virtual clusters, never on the host.

## 5. Look from both sides

### Step 15: See the platform and open it

**As Tenant A**, in its own cluster:

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml get pods -A
```

Output:

```text
NAMESPACE     NAME                                                   READY   STATUS
default       chat-app-576b764c56-qhkdf                              1/1     Running
gateway       gateway-69c85d4b4f-n7bmt                               1/1     Running
kube-system   coredns-df8c87f55-8gxfp                                1/1     Running
monitoring    monitoring-grafana-6ffc5ffb4d-22f5z                    3/3     Running
monitoring    monitoring-kube-prometheus-operator-86c6466949-bgbrm   1/1     Running
monitoring    monitoring-kube-state-metrics-599b97c458-wrhk9         1/1     Running
monitoring    prometheus-monitoring-kube-prometheus-prometheus-0     2/2     Running
```

Tenant A cannot see Tenant B, vLLM or any host namespace. **As the platform team**, on the host:

```bash
kubectl get pods -n tenant-a
```

Output:

```text
NAME                                                              READY   STATUS
chat-app-576b764c56-qhkdf-x-default-x-tenant-a                    1/1     Running
coredns-df8c87f55-8gxfp-x-kube-system-x-tenant-a                  1/1     Running
gateway-69c85d4b4f-n7bmt-x-gateway-x-tenant-a                     1/1     Running
monitoring-grafana-6ffc5ffb4d-22f5z-x-monitoring-x-tenant-a       3/3     Running
monitoring-kube-prometheus-operator-86c6466949-bgbrm-728022fea3   1/1     Running
monitoring-kube-state-metrics-599b97c458-wrhk9-x-mon-33a4ac58f3   1/1     Running
prometheus-monitoring-kube-prometheus-prometheus-0-x-1b8510b5a8   2/2     Running
tenant-a-0                                                        1/1     Running
```

- `tenant-a-0` is the virtual control plane.
- vCluster copied the tenant's pods to the host and renamed them: **pod-x-namespace-x-cluster**. Long names are cut short.

**How does a request find its tenant?**

All users come in through the same door. The **hostname** in the web address decides which tenant gets the request:

| Step | What happens |
|---|---|
| **1. Entry point** | On the laptop, kind sends port 8080 to the host gateway. On EKS, Route 53 points every address to one load balancer, which sends the traffic to the host gateway. |
| **2. Host gateway** | It reads the hostname, for example `tenant-a.localhost`, and finds the matching route in the tenant's `host-route.yaml`. |
| **3. Tenant's gateway** | It reads the hostname again. The tenant's `routes.yaml` sends `tenant-a.localhost` to the chat app and `grafana-tenant-a.localhost` to Grafana. |

> The hostname only chooses the route. It is **not a login**: anyone who can reach the host gateway can open Tenant B's address. On a real platform, every app also needs its own login.

**Open the addresses**

| What opens | On the laptop (http, port 8080) | On AWS EKS (https) |
|---|---|---|
| Tenant A's app | `tenant-a.localhost:8080/ask?q=Hello` | `tenant-a.example.com/ask?q=Hello` |
| Tenant B's app | `tenant-b.localhost:8080/ask?q=Hello` | `tenant-b.example.com/ask?q=Hello` |
| Tenant A's Grafana | `grafana-tenant-a.localhost:8080` | `grafana-tenant-a.example.com` |
| Tenant B's Grafana | `grafana-tenant-b.localhost:8080` | `grafana-tenant-b.example.com` |
| Argo CD | `argocd.localhost:8080` | `argocd.example.com` |
| The platform team's Grafana | `grafana-platform.localhost:8080` | `grafana-platform.example.com` |
| vCluster Platform | `platform.localhost:8080` | `platform.example.com` |

The user is always `admin`. The passwords are in `tenant-a-grafana.key` and `tenant-b-grafana.key`. For the platform team's Grafana and vCluster Platform use the one in `platform.key`. Argo CD has its own password, from Step 9.

> On the laptop: if `tenant-a.localhost` does not open (Safari and some older systems), add this line to `/etc/hosts`, or on Windows to `C:\Windows\System32\drivers\etc\hosts`:

```text
127.0.0.1 tenant-a.localhost tenant-b.localhost grafana-tenant-a.localhost grafana-tenant-b.localhost grafana-platform.localhost platform.localhost argocd.localhost
```

On the laptop the `example.com` names work too. They do not point to the laptop, so we tell curl where to go:

```bash
curl --resolve tenant-a.example.com:8080:127.0.0.1 "http://tenant-a.example.com:8080/ask?q=What+is+Kubernetes"
curl --resolve tenant-z.example.com:8080:127.0.0.1 "http://tenant-z.example.com:8080/"
```

Output:

```text
{"tenant": "tenant-a", "answer": "Today is a nice sunny day. To be or not ", "first_token_s": 0.45, "trace_id": "f21f1d9f1db01d12d58424b929159d54"}
404 page not found
```

- There is no tenant called tenant-z, so it gets 404.
- The model is simulated, so the answers are sample text and not real answers.

## 6. Test the isolation

### Step 16: Can a tenant take more GPUs than its share?

Tenant A asks for 2 GPUs, but its quota is 1:

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml apply -f tenant-cluster/gpu-pods.yaml
kubectl --kubeconfig tenant-a-kubeconfig.yaml get pods
```

Output:

```text
NAME                        READY   STATUS    RESTARTS   AGE
chat-app-576b764c56-qhkdf   1/1     Running   0          103s
notebook-649bdc56f9-945dm   1/1     Running   0          12s
notebook-649bdc56f9-q5d9p   0/1     Pending   0          12s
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
kubectl --kubeconfig tenant-a-kubeconfig.yaml delete -f tenant-cluster/gpu-pods.yaml
```

### Step 17: Can Tenant A reach something it should not?

We tried these addresses from inside Tenant A's app pod:

| From Tenant A to | Result |
|---|---|
| The AI gateway | **Reached** (200) |
| vLLM directly | **Blocked** (timed out) |
| Tenant B's app, gateway and Prometheus | **Blocked** (timed out) |
| Argo CD, and the platform's Prometheus, Tempo and database | **Blocked** (timed out) |
| Tenant B's Kubernetes API, and the internet | **Blocked** (timed out) |
| The AI gateway's `/metrics` page, with Tenant A's key | **Refused** (401) |
| Tenant B's Grafana, with Tenant A's password | **Refused** (401) |

The `/metrics` page shows the usage of **every** tenant. That is why a tenant key may only call the chat API and list the models.

Try vLLM yourself. The first command saves its address:

```bash
VLLM=$(kubectl get svc vllm -n ai-platform -o jsonpath='{.spec.clusterIP}')
kubectl --kubeconfig tenant-a-kubeconfig.yaml exec deploy/chat-app -- python -c "import urllib.request as u; u.urlopen('http://$VLLM:8000/health', timeout=4)"
```

**Check:** it fails with `timed out`. On EKS, if it works, Calico is not enforcing the rules: go back to Step 4.

### Step 18: Can a noisy tenant slow down the others?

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
python3 tenant-cluster/tenant_key.py limit tenant-a
python3 tenant-cluster/tenant_key.py limit tenant-b
```

Our results **on the laptop**. On a busy laptop every wait is longer, and on EKS your numbers will be different:

|  | Tenant B alone | Noisy Tenant A, no limits | Noisy Tenant A, with limits |
|---|---|---|---|
| **Tenant B: typical wait** | 0.41 s | **9.21 s** | **0.51 s** |
| **Tenant B: worst wait** | 0.71 s | 9.54 s | 0.97 s |
| **Tenant B: answers** | 14 in 12 s | 6 in 25 s | 26 in 25 s |
| **Tenant A: blocked (429)** | - | 0 | 1,841 |

**With limits, Tenant B gets its answers quickly again.** Tenant A still gets 4 requests at a time, and the rest are refused with error 429.

- `max_parallel_requests`: 4 requests at the same time
- `tpm_limit`: 20,000 tokens per minute
- `max_budget`: 5 USD every 30 days, then the key stops working
- `max_output_tokens`: 200 tokens in one answer

> The first three are built into LiteLLM. `max_output_tokens` is **our own** setting: LiteLLM only stores it, and our small script `limits.py` checks it.

## 7. Watch it

### Step 19: Open the dashboards

Open the three Grafana pages from Step 15:

- **Tenant A's and Tenant B's Grafana** show only that tenant. You can see the 429 errors start when the limit is set.
- **The platform team's Grafana** shows every tenant, the spend, the vLLM queue and the GPUs. With simulated GPUs, temperature and power say **No data**.

### Step 20: Follow one request with OpenTelemetry

Every answer from the app has a `trace_id`. In the platform team's Grafana open **Explore**, choose **Tempo** and **TraceQL**, and paste the ID. You see the time spent in both gateways, the app, LiteLLM and the model call.

You can also search. Slow Tenant B requests, and Tenant A requests that were refused:

```text
{resource.service.name="tenant-b-app" && trace:duration>2s}
{resource.k8s.namespace.name="tenant-a" && span.http.response.status_code=429}
```

## 8. Use a real GPU (only EKS)

### Step 21: Change to the NVIDIA T4

Skip this step if you do not need a real GPU. It adds about 0.54 USD per hour. First stop Argo CD from putting the simulated GPUs back, and remove them:

```bash
kubectl patch application root -n argocd --type merge -p '{"spec":{"syncPolicy":{"automated":null}}}'
kubectl delete application gpu-operator ai-service -n argocd --cascade=orphan
kubectl delete deployment vllm -n ai-platform
kubectl delete deploy,ds,cm,svc --all -n gpu-operator
kubectl delete crd clusterpolicies.nvidia.com computedomains.resource.nvidia.com --ignore-not-found
kubectl label node --all run.ai/simulated-gpu-node-pool-
```

> The simulated operator brings a cut-down copy of two resource types, so we delete these before the real operator installs its own.

Start the GPU node. Then point the root application to the overlay `eks-gpu` and send it to GitHub:

```bash
eksctl scale nodegroup --cluster tenant-lab-eks --name gpu --nodes 1
perl -pi -e 's|overlays/eks$|overlays/eks-gpu|' argocd/root-eks.yaml
git commit -am "use the real GPU"
git push
kubectl apply -f argocd/root-eks.yaml
kubectl get applications -n argocd
```

**Check:** `gpu-operator` and `ai-service` come back, and after some minutes they are `Healthy`. The first start downloads a large image and the model (about 3 GB). Then check the GPU and ask a question:

```bash
kubectl get nodes -o custom-columns='NODE:.metadata.name,GPUS:.status.allocatable.nvidia\.com/gpu'
curl "https://tenant-a.$DOMAIN/ask?q=What+is+Kubernetes"
```

**Check:** the new node shows `1`, and the answer is now **real**, from Qwen 2.5 on the T4. Repeat Step 18 to get real numbers.

This is all that the overlay changes in vLLM:

<details><summary><code>host-cluster/overlays/eks-gpu/ai-service/vllm-gpu.yaml</code></summary>

```yaml
# vllm-gpu.yaml - changes the simulated vLLM into the real one, on the T4
apiVersion: apps/v1
kind: Deployment
metadata:
  name: vllm
  namespace: ai-platform
spec:
  replicas: 1                                # one GPU, one pod
  template:
    metadata:
      annotations:
        run.ai/simulated-gpu-utilization: null
    spec:
      enableServiceLinks: false              # else Kubernetes sets VLLM_PORT to an address, and vLLM stops with an error
      nodeSelector: { alpha.eksctl.io/nodegroup-name: gpu }
      tolerations:
        - { key: nvidia.com/gpu, operator: Exists, effect: NoSchedule }
      containers:
        - name: vllm
          image: vllm/vllm-openai:v0.36.0
          args: ["--model", "Qwen/Qwen2.5-1.5B-Instruct", "--port", "8000", "--max-num-seqs", "8",
                 "--dtype", "half", "--max-model-len", "4096",       # half: a T4 has no bfloat16; 8 slots, as 2 x 4 in the simulated lab
                 "--otlp-traces-endpoint", "http://otel-collector.monitoring:4318/v1/traces"]
          env:                               # the real vLLM adds its own step to each trace
            - { name: OTEL_SERVICE_NAME, value: vllm }
            - { name: OTEL_EXPORTER_OTLP_TRACES_PROTOCOL, value: http/protobuf }
          ports:
            - { name: http, containerPort: 8000 }
          startupProbe:                      # the first start downloads the model (about 3 GB)
            httpGet: { path: /health, port: 8000 }
            periodSeconds: 10
            failureThreshold: 90
          readinessProbe:
            httpGet: { path: /health, port: 8000 }
          resources:
            requests: { cpu: "2", memory: 8Gi }
            limits:
              nvidia.com/gpu: 1
          volumeMounts:
            - { name: shm, mountPath: /dev/shm }
      volumes:
        - name: shm
          emptyDir: { medium: Memory, sizeLimit: 2Gi }
```

</details>

- `enableServiceLinks: false` in the file is important. Our Service is called `vllm`, so Kubernetes would set `VLLM_PORT` to an address, and vLLM would stop with an error.
- The trace should show one more step, from **vLLM** itself.
- There is only **one** GPU, and vLLM uses all of it. So Step 16 works only with the simulated GPUs.
- A T4 has **no MIG**. To split a GPU between Tenant A and Tenant B you need an A100 or H100, which costs much more.

## 9. Pause or delete the lab

### Step 22: Clean up

**On the laptop**

To free the memory but **keep everything**, stop the cluster and start it later. Wait a few minutes after the start:

```bash
docker stop tenant-lab-worker tenant-lab-control-plane
docker start tenant-lab-control-plane tenant-lab-worker
```

This **deletes** the whole lab cluster, with both virtual clusters inside it. Your files on GitHub stay:

```bash
kind delete cluster --name tenant-lab
rm -f *.key *-kubeconfig.yaml
```

**On AWS EKS**

**Do not skip this step.** The load balancer and the disks must go **before** the cluster, or you keep paying for them. Stop the tunnel from Step 9 with Ctrl+C. Then check where you are:

```bash
source env.sh eks
kubectl config current-context
```

**Check:** the name contains `tenant-lab-eks`. If not, **stop**. One command below deletes **every disk claim in the cluster**.

Argo CD goes first, or it would install everything again while we delete it:

```bash
helm uninstall argocd -n argocd
aws cloudformation delete-stack --stack-name tenant-lab-dns
kubectl delete -f tenant-cluster/platform-ui.yaml
kubectl delete service public -n traefik
aws elbv2 wait load-balancers-deleted --names tenant-lab-eks
kubectl delete namespace tenant-a tenant-b ai-platform monitoring
kubectl delete pvc --all -A
kubectl get pv
```

**Check:** the last command says `No resources found`. Repeat it until it does.

```bash
eksctl delete cluster --name tenant-lab-eks --region us-west-2 --disable-nodegroup-eviction --wait
aws cloudformation delete-stack --stack-name tenant-lab-cert
rm -f *.key *-kubeconfig.yaml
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

## 10. Common errors

### While you install

| Problem | What to do |
|---|---|
| `port is already allocated` in Step 3 | Stop the program that uses it, or change `hostPort` |
| vLLM pods stay Pending | Check the node label in Step 3 and the pods in the `gpu-operator` namespace |
| An application is not `Healthy` | Open it in Argo CD and click the red part. Or run `kubectl describe application <name> -n argocd` |
| Argo CD shows `repository not found` | Your copy on GitHub must be public, and `repoURL` must have your name (Step 1) |
| Pods restart or everything is slow on the laptop | Docker needs more memory. Stop your other containers and clusters (`docker ps`), and give Docker 12 GB |
| Your change does not arrive | Did you run `git push`? Argo CD reads GitHub, not your laptop |
| `tenant-a-apps` shows `certificate signed by unknown authority` | The virtual cluster was deleted and made again. Run `connect.sh tenant-a`, then `kubectl rollout restart statefulset argocd-application-controller -n argocd` |
| `401` from `tenant_key.py` | Load the settings from Step 2 again |

### While you test

| Problem | What to do |
|---|---|
| `503` or `404` from an address | Check both routes: `kubectl get httproute -A` on the host and in the tenant |
| `connection refused` on 8443 | The virtual cluster is still starting. Check `kubectl get pods -n tenant-a` |
| 401 from the AI gateway | Run `connect.sh` for this tenant again and restart the app |
| Grafana does not find a trace | Wait about 10 seconds. Tempo keeps the traces for 24 hours. Check `kubectl logs -n monitoring deploy/otel-collector` |
| The GPU panels show 0 after you restart Docker | Run `kubectl delete cm topology-tenant-lab-worker -n gpu-operator`, then `kubectl rollout restart deploy,ds -n gpu-operator`. After a minute run `kubectl delete pod -n ai-platform -l app=vllm` |

### Only on AWS EKS

| Problem | What to do |
|---|---|
| Pods stay Pending with `unbound PersistentVolumeClaims` | Apply `eks/storageclass.yaml` from Step 4 |
| `EXTERNAL-IP` stays `<pending>` | Run `kubectl logs -n kube-system deploy/aws-load-balancer-controller`. The reason is in the last lines |
| The certificate does not finish | The domain must use the name servers of this Route 53 zone. Compare them with `dig NS $DOMAIN` |
| The browser cannot open any address | Your IP address changed. Run `source env.sh eks`, set `CERT` again (Step 4 C), and repeat the first part of Step 8 |
| `connection refused` on 8443, 8444 or 4000 | The tunnel from Step 9 is not running |
| The GPU node does not start | AWS may have no free T4 at the moment. Wait and try again, and check the G and VT quota |
| A variable is empty in a new terminal | `ZONE`, `CERT` and the others live in one terminal only. Run the command that sets it again |
