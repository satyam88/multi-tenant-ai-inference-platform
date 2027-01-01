# Host cluster - the deployment folder of the platform team
Argo CD installs everything in `base/`, in this order. An application starts only when the one before it is healthy.

| Order | Folder in `base/` | What it installs |
|---|---|---|
| 0 | `gateway-api`, `gpu-operator` | Gateway API types, simulated GPU Operator and DCGM exporter |
| 1 | `gateway` | The host gateway (Traefik) |
| 2 | `monitoring` | Prometheus, Grafana, Tempo, OpenTelemetry Collector and two dashboards |
| 3 | `ai-service` | vLLM, LiteLLM, Postgres and the network rules |
| 4 | `vcluster-platform`, `routes` | The web UI for the tenant clusters, and the web addresses |
| 5 | `apps/tenants.yaml` | The virtual clusters and the tenants' apps, from `tenant-cluster/` |

`base/apps` has one Argo CD application for each folder. The overlays change only what is different:

| Overlay | What is different |
|---|---|
| `laptop` | Nothing |
| `eks` | The address of the vCluster Platform UI |
| `eks-gpu` | The `eks` overlay, with the real NVIDIA GPU Operator and the real vLLM |

`create-secrets.sh` makes the passwords, which are not in Git. `real-gpu-examples/` has the MIG and time-slicing settings for a real GPU node.
