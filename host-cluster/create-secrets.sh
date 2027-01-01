#!/usr/bin/env bash
# create-secrets.sh - the passwords of the platform team. They are not in Git, so we create them before Argo CD starts
set -euo pipefail
new() { kubectl create "$@" --dry-run=client -o yaml | kubectl apply -f -; }
for ns in ai-platform monitoring vcluster-platform; do new namespace $ns; done

new secret generic grafana-login -n monitoring --from-literal=admin-user=admin --from-literal=admin-password="$PLATFORM_PASSWORD"
new secret generic platform-admin -n vcluster-platform --from-literal=password="$PLATFORM_PASSWORD"

# the database keeps its first password, so this Secret is created only once
kubectl get secret litellm -n ai-platform >/dev/null 2>&1 || {
  DB=$(openssl rand -hex 12)
  new secret generic litellm -n ai-platform --from-literal=LITELLM_MASTER_KEY="$LITELLM_MASTER_KEY" \
    --from-literal=DB_PASSWORD="$DB" --from-literal=DATABASE_URL="postgresql://litellm:$DB@litellm-db:5432/litellm"
}
