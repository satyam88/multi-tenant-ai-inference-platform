#!/usr/bin/env bash
# connect.sh <tenant> - connects a new virtual cluster to Argo CD and creates the tenant's secrets
set -euo pipefail
T=$1; K="kubectl --kubeconfig $T-kubeconfig.yaml"
new() { "$@" --dry-run=client -o yaml; }
part() { kubectl get secret "vc-$T" -n "$T" -o jsonpath="{.data.$1}"; }

# 1. the tenant's kubeconfig
(umask 077; part config | base64 -d > "$T-kubeconfig.yaml")

# 2. the tenant's secrets, inside the virtual cluster. They are not in Git
[ -s "$T-grafana.key" ] || (umask 077; openssl rand -hex 12 > "$T-grafana.key")
new $K create namespace monitoring | $K apply -f -
new $K create secret generic grafana-login -n monitoring --from-literal=admin-user=admin --from-literal=admin-password="$(cat "$T-grafana.key")" | $K apply -f -
[ -s "$T.key" ] || python3 tenant-cluster/tenant_key.py create "$T"
new $K create secret generic ai-key --from-literal=TENANT="$T" --from-literal=API_KEY="$(cat "$T.key")" | $K apply -f -

# 3. register the virtual cluster in Argo CD. The label "type: tenant" starts the tenant's applications
kubectl apply -f - <<Y
apiVersion: v1
kind: Secret
metadata:
  name: cluster-$T
  namespace: argocd
  labels: { argocd.argoproj.io/secret-type: cluster, type: tenant }
stringData:
  name: $T
  server: https://$T.$T                     # a name that is in the certificate of the virtual cluster
  config: |
    { "tlsClientConfig": { "caData": "$(part 'certificate-authority')", "certData": "$(part 'client-certificate')", "keyData": "$(part 'client-key')" } }
Y
