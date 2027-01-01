# env.sh - settings for the lab. Run this in EVERY new terminal, from the project folder:   source env.sh
export DOMAIN=example.com                    # CHANGE: your domain in Route 53
export GITHUB_USER=your-github-name          # CHANGE: your GitHub name
export CLUSTER=tenant-lab-eks AWS_REGION=us-west-2 AWS_PAGER=""
export KUBECONFIG="$PWD/eks-kubeconfig.yaml" # its own file, so no command can reach another cluster by mistake

# random passwords, made once and kept in *.key files (git ignores them)
[ -s platform.key ] || (umask 077; openssl rand -hex 12 > platform.key)
[ -s master.key ]   || (umask 077; echo "sk-$(openssl rand -hex 16)" > master.key)
export PLATFORM_PASSWORD=$(cat platform.key) LITELLM_MASTER_KEY=$(cat master.key)
echo "cluster: $CLUSTER   domain: $DOMAIN   GitHub: $GITHUB_USER"
