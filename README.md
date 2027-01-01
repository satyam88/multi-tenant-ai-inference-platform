# Multi-Tenant AI Inference Platform

Two tenants share one LLM on Kubernetes. Each tenant has its own virtual cluster, its own key and its own limits, so a noisy tenant cannot slow down the other one.

It runs on a laptop with [kind](https://kind.sigs.k8s.io/) and **simulated GPUs**. It can also run on **AWS EKS**, with a real GPU as the last step.

**Start here: [step-by-step guide](docs/step-by-step.md)** for both the laptop and EKS.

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
| `eks` | Only what is different on AWS (steps marked "On AWS EKS" or "only EKS") |

## Run it

Follow the **[step-by-step guide](docs/step-by-step.md)**. It has 24 steps, and most setup steps end with a check.

| | Laptop | AWS EKS |
|---|---|---|
| Cost | Free | About 0.55 USD per hour, or 1.09 USD with the real GPU |
| You need | Docker with 10 GB of memory, kind, kubectl, Helm, Python 3, OpenSSL | AWS account, a domain in Route 53, eksctl, AWS CLI, kubectl, Helm, Python 3, OpenSSL |
| Steps | 1 to 22, without the ones marked "only EKS", then 24 | 1 to 24 |
| Status | Tested | Files and charts checked, **not run on AWS yet** |

## What I learned

- Kubernetes isolation alone does not protect a shared model. Put the limits at the AI gateway.
- Check what one tenant's failed request does to the others. LiteLLM pauses a model after some errors, so this lab sets `disable_cooldowns: true`.
- Install the GPU Operator and DCGM once, on the host cluster.
- Give every tenant its own dashboard, and trace every request with OpenTelemetry.

## Limits of this lab

- **The laptop passwords and master key are for a local lab only.** On EKS, `eks/env.sh` creates random ones.
- The hostname only chooses the route. It is not a login, so a real app also needs its own login.
- The tenants share the same nodes and the same Linux kernel. Use separate nodes for tenants you do not trust.
- The test was run on kind, with other tenant names than in this repo. The EKS files have been checked, but not yet run on AWS.
