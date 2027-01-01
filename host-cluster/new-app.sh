#!/usr/bin/env bash
# new-app.sh <name> <order> <namespace> - writes the Argo CD Application for the folder host-cluster/base/<name>
set -euo pipefail
cd "$(dirname "$0")/base/apps"
cat > "$1.yaml" <<Y
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: $1
  namespace: argocd
  annotations:
    argocd.argoproj.io/sync-wave: "$2"                       # a lower number is installed first
    argocd.argoproj.io/manifest-generate-paths: /host-cluster    # only changes in this folder matter
spec:
  project: platform
  source:
    repoURL: https://github.com/$GITHUB_USER/multi-tenant-ai-inference-platform.git
    targetRevision: main
    path: host-cluster/base/$1
  destination: { name: in-cluster, namespace: $3 }
  syncPolicy:
    automated: { prune: true, selfHeal: true }              # Git always wins
    syncOptions: [CreateNamespace=true, SkipDryRunOnMissingResource=true]
    retry: { limit: 10, refresh: true, backoff: { duration: 15s, factor: 1, maxDuration: 3m } }
Y
grep -q -- "- $1.yaml" kustomization.yaml || echo "  - $1.yaml" >> kustomization.yaml
echo "wrote host-cluster/base/apps/$1.yaml"
