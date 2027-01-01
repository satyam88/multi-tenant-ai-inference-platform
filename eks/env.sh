# env.sh - settings for the EKS lab. Run this in EVERY new terminal, from the project folder:
#   source eks/env.sh
export AWS_REGION=us-west-2 AWS_PAGER=""           # no pager: every answer is printed at once
export KUBECONFIG="$PWD/eks-kubeconfig.yaml"      # its own file, so no command can reach another cluster by mistake
export DOMAIN=$(sed -n 's/^ *DomainName: "\*\.\([^"]*\)".*/\1/p' eks/certificate.yaml | head -1)

# random passwords, made once and kept in *.key files (git ignores them)
[ -s platform.key ] || (umask 077; openssl rand -hex 12 > platform.key)
[ -s master.key ]   || (umask 077; echo "sk-$(openssl rand -hex 16)" > master.key)
export PLATFORM_PASSWORD=$(cat platform.key) LITELLM_MASTER_KEY=$(cat master.key)

echo "region: $AWS_REGION   domain: $DOMAIN   kubeconfig: $KUBECONFIG"
