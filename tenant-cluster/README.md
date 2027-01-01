# Tenant clusters - the deployment folder of the tenants

| Folder | What it has |
|---|---|
| `base/` | The same for every tenant: limits, network rules, gateway, monitoring and the chat app |
| `overlays/tenant-a`, `overlays/tenant-b` | Only what is different: names, ports and web addresses |

Each overlay has two parts, and Argo CD makes one application for each:

| Part | Where it runs | What it installs |
|---|---|---|
| `vcluster/` | Host cluster | The virtual cluster and the route to it |
| `inside/` | The tenant's virtual cluster | The tenant's own gateway, Prometheus, Grafana and chat app |

| Script | What it does |
|---|---|
| `connect.sh <tenant>` | Registers the virtual cluster in Argo CD and creates the tenant's secrets |
| `tenant_key.py` | Creates the tenant's key in LiteLLM, sets its limits and shows its spend |
| `connect_platform_ui.py <tenant>` | Shows the virtual cluster in the vCluster Platform UI (after `platform-ui.yaml`) |

`gpu-pods.yaml` is only for the GPU quota test.
