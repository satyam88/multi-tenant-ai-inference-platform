# Multi-Tenant AI Inference Platform

Two tenants share one LLM on Kubernetes. Each tenant has its own virtual cluster, its own key and its own limits, so a noisy tenant cannot slow down the other one.

It runs on a laptop with [kind](https://kind.sigs.k8s.io/) and **simulated GPUs**. To run it on AWS, follow the [EKS step-by-step guide](docs/eks-step-by-step.md).

![Architecture](docs/architecture.png)

On the laptop there is no cloud load balancer: kind sends port 8080 to the host gateway.

## How a request flows

1. Each tenant has its own web address. All addresses lead to the same entry point.
2. The **host gateway** (Traefik, Gateway API) reads the hostname and picks the tenant.
3. The **tenant's own gateway**, inside its vCluster, sends the request to the app.
4. **LiteLLM** checks the tenant's key and limits.
5. **vLLM** answers from the GPU node.

## The noisy neighbour test

Tenant A sends traffic from 40 users while Tenant B sends normal traffic from 2 users. The wait is the time to first token for Tenant B.

| | Tenant B alone | Noisy Tenant A, no limits | Noisy Tenant A, with limits |
|---|---|---|---|
| Typical wait | 0.40 s | **7.59 s** | **0.38 s** |
| Worst wait | 0.83 s | 7.62 s | 1.35 s |
| Tenant A requests blocked (429) | - | 0 | 2,094 |

Limits for each tenant: 4 requests at a time, 20,000 tokens per minute, 200 tokens per answer and 5 USD per 30 days.

> These numbers come from a laptop with simulated GPUs and a simulated vLLM. They show the behaviour, not real GPU speed.

## What is inside

| Folder | What it has |
|---|---|
| `host-cluster/1-gpu` | Simulated GPU Operator and DCGM, plus MIG and time-slicing settings for a real GPU |
| `host-cluster/2-gateway` | Host gateway and the platform team's routes |
| `host-cluster/3-ai-service` | vLLM, LiteLLM, Postgres, network rules and the tenant key script |
| `host-cluster/4-monitoring` | Prometheus, Grafana, OpenTelemetry Collector and Tempo |
| `host-cluster/5-vcluster-platform` | vCluster Platform UI and tenant registration |
| `tenants/tenant-a`, `tenants/tenant-b` | Each tenant's vCluster, gateway, monitoring, app and routes |
| `eks` | Only what is different on AWS ([step-by-step guide](docs/eks-step-by-step.md)) |

## Run it on a laptop

You need Docker with at least 10 GB of memory, kind, kubectl, Helm and Python 3. Ports 8080, 4000, 8443 and 8444 must be free. Run every command from the root of this repo.

### 1. Host cluster and simulated GPUs

```bash
kind create cluster --config host-cluster/kind.yaml
kubectl label node tenant-lab-worker run.ai/simulated-gpu-node-pool=t4
```

```bash
helm upgrade -i gpu-operator oci://ghcr.io/run-ai/fake-gpu-operator/fake-gpu-operator --version 0.2.1 -n gpu-operator --create-namespace -f host-cluster/1-gpu/fake-gpu-values.yaml
```

### 2. Gateway API and the host gateway

```bash
kubectl apply --server-side -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.0/standard-install.yaml
helm upgrade -i traefik traefik --repo https://traefik.github.io/charts --version 43.4.0 -n traefik --create-namespace -f host-cluster/2-gateway/values.yaml
```

### 3. The model and the AI gateway

```bash
kubectl create namespace ai-platform
kubectl apply -f host-cluster/3-ai-service/
kubectl get pods -n ai-platform
```

Wait until all four pods are Running.

### 4. Monitoring and tracing

```bash
kubectl create namespace monitoring
kubectl create secret generic grafana-login -n monitoring --from-literal=admin-user=admin --from-literal=admin-password=platform-1234
helm upgrade -i monitoring kube-prometheus-stack --repo https://prometheus-community.github.io/helm-charts --version 94.6.0 -n monitoring -f host-cluster/4-monitoring/values.yaml
kubectl apply -f host-cluster/4-monitoring/monitors.yaml
kubectl apply -n monitoring -f host-cluster/4-monitoring/dashboard.yaml -f host-cluster/4-monitoring/dashboard-gpu.yaml
helm upgrade -i tempo tempo --repo https://grafana-community.github.io/helm-charts --version 3.2.2 -n monitoring -f host-cluster/4-monitoring/tempo-values.yaml
helm upgrade -i otel-collector opentelemetry-collector --repo https://open-telemetry.github.io/opentelemetry-helm-charts --version 0.185.0 -n monitoring -f host-cluster/4-monitoring/otel-collector-values.yaml
```

### 5. vCluster Platform UI and the platform routes

The UI is optional. The namespace and the routes are needed in both cases:

```bash
kubectl create namespace vcluster-platform
kubectl apply -f host-cluster/2-gateway/routes.yaml
```

To install the UI:

```bash
kubectl create secret generic platform-admin -n vcluster-platform --from-literal=password=platform-1234
helm upgrade -i vcluster-platform vcluster-platform --repo https://charts.loft.sh --version 5.0.1 -n vcluster-platform -f host-cluster/5-vcluster-platform/values.yaml
kubectl rollout status deployment/loft -n vcluster-platform
```

Open http://platform.localhost:8080 and sign in with `admin` / `platform-1234`. The first time, it asks you to activate it with your email address. It contacts the vendor's licence server and sends usage data.

### 6. Deploy the tenants

Run this whole block for Tenant A. Then run it again with `T=tenant-b`. In order, it creates the virtual cluster, the tenant's gateway, its Prometheus and Grafana, its key and app, and its web addresses.

```bash
T=tenant-a

helm upgrade -i $T vcluster --repo https://charts.loft.sh --version 0.38.1 -n $T --create-namespace -f tenants/$T/vcluster.yaml
kubectl rollout status statefulset/$T -n $T
kubectl get secret vc-$T -n $T -o jsonpath='{.data.config}' | base64 -d > $T-kubeconfig.yaml

kubectl --kubeconfig $T-kubeconfig.yaml apply --server-side -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.0/standard-install.yaml
helm --kubeconfig $T-kubeconfig.yaml upgrade -i gateway traefik --repo https://traefik.github.io/charts --version 43.4.0 -n gateway --create-namespace -f tenants/$T/gateway-values.yaml

kubectl --kubeconfig $T-kubeconfig.yaml create namespace monitoring
kubectl --kubeconfig $T-kubeconfig.yaml create secret generic grafana-login -n monitoring --from-literal=admin-user=admin --from-literal=admin-password=$T-1234
helm --kubeconfig $T-kubeconfig.yaml upgrade -i monitoring kube-prometheus-stack --repo https://prometheus-community.github.io/helm-charts --version 94.6.0 -n monitoring -f tenants/$T/monitoring-values.yaml

python3 host-cluster/3-ai-service/tenant_key.py create $T
kubectl --kubeconfig $T-kubeconfig.yaml create secret generic ai-key --from-literal=TENANT=$T --from-literal=API_KEY=$(cat $T.key)
kubectl --kubeconfig $T-kubeconfig.yaml create configmap app-code --from-file=tenants/$T/app.py --from-file=tenants/$T/load_client.py
kubectl --kubeconfig $T-kubeconfig.yaml apply -f tenants/$T/app.yaml -f tenants/$T/monitor.yaml
kubectl --kubeconfig $T-kubeconfig.yaml apply -n monitoring -f tenants/$T/dashboard.yaml

kubectl apply -f tenants/$T/host-route.yaml
kubectl --kubeconfig $T-kubeconfig.yaml apply -f tenants/$T/routes.yaml
```

If you installed the vCluster Platform UI, register both tenants:

```bash
kubectl apply -f host-cluster/5-vcluster-platform/tenants.yaml
python3 host-cluster/5-vcluster-platform/connect_tenant.py tenant-a
python3 host-cluster/5-vcluster-platform/connect_tenant.py tenant-b
```

### 7. Open it

| Address | What opens | Login |
|---|---|---|
| `http://tenant-a.localhost:8080/ask?q=Hello` | Tenant A's app | |
| `http://tenant-b.localhost:8080/ask?q=Hello` | Tenant B's app | |
| `http://grafana-tenant-a.localhost:8080` | Tenant A's Grafana | `admin` / `tenant-a-1234` |
| `http://grafana-tenant-b.localhost:8080` | Tenant B's Grafana | `admin` / `tenant-b-1234` |
| `http://grafana-platform.localhost:8080` | The platform team's Grafana | `admin` / `platform-1234` |

If a `.localhost` name does not open, add it to your `hosts` file with the address `127.0.0.1`.

## Repeat the noisy neighbour test

Tenant B alone:

```bash
kubectl --kubeconfig tenant-b-kubeconfig.yaml exec deploy/chat-app -- python /app/load_client.py 2 12
```

Start the noisy tenant in a second terminal, then run Tenant B:

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml exec deploy/chat-app -- python /app/load_client.py 40 32
kubectl --kubeconfig tenant-b-kubeconfig.yaml exec deploy/chat-app -- python /app/load_client.py 2 25
```

Set the limits and repeat the same two commands:

```bash
python3 host-cluster/3-ai-service/tenant_key.py limit tenant-a
python3 host-cluster/3-ai-service/tenant_key.py limit tenant-b
```

## What I learned

- Kubernetes isolation alone does not protect a shared model. Put the limits at the AI gateway.
- Install the GPU Operator and DCGM once, on the host cluster.
- Give every tenant its own dashboard, and trace every request with OpenTelemetry.

## Limits of this lab

- **The passwords and the master key are for a local lab only.** Change all of them before you use this anywhere else.
- The hostname only chooses the route. It is not a login, so a real app also needs its own login.
- The tenants share the same nodes and the same Linux kernel. Use separate nodes for tenants you do not trust.
- The test was run on kind, with other tenant names than in this repo. The EKS files have been checked, but not yet run on AWS.

## Clean up

```bash
kind delete cluster --name tenant-lab
rm tenant-a.key tenant-b.key tenant-a-kubeconfig.yaml tenant-b-kubeconfig.yaml
```
