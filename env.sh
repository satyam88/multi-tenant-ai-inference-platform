# env.sh - settings for the lab. Run this in EVERY new terminal, from the root of the project:
#   source env.sh laptop       or       source env.sh eks
case "$1" in
  laptop) export KUBECONFIG="$PWD/laptop-kubeconfig.yaml" WEB=http DOMAIN=localhost:8080 ;;
  eks)    export KUBECONFIG="$PWD/eks-kubeconfig.yaml" WEB=https AWS_REGION=us-west-2 AWS_PAGER=""
          export DOMAIN=$(sed -n 's/^ *DomainName: "\*\.\([^"]*\)".*/\1/p' eks/certificate.yaml) ;;
  *)      echo "use: source env.sh laptop   or   source env.sh eks" ;;
esac
# each place has its own kubeconfig file, so no command can reach another cluster by mistake

# random passwords, made once and kept in *.key files (git ignores them)
[ -s platform.key ] || (umask 077; openssl rand -hex 12 > platform.key)
[ -s master.key ]   || (umask 077; echo "sk-$(openssl rand -hex 16)" > master.key)
export PLATFORM_PASSWORD=$(cat platform.key) LITELLM_MASTER_KEY=$(cat master.key)
echo "web: $WEB://...$DOMAIN   kubeconfig: $KUBECONFIG"
