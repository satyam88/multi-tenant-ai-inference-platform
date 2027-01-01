# Self-Managed Multi-Tenant AI Inference Platform on AWS EKS

Two tenants share one LLM on Kubernetes. Each tenant has its own virtual cluster, its own key and its own limits, so a noisy tenant cannot slow down the other one. **Argo CD** installs everything from this repository, with **Kustomize** folders for the host cluster and for the tenant clusters.

**Self-managed** means that we run the model, the AI gateway and the tenant clusters ourselves, instead of using a service such as Amazon Bedrock. AWS still manages the EKS control plane.

Everything runs on **AWS EKS**. The GPUs are **simulated** first, which saves money, and the last step uses a real NVIDIA T4.

**Start here: [step-by-step guide](docs/step-by-step.md).** It starts with the tools on your laptop, then the EKS cluster and its add-ons, and ends with the clean-up. You build the project from an empty folder.

![Architecture](docs/architecture.png)

## How it is installed

![GitOps](docs/gitops.png)

1. You create the EKS cluster with its add-ons, Argo CD and the passwords.
2. You apply one file, `argocd/root.yaml`.
3. Argo CD installs the host cluster from `host-cluster/`, one tool after the other.
4. An ApplicationSet creates one virtual cluster for each folder in `tenant-cluster/overlays/`.
5. `connect.sh` registers a tenant in Argo CD, and Argo CD installs the tenant's own gateway, monitoring and app inside it.

After that, a change is a commit. Argo CD also undoes changes that somebody makes by hand.

## EKS add-ons

| Tool | What it does | How it is installed |
|---|---|---|
| vpc-cni, coredns, kube-proxy | Pod addresses, names and Service traffic | EKS add-on, in `eks/cluster.yaml` |
| eks-pod-identity-agent | Gives pods their own AWS permissions | EKS add-on, in `eks/cluster.yaml` |
| aws-ebs-csi-driver | Creates EBS disks for the pods | EKS add-on, in `eks/cluster.yaml` |
| metrics-server | CPU and memory numbers | EKS add-on, in `eks/cluster.yaml` |
| Calico | Enforces the network rules between the tenants | kubectl, with `eks/calico.yaml` |
| AWS Load Balancer Controller | Creates the AWS load balancer | Helm |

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
| Typical wait | 0.41 s | **9.21 s** | **0.51 s** |
| Worst wait | 0.71 s | 9.54 s | 0.97 s |
| Tenant A requests blocked (429) | - | 0 | 1,841 |

Limits for each tenant: 4 requests at a time, 20,000 tokens per minute, 200 tokens per answer and 5 USD per 30 days.

> These numbers come from a local test cluster with simulated GPUs and a simulated vLLM. They show the behaviour, not real GPU speed.

## What is inside

| Folder | What it has |
|---|---|
| `argocd` | Settings of Argo CD and the root application |
| [`host-cluster/base`](host-cluster) | One folder for each tool of the platform team, and `apps` with the Argo CD applications |
| `host-cluster/overlays` | `real-gpu`: only what changes with a real GPU |
| [`tenant-cluster/base`](tenant-cluster) | The same for every tenant: limits, network rules, gateway, monitoring and app |
| `tenant-cluster/overlays` | `tenant-a` and `tenant-b`: names, ports and addresses |
| [`eks`](eks) | The cluster and its add-ons, disks, network rules, certificate, load balancer, DNS |

## Run it

Follow the **[step-by-step guide](docs/step-by-step.md)**. It has 37 short steps, and most of them end with a check.

| | |
|---|---|
| You need | AWS account, a domain in Route 53, a GitHub account, and a Mac, Linux or Windows (WSL) laptop |
| Cost | About 0.55 USD per hour, or 1.09 USD with the real GPU |
| Status | The platform was tested on a local Kubernetes cluster. The AWS files were checked, but **not run on AWS yet** |

In the files, `example.com` and `your-github-name` are placeholders. `push.sh` replaces them with the values from `env.sh`.

## What I learned

- In Argo CD, use server-side apply only for the large resource types (CRDs). For whole applications it made the comparison so heavy that the small virtual clusters restarted.
- Kubernetes isolation alone does not protect a shared model. Put the limits at the AI gateway.
- Check what one tenant's failed request does to the others. LiteLLM pauses a model after some errors, so this lab sets `disable_cooldowns: true`.
- Install the GPU Operator and DCGM once, on the host cluster.
- Give every tenant its own dashboard, and trace every request with OpenTelemetry.

## Limits of this lab

- Passwords are random and are created by scripts. They are not in Git. In production, use a tool such as External Secrets.
- The hostname only chooses the route. It is not a login, so a real app also needs its own login.
- The tenants share the same nodes and the same Linux kernel. Use separate nodes for tenants you do not trust.
- The EKS files have been checked, but not yet run on AWS.
