# Host cluster - deploy in this order
| Order | Folder or file | What it installs |
|---|---|---|
| 0 | `kind.yaml` | The cluster (CoreDNS comes with it) |
| 1 | `1-gpu/` | Simulated GPU Operator and DCGM exporter. `real-gpu/` has the MIG and time-slicing settings for a real GPU node |
| 2 | `2-gateway/` | Gateway API and the host gateway (Traefik) |
| 3 | `3-ai-service/` | vLLM, LiteLLM, Postgres, network rules, `tenant_key.py` |
| 4 | `4-monitoring/` | The platform team's Prometheus and Grafana, with two dashboards: all tenants, and GPUs and model. OpenTelemetry Collector and Tempo for the traces |
| 5 | `5-vcluster-platform/` | vCluster Platform UI. `tenants.yaml` and `connect_tenant.py` register the tenants, after the tenants are installed |
