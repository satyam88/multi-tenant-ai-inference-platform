#!/usr/bin/env bash
# port-forward.sh - brings three private ports of the cluster to your laptop. Stop with Ctrl+C.
#   4000 = LiteLLM (platform admin)   8443 = Tenant A's Kubernetes API   8444 = Tenant B's Kubernetes API
trap 'kill 0' EXIT
forward() { while true; do kubectl port-forward -n "$1" "svc/$2" "$3" 2>/dev/null; sleep 1; done; }     # reconnects after a restart
forward ai-platform litellm 4000:4000 &
forward tenant-a tenant-a 8443:443 &
forward tenant-b tenant-b 8444:443 &
wait
