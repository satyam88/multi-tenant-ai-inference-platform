# The EKS cluster and its add-ons
Follow the [step-by-step guide](../docs/step-by-step.md). This folder creates the cluster and what AWS needs around the platform.

| Order | File | What it does |
|---|---|---|
| 1 | `cluster.yaml` | EKS cluster with six EKS add-ons, 2 normal nodes, and a GPU node group with 0 nodes |
| 2 | `storageclass.yaml` | Default disk type (EBS gp3) |
| 3 | `calico.yaml` | Enforces the network rules between the tenants |
| 4 | `certificate.yaml` | HTTPS certificate for all names of your domain |
| 5 | `load-balancer.yaml` | A Network Load Balancer in front of the host gateway |
| 6 | `dns.yaml` | Seven names in Route 53 |
| 7 | `port-forward.sh` | Brings LiteLLM and the tenants' Kubernetes APIs to your laptop |

The settings are in `env.sh` in the root of the project. The real GPU is in `host-cluster/overlays/real-gpu`.

**Status (2027-01-01): checked, but not yet run on AWS.** The cluster costs money every hour, so always finish the clean-up step.
