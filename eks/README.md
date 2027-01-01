# The platform on AWS EKS
Follow the [step-by-step guide](../docs/step-by-step.md) and use the parts marked "On AWS EKS" or "only EKS". `host-cluster/` and `tenants/` stay the same. This folder has only what is different on AWS.

| Order | File | What it does |
|---|---|---|
| 1 | `env.sh` | Region, domain, random passwords and a separate kubeconfig. Load it in every terminal |
| 2 | `cluster.yaml` | EKS cluster with 2 normal nodes, and a GPU node group with 0 nodes |
| 3 | `storageclass.yaml` | Default disk type (EBS gp3) |
| 4 | `calico.yaml` | Enforces the network rules between the tenants |
| 5 | `certificate.yaml` | HTTPS certificate for `*.example.com` |
| 6 | `gateway-values.yaml` | The host gateway gets a Network Load Balancer |
| 7 | `dns.yaml` | Six names in Route 53 |
| 8 | `platform-values.yaml` | Address of the vCluster Platform UI |
| 9 | `port-forward.sh` | Brings LiteLLM and the tenants' Kubernetes APIs to your laptop |
| 10 | `gpu-operator-values.yaml`, `vllm-gpu.yaml` | Step 23: the real GPU and the real vLLM |

**Status (2027-01-01): checked, but not yet run on AWS.** The cluster costs money every hour, so always finish the clean-up step.
