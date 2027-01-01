# Multi-Tenant AI Inference Platform

Two tenants share one LLM on Kubernetes. Each tenant has its own virtual cluster, its own key and its own limits, so a noisy tenant cannot slow down the other one. **Argo CD** installs everything from this repository, with **Kustomize** folders for the host cluster and for the tenant clusters.

It runs on a laptop with [kind](https://kind.sigs.k8s.io/) and **simulated GPUs**. It can also run on **AWS EKS**, with a real GPU as the last step.

**Start here: [step-by-step guide](docs/step-by-step.md)** for both the laptop and EKS.

![Architecture](docs/architecture.png)

On the laptop there is no cloud load balancer: kind sends port 8080 to the host gateway.

## How it is installed

![GitOps](docs/gitops.png)

1. You create the cluster, Argo CD and the passwords.
2. You apply one file, `argocd/root-laptop.yaml` or `argocd/root-eks.yaml`.
3. Argo CD installs the host cluster from `host-cluster/`, one tool after the other.
4. An ApplicationSet creates one virtual cluster for each folder in `tenant-cluster/overlays/`.
5. `connect.sh` registers a tenant in Argo CD, and Argo CD installs the tenant's own gateway, monitoring and app inside it.

After that, a change is a commit. Argo CD also undoes changes that somebody makes by hand.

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

> These numbers come from a laptop with simulated GPUs and a simulated vLLM. They show the behaviour, not real GPU speed.

## What is inside

| Folder | What it has |
|---|---|
| `argocd` | Settings of Argo CD and the root application |
| [`host-cluster/base`](host-cluster) | One folder for each tool of the platform team, and `apps` with the Argo CD applications |
| `host-cluster/overlays` | `laptop`, `eks` and `eks-gpu`: only what is different |
| [`tenant-cluster/base`](tenant-cluster) | The same for every tenant: limits, network rules, gateway, monitoring and app |
| `tenant-cluster/overlays` | `tenant-a` and `tenant-b`: names, ports and addresses |
| [`eks`](eks) | What AWS needs around the cluster: disks, network rules, certificate, load balancer, DNS |

## Run it

Follow the **[step-by-step guide](docs/step-by-step.md)**. It has 22 steps, and most of them end with a check. **Fork this repository first**, because Argo CD reads the files from your own copy.

| | Laptop | AWS EKS |
|---|---|---|
| Cost | Free | About 0.55 USD per hour, or 1.09 USD with the real GPU |
| You need | Docker with 12 GB of memory, Git, kind, kubectl, Helm, Python 3, OpenSSL | AWS account, a domain in Route 53, Git, eksctl, AWS CLI, kubectl, Helm, Python 3, OpenSSL |
| Steps | 1 to 20, without the ones marked "only EKS", then 22 | 1 to 22 |
| Status | Tested | Files checked, **not run on AWS yet** |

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
