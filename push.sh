#!/usr/bin/env bash
# push.sh "<message>" - writes your domain and GitHub name into the files, and sends everything to GitHub
set -euo pipefail
grep -rlE 'example\.com|your-github-name' argocd host-cluster tenant-cluster |
  xargs perl -pi -e "s/example\.com/$DOMAIN/g; s/your-github-name/$GITHUB_USER/g" || true
git add -A
git commit -m "$1"
git push
