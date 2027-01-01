# Tenant B - deploy in this order
| Order | File | Where | What it installs |
|---|---|---|---|
| 1 | `vcluster.yaml`, `host-route.yaml` | Host cluster | The virtual cluster (with its own CoreDNS), its limits, and its addresses |
| 2 | `gateway-values.yaml` | Virtual cluster | Tenant B's own gateway (Gateway API CRDs first) |
| 3 | `monitoring-values.yaml` | Virtual cluster | Tenant B's own Prometheus and Grafana |
| 4 | `app.yaml`, `app.py`, `load_client.py` | Virtual cluster | The chat app |
| 5 | `monitor.yaml`, `dashboard.yaml`, `routes.yaml` | Virtual cluster | Metrics, dashboard and routes |
| - | `gpu-pods.yaml` | Virtual cluster | Only for the GPU quota test |
