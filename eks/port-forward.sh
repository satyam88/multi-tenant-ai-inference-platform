#!/usr/bin/env bash
# port-forward.sh - on kind these ports were open on the laptop; on EKS we bring them there. Stop with Ctrl+C.
#   4000 = LiteLLM (platform admin)   8443 = Tenant A's Kubernetes API   8444 = Tenant B's Kubernetes API
trap 'kill 0' EXIT
forward() { while true; do kubectl port-forward -n "$1" "svc/$2" "$3" 2>/dev/null; sleep 2; done; }     # reconnects after a restart
forward ai-platform litellm 4000:4000 &
forward tenant-a tenant-a 8443:443 &
forward tenant-b tenant-b 8444:443 &
wait
