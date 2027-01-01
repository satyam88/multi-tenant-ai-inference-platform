# Host cluster - the deployment folder of the platform team
Argo CD installs everything in `base/`, in this order. An application starts only when the one before it is healthy.

| Order | Folder in `base/` | What it installs |
|---|---|---|
| 0 | `gateway-api`, `gpu-operator` | Gateway API types, simulated GPU Operator and DCGM exporter |
| 1 | `gateway` | The host gateway (Traefik) |
| 2 | `monitoring` | Prometheus, Grafana, Tempo, OpenTelemetry Collector and two dashboards |
| 3 | `ai-service` | vLLM, LiteLLM, Postgres and the network rules |
| 4 | `vcluster-platform` | The web UI for the tenant clusters |
| 5 | `apps/tenants.yaml` | The virtual clusters and the tenants' apps, from `tenant-cluster/` |

Each folder with a web page has its own `route.yaml`. `base/apps` has one Argo CD application for each folder, and `new-app.sh` writes them.

The overlay `real-gpu` changes only what is different with a real GPU: the real NVIDIA GPU Operator and the real vLLM.

`create-secrets.sh` makes the passwords, which are not in Git. `real-gpu-examples/` has example settings for MIG and time-slicing.
