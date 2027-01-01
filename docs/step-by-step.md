# Self-Managed Multi-Tenant AI Inference Platform on AWS EKS: step by step

From an empty laptop to the clean-up. You write the files yourself, one step at a time. Click a file name to see its content. The idea and the architecture are in the [README](../README.md).

## 1. The plan: what we create on AWS

Everything runs on **AWS EKS**. We start with an empty laptop and an empty folder, and we write every file ourselves:

| Section | What we do | Result |
|---|---|---|
| 2 | Prepare the laptop | The tools are installed and connected to AWS |
| 3 | Create the EKS cluster and its add-ons | An empty cluster with disks, network rules, a load balancer controller and a certificate |
| 4 | Set up Git and Argo CD | Argo CD reads our GitHub repository |
| 5 | Build the host cluster | Gateway, GPUs, monitoring, model and AI gateway |
| 6 | Build the tenant clusters | Two virtual clusters with their own tools |
| 7 to 10 | Use it and test it | GitOps, isolation, limits, dashboards, traces, a real GPU |
| 11 | Delete everything | No more cost |

![Users connect over HTTPS to a load balancer with an ACM certificate. Route 53 points the names to the load balancer. It sends the traffic to the EKS cluster: host gateway, two tenant vClusters and LiteLLM on two normal nodes, and vLLM on a GPU node](eks.png)

*The platform on AWS. The GPU node comes only in Step 36. Until then, the GPUs are simulated on a normal node*

### What are the EKS add-ons?

**In simple words:** a new EKS cluster is an empty building with a manager. The add-ons are the water, the electricity and the door locks. AWS looks after some of them (**EKS add-ons**). We install the others ourselves:

| Tool | What it does | How we install it |
|---|---|---|
| **vpc-cni** | Gives every pod an IP address in the VPC | EKS add-on, Step 4 |
| **coredns** | Turns Service names into addresses | EKS add-on, Step 4 |
| **kube-proxy** | Sends Service traffic to the right pod | EKS add-on, Step 4 |
| **eks-pod-identity-agent** | Gives a pod its own AWS permissions, without access keys | EKS add-on, Step 4 |
| **aws-ebs-csi-driver** | Creates EBS disks for the pods | EKS add-on, Step 4 |
| **metrics-server** | CPU and memory numbers for `kubectl top` | EKS add-on, Step 4 |
| **gp3 StorageClass** | The default disk type | kubectl, Step 6 |
| **Calico** | Enforces the network rules between the tenants | kubectl, Step 7 |
| **AWS Load Balancer Controller** | Creates the AWS load balancer | Helm, Step 8 |

### What does it cost?

Prices for Oregon (us-west-2), December 2026, without tax and data transfer:

|  | Per hour | For 4 hours (rounded) |
|---|---|---|
| EKS control plane | 0.100 USD | 0.40 USD |
| 2 nodes, m6i.xlarge | 0.384 USD | 1.54 USD |
| Load balancer, IP addresses, disks | 0.061 USD | 0.24 USD |
| **Total with simulated GPUs** | **0.545 USD** | **2.18 USD** |
| GPU node, g4dn.xlarge, with its disk and IP address | 0.542 USD | 2.17 USD |
| **Total with the real GPU** | **1.087 USD** | **4.35 USD** |

**The cost starts in Step 4 and stops only when you finish Step 37.** If you forget it for one day, it costs about 13 USD, or 26 USD with the GPU node.

- To save money, you can write the files of sections 4 to 6 before you create the cluster.
- Do the lab in one go. If you stop for the day, do Step 37 and start again later. Your files stay on your laptop and on GitHub.

> **Status:** the platform and both tenants were tested on a local Kubernetes cluster. The AWS files and commands were checked, but **not yet run on AWS**. The sample outputs come from the local test.

## 2. Prepare your laptop

### Step 1: Install the tools

| Tool | Why we need it |
|---|---|
| **AWS CLI** | Talks to AWS |
| **eksctl** | Creates the EKS cluster |
| **kubectl** | Talks to Kubernetes |
| **Helm** | Installs Argo CD and the load balancer controller |
| **Git** and **GitHub CLI** (`gh`) | Send our files to GitHub |
| **Python 3**, **OpenSSL** | Small scripts and random passwords |
| **VS Code** | To write the files. Any editor is fine |

**On a Mac**

With Homebrew (`https://brew.sh`):

```bash
brew install awscli eksctl kubectl helm git gh python openssl
brew install --cask visual-studio-code
```

**On Windows**

Install **VS Code** from `https://code.visualstudio.com`. Then open PowerShell as administrator, install Ubuntu, and restart the computer:

```bash
wsl --install -d Ubuntu
```

From now on, use the **Ubuntu** terminal for all commands, and do the next part too.

**On Ubuntu, also inside Windows**

```bash
sudo apt-get update && sudo apt-get install -y git gh curl unzip python3 openssl perl
curl -fsSL https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip -o aws.zip && unzip -q aws.zip && sudo ./aws/install
curl -fsSL https://github.com/eksctl-io/eksctl/releases/latest/download/eksctl_Linux_amd64.tar.gz | sudo tar xz -C /usr/local/bin
curl -fsSLO https://dl.k8s.io/release/$(curl -fsSL https://dl.k8s.io/release/stable-1.36.txt)/bin/linux/amd64/kubectl && sudo install kubectl /usr/local/bin/
curl -fsSL https://raw.githubusercontent.com/helm/helm/main/scripts/get-helm-4 | bash
```

**Check all of them**

```bash
aws --version
eksctl version
kubectl version --client
helm version --short
git --version
gh --version
python3 --version
```

**Check:** every command prints a version. Use eksctl **0.234** or newer.

### Step 2: Connect to AWS

Use an **IAM user**, not the root user. For this lab the user needs the policy **AdministratorAccess**, because eksctl creates networks, roles and servers. In the AWS console open **IAM**, **Users**, your user, **Security credentials**, and create an **access key** for the command line. Then:

```bash
aws configure
aws sts get-caller-identity
```

**Check:** type the key, the secret, region `us-west-2` and output `json`. The second command shows your account number and your user.

> Never share the access key and never put it in Git. Delete it in IAM when you do not need it any more.

**Is your account allowed to start the servers?** New accounts often have a limit of 0 for GPUs:

```bash
aws service-quotas get-service-quota --region us-west-2 --service-code ec2 --quota-code L-1216C47A --query Quota.Value
aws service-quotas get-service-quota --region us-west-2 --service-code ec2 --quota-code L-DB2E81BA --query Quota.Value
```

**Check:** the first number (normal servers) is at least **8**. The second (GPU servers) is at least **4**, but only for Step 36. To ask for more, open **Service Quotas** in the console. It can take some days.

**Do you have a domain?** The lab needs one in **Route 53**:

```bash
aws route53 list-hosted-zones --query 'HostedZones[].Name' --output text
```

**Check:** you see your domain with a dot at the end. If the list is empty, register a domain in Route 53 first. A cheap one costs a few USD per year.

### Step 3: Create the project folder

```bash
mkdir multi-tenant-ai-inference-platform && cd multi-tenant-ai-inference-platform
git init -b main
mkdir -p eks argocd host-cluster/overlays/real-gpu/{gpu-operator,ai-service} tenant-cluster/base/app tenant-cluster/overlays/tenant-a/{vcluster,inside}
mkdir -p host-cluster/base/{apps,gateway-api,gateway,gpu-operator,monitoring,ai-service,vcluster-platform}
code .
```

The last command opens the folder in VS Code. If it says `command not found`, open VS Code and choose **File**, **Open Folder**. Keep the terminal in this folder for the whole lab.

**Copy each file from this document** and save it with the name above it. Keep the spaces at the start of the lines, because YAML needs them.

The first file tells Git what it must **never** send to GitHub:

Create [`.gitignore`](../.gitignore):

<details><summary><code>.gitignore</code></summary>

```text
*.key
*-kubeconfig.yaml
.DS_Store
__pycache__/
charts/
```

</details>

The second file has all settings. **Write your own domain and GitHub name** in it. If you have no GitHub account, create one now at `https://github.com`:

Create [`env.sh`](../env.sh):

<details><summary><code>env.sh</code></summary>

```bash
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
```

</details>

```bash
source env.sh
```

**Check:** you see your domain and your GitHub name. Run `source env.sh` again in **every new terminal**.

> In all other files, leave `example.com` and `your-github-name` as they are. The script `push.sh` from Step 10 replaces them for you.

## 3. Create the EKS cluster and its add-ons

### Step 4: Create the cluster with its EKS add-ons

**eksctl** reads one file and creates everything: the network (VPC), the IAM roles, the control plane, the servers (nodes) and the six EKS add-ons:

Create [`eks/cluster.yaml`](../eks/cluster.yaml):

<details><summary><code>eks/cluster.yaml</code></summary>

```yaml
# cluster.yaml - the host cluster on AWS EKS (this costs money every hour)
apiVersion: eksctl.io/v1alpha5
kind: ClusterConfig
metadata:
  name: tenant-lab-eks
  region: us-west-2
  version: "1.36"                            # the version vCluster 0.38 is tested on

availabilityZones: [us-west-2a, us-west-2b]
vpc:
  nat: { gateway: Disable }                  # lab only: no NAT gateway, so the nodes use public subnets

iam:
  podIdentityAssociations:                   # lets the load balancer controller call AWS
    - namespace: kube-system
      serviceAccountName: aws-load-balancer-controller
      createServiceAccount: true
      wellKnownPolicies: { awsLoadBalancerController: true }

addons:
  - name: vpc-cni                            # gives every pod an address in the VPC
    configurationValues: '{"env": {"ANNOTATE_POD_IP": "true"}}'      # Calico reads the pod address from here
  - name: coredns                            # turns Service names into addresses
  - name: kube-proxy                         # sends Service traffic to the right pod
  - name: eks-pod-identity-agent             # gives pods their own AWS permissions, without access keys
  - name: aws-ebs-csi-driver                 # disks for Prometheus, Grafana, Postgres and the vClusters
    useDefaultPodIdentityAssociations: true
  - name: metrics-server                     # CPU and memory numbers for "kubectl top"

managedNodeGroups:
  - name: main
    instanceType: m6i.xlarge
    desiredCapacity: 2
    minSize: 2
    maxSize: 2
    availabilityZones: [us-west-2a]          # one zone: an EBS disk cannot move to another zone
    volumeSize: 50
  - name: gpu                                # starts with 0 nodes: no GPU cost until you scale it to 1
    instanceType: g4dn.xlarge                # 1 x NVIDIA T4, 16 GB
    desiredCapacity: 0
    minSize: 0
    maxSize: 1
    volumeSize: 100                          # the vLLM image and the model are large
    taints:
      - { key: nvidia.com/gpu, value: "true", effect: NoSchedule }     # only GPU pods run here
```

</details>

- `version`: the Kubernetes version. 1.36 has standard support until August 2027
- `nat: Disable`: saves the cost of a NAT gateway. In production use private subnets and a NAT gateway
- `podIdentityAssociations`: gives the load balancer controller of Step 8 the right to call AWS
- `addons`: the six add-ons that AWS looks after. eksctl picks the right version for this cluster
- `ANNOTATE_POD_IP`: a setting of vpc-cni that Calico needs in Step 7
- `managedNodeGroups`: two normal nodes now, and a GPU group with 0 nodes for Step 36

**The cost starts with this command.** It takes about 20 minutes:

```bash
eksctl create cluster -f eks/cluster.yaml --install-nvidia-plugin=false
kubectl get nodes
```

**Check:** two nodes are `Ready`. eksctl wrote the login for kubectl to `eks-kubeconfig.yaml`.

> `--install-nvidia-plugin=false`: the GPU Operator does this job later. If the command fails, open **CloudFormation** in the AWS console. The first red line shows the reason.

### Step 5: Check the EKS add-ons

```bash
eksctl get addon --cluster $CLUSTER
kubectl get pods -n kube-system
kubectl top nodes
```

**Check:** six add-ons are `ACTIVE`, all pods are `Running`, and the last command shows CPU and memory. It needs a minute after the start.

**This is how you work with an add-on later.** See the versions that fit your cluster, or change `eks/cluster.yaml` and update the add-ons:

```bash
eksctl utils describe-addon-versions --kubernetes-version 1.36 --name metrics-server
eksctl update addon -f eks/cluster.yaml
```

### Step 6: Add a default disk type

The EBS driver can create disks, but EKS has **no default disk type**. Without it, every pod that needs a disk stays `Pending`:

Create [`eks/storageclass.yaml`](../eks/storageclass.yaml):

<details><summary><code>eks/storageclass.yaml</code></summary>

```yaml
# storageclass.yaml - EKS has no default disk type, so we create one
apiVersion: storage.k8s.io/v1
kind: StorageClass
metadata:
  name: gp3
  annotations:
    storageclass.kubernetes.io/is-default-class: "true"
provisioner: ebs.csi.aws.com
volumeBindingMode: WaitForFirstConsumer
reclaimPolicy: Delete                        # deleting the claim deletes the EBS disk
parameters:
  type: gp3
  encrypted: "true"
```

</details>

```bash
kubectl apply -f eks/storageclass.yaml
kubectl get storageclass
```

**Check:** `gp3 (default)` is in the list.

### Step 7: Turn on the network rules

A NetworkPolicy does **nothing** until something enforces it. **Calico** does that. Without it, Tenant A could reach Tenant B:

Create [`eks/calico.yaml`](../eks/calico.yaml):

<details><summary><code>eks/calico.yaml</code></summary>

```yaml
# calico.yaml - Calico enforces the NetworkPolicies; the AWS VPC CNI still does the networking
# Why not the network policies of the VPC CNI? They need the same port on the Service and the container.
# vCluster uses 443 on the Service and 8443 on the container.
apiVersion: operator.tigera.io/v1
kind: Installation
metadata:
  name: default
spec:
  kubernetesProvider: EKS
  cni:
    type: AmazonVPC
  calicoNetwork:
    bgp: Disabled
---
# the VPC CNI writes each pod's address on the pod, so it needs the right to patch pods
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRole
metadata:
  name: aws-node-annotate-pods
rules:
  - apiGroups: [""]
    resources: [pods]
    verbs: [patch]
---
apiVersion: rbac.authorization.k8s.io/v1
kind: ClusterRoleBinding
metadata:
  name: aws-node-annotate-pods
roleRef: { apiGroup: rbac.authorization.k8s.io, kind: ClusterRole, name: aws-node-annotate-pods }
subjects:
  - { kind: ServiceAccount, name: aws-node, namespace: kube-system }
```

</details>

```bash
kubectl create -f https://raw.githubusercontent.com/projectcalico/calico/v3.33.1/manifests/v3_projectcalico_org.yaml
kubectl create -f https://raw.githubusercontent.com/projectcalico/calico/v3.33.1/manifests/tigera-operator.yaml
kubectl wait --for=condition=Established crd/installations.operator.tigera.io --timeout=2m
kubectl apply -f eks/calico.yaml
kubectl get tigerastatus
```

**Check:** after a few minutes, `calico` shows `True` under `AVAILABLE`. Repeat the last command until it does.

### Step 8: Install the AWS Load Balancer Controller

It watches the cluster. When we ask for a load balancer in Step 15, it creates one in AWS. Its permissions are already there, from `eks/cluster.yaml`:

```bash
VPC=$(aws eks describe-cluster --name $CLUSTER --query cluster.resourcesVpcConfig.vpcId --output text)
helm upgrade -i aws-load-balancer-controller aws-load-balancer-controller --repo https://aws.github.io/eks-charts --version 3.8.0 -n kube-system --set clusterName=$CLUSTER --set region=$AWS_REGION --set vpcId=$VPC --set serviceAccount.create=false --set serviceAccount.name=aws-load-balancer-controller
kubectl rollout status deployment/aws-load-balancer-controller -n kube-system
```

**Check:** the last line says `successfully rolled out`.

### Step 9: Create the HTTPS certificate

One free certificate covers all our addresses. CloudFormation also adds the proof record to Route 53:

Create [`eks/certificate.yaml`](../eks/certificate.yaml):

<details><summary><code>eks/certificate.yaml</code></summary>

```yaml
# certificate.yaml - CloudFormation: one free HTTPS certificate for every address
AWSTemplateFormatVersion: "2010-09-09"
Parameters:
  Domain: { Type: String }
  HostedZoneId: { Type: "AWS::Route53::HostedZone::Id" }
Resources:
  Certificate:
    Type: AWS::CertificateManager::Certificate
    Properties:
      DomainName: !Sub "*.${Domain}"         # covers tenant-a. and grafana-tenant-a. but not grafana.tenant-a.
      ValidationMethod: DNS
      DomainValidationOptions:               # the proof record is added to Route 53 for us
        - DomainName: !Sub "*.${Domain}"
          HostedZoneId: !Ref HostedZoneId
Outputs:
  Arn: { Value: !Ref Certificate }
```

</details>

```bash
ZONE=$(aws route53 list-hosted-zones-by-name --dns-name $DOMAIN --query "HostedZones[?Name=='$DOMAIN.']|[0].Id" --output text | cut -d/ -f3)
echo $ZONE
```

**Check:** you see an ID that starts with `Z`. If you see **None**, this account does not have the domain. Stop here.

```bash
aws cloudformation deploy --stack-name tenant-lab-cert --template-file eks/certificate.yaml --parameter-overrides Domain=$DOMAIN HostedZoneId=$ZONE
CERT=$(aws cloudformation describe-stacks --stack-name tenant-lab-cert --query 'Stacks[0].Outputs[0].OutputValue' --output text)
echo $CERT
```

**Check:** you see an address that starts with `arn:aws:acm`. **The cluster and its add-ons are ready.**

## 4. Set up Git and Argo CD

### Step 10: Create your GitHub repository

Argo CD installs what it finds in Git. This script puts your domain and GitHub name into the files, and sends them to GitHub. We use it after every step:

Create [`push.sh`](../push.sh):

<details><summary><code>push.sh</code></summary>

```bash
#!/usr/bin/env bash
# push.sh "<message>" - writes your domain and GitHub name into the files, and sends everything to GitHub
set -euo pipefail
grep -rlE 'example\.com|your-github-name' argocd host-cluster tenant-cluster |
  xargs perl -pi -e "s/example\.com/$DOMAIN/g; s/your-github-name/$GITHUB_USER/g" || true
git add -A
git commit -m "$1"
git push
```

</details>

```bash
chmod +x push.sh
```

Argo CD needs two files. First its own settings:

Create [`argocd/values.yaml`](../argocd/values.yaml):

<details><summary><code>argocd/values.yaml</code></summary>

```yaml
# values.yaml - Argo CD on the host cluster
dex: { enabled: false }                      # no single sign-on in this lab
notifications: { enabled: false }
configs:
  params:
    server.insecure: true                    # HTTPS ends at the AWS load balancer
    controller.operation.processors: "2"     # a few at a time, so the small virtual clusters stay responsive
    controller.status.processors: "4"
    controller.kubectl.parallelism.limit: "4"
    reposerver.parallelism.limit: "1"        # one Kustomize build at a time, or two builds download the same chart and clash
  cm:
    kustomize.buildOptions: --enable-helm --load-restrictor LoadRestrictionsNone      # Kustomize may use Helm charts and the base folders
    timeout.reconciliation: 60s              # look for changes in Git every minute
    timeout.reconciliation.jitter: 0s        # without an extra random wait
    resource.customizations.health.argoproj.io_Application: |      # wait until an application is healthy before the next one starts
      hs = { status = "Progressing", message = "" }
      if obj.status ~= nil and obj.status.health ~= nil and obj.status.health.status == "Healthy" then
        hs.status = "Healthy"
      end
      return hs
controller:
  env: [{ name: GOMEMLIMIT, value: 600MiB }]  # free memory earlier
  resources: { requests: { cpu: 100m, memory: 384Mi }, limits: { cpu: "1" } }      # never take all the CPU
repoServer:
  resources: { requests: { cpu: 50m, memory: 256Mi }, limits: { cpu: "1" } }
```

</details>

- `--enable-helm`: Kustomize may use Helm charts. Most of our tools are charts
- `timeout.reconciliation`: look for changes in Git every minute
- `health check for Application`: wait until one application is healthy before the next one starts

Then the **root application**. It is the only one that we apply by hand. It reads the folder `host-cluster/base/apps` and creates all the others:

Create [`argocd/root.yaml`](../argocd/root.yaml):

<details><summary><code>argocd/root.yaml</code></summary>

```yaml
# root.yaml - the only application we apply by hand. It creates all the others
apiVersion: argoproj.io/v1alpha1
kind: Application
metadata:
  name: root
  namespace: argocd
spec:
  project: default
  source:
    repoURL: https://github.com/your-github-name/multi-tenant-ai-inference-platform.git
    targetRevision: main
    path: host-cluster/base/apps                 # with a real GPU: host-cluster/overlays/real-gpu
  destination: { name: in-cluster, namespace: argocd }
  syncPolicy:
    automated: { prune: true, selfHeal: true }
    retry: { limit: 10, refresh: true, backoff: { duration: 15s, factor: 1, maxDuration: 3m } }
```

</details>

That folder starts with two files. The **projects** say what each group of applications may do:

Create [`host-cluster/base/apps/projects.yaml`](../host-cluster/base/apps/projects.yaml):

<details><summary><code>host-cluster/base/apps/projects.yaml</code></summary>

```yaml
# projects.yaml - what each group of applications may do
apiVersion: argoproj.io/v1alpha1
kind: AppProject
metadata:
  name: platform
  namespace: argocd
  annotations: { argocd.argoproj.io/sync-wave: "-1" }
spec:
  description: The host cluster
  sourceRepos: ["https://github.com/your-github-name/multi-tenant-ai-inference-platform.git"]
  destinations: [{ name: in-cluster, server: "https://kubernetes.default.svc", namespace: "*" }]
  clusterResourceWhitelist: [{ group: "*", kind: "*" }]
---
apiVersion: argoproj.io/v1alpha1
kind: AppProject
metadata:
  name: tenants
  namespace: argocd
  annotations: { argocd.argoproj.io/sync-wave: "-1" }
spec:
  description: Only inside the tenants' virtual clusters, never on the host cluster
  sourceRepos: ["https://github.com/your-github-name/multi-tenant-ai-inference-platform.git"]
  destinations: [{ name: "tenant-*", server: "https://tenant-*", namespace: "*" }]
  clusterResourceWhitelist: [{ group: "*", kind: "*" }]
```

</details>

Create `host-cluster/base/apps/kustomization.yaml`. It lists the files of the folder:

```yaml
# apps - everything that Argo CD installs on the host cluster. new-app.sh adds the lines
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - projects.yaml
```

Log in to GitHub, create the repository and send the files. Keep it **public**, so Argo CD can read it without a password:

```bash
gh auth login
gh auth setup-git
gh repo create multi-tenant-ai-inference-platform --public --source . --remote origin
git config push.autoSetupRemote true
./push.sh "first files"
```

**Check:** open your repository on GitHub. You see the folders `argocd`, `eks` and `host-cluster`, and **no** file that ends with `.key`.

> If Git asks who you are, set it once with `git config --global user.name` and `git config --global user.email`. Everybody can see this email. GitHub gives you a private one under **Settings**, **Emails**.

### Step 11: Install Argo CD

Argo CD is the only tool of the platform that we install by hand:

```bash
helm upgrade -i argocd argo-cd --repo https://argoproj.github.io/argo-helm --version 10.21.2 -n argocd --create-namespace -f argocd/values.yaml
kubectl rollout status deployment/argocd-server -n argocd
kubectl get pods -n argocd
```

**Check:** all pods are `Running`. One pod called `redis-secret-init` may say `Completed`.

### Step 12: Create the passwords

Everybody can read a public repository, so **passwords never go to Git**. This script creates them in the cluster:

Create [`host-cluster/create-secrets.sh`](../host-cluster/create-secrets.sh):

<details><summary><code>host-cluster/create-secrets.sh</code></summary>

```bash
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
```

</details>

```bash
chmod +x host-cluster/create-secrets.sh
```

```bash
./host-cluster/create-secrets.sh
```

> In a company, a tool such as **External Secrets** brings the passwords from a safe store, for example AWS Secrets Manager.

### Step 13: Start the root application

```bash
kubectl apply -f argocd/root.yaml
kubectl get applications -n argocd
```

**Check:** `root` is `Synced` and `Healthy` after about a minute. From now on, we only write files and push them.

## 5. Build the host cluster

Every tool needs an **Application**, and they all look the same. This script writes one and adds it to the list in `kustomization.yaml`:

Create [`host-cluster/new-app.sh`](../host-cluster/new-app.sh):

<details><summary><code>host-cluster/new-app.sh</code></summary>

```bash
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
```

</details>

```bash
chmod +x host-cluster/new-app.sh
```

### Step 14: The host gateway

The **Gateway API** is the newer replacement for Ingress. First we need its resource types:

Create [`host-cluster/base/gateway-api/kustomization.yaml`](../host-cluster/base/gateway-api/kustomization.yaml):

<details><summary><code>host-cluster/base/gateway-api/kustomization.yaml</code></summary>

```yaml
# gateway-api - the Gateway API resource types (CRDs)
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.0/standard-install.yaml
patches:
  - target: { kind: CustomResourceDefinition }    # resource types are large, so they need server-side apply
    patch: |
      apiVersion: apiextensions.k8s.io/v1
      kind: CustomResourceDefinition
      metadata:
        name: all
        annotations: { argocd.argoproj.io/sync-options: ServerSideApply=true }
```

</details>

**Traefik** is the front door of the platform:

Create [`host-cluster/base/gateway/kustomization.yaml`](../host-cluster/base/gateway/kustomization.yaml):

<details><summary><code>host-cluster/base/gateway/kustomization.yaml</code></summary>

```yaml
# gateway - the host gateway (Traefik)
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - route.yaml
helmCharts:
  - name: traefik
    repo: https://traefik.github.io/charts
    version: 43.4.0
    releaseName: traefik
    namespace: traefik
    skipTests: true
    valuesFile: values.yaml
```

</details>

Create [`host-cluster/base/gateway/values.yaml`](../host-cluster/base/gateway/values.yaml):

<details><summary><code>host-cluster/base/gateway/values.yaml</code></summary>

```yaml
# values.yaml - the host gateway: Traefik with Gateway API
service:
  spec:
    type: ClusterIP                          # the AWS load balancer sends the traffic straight to the pod
providers:
  kubernetesIngress: { enabled: false }
  kubernetesCRD: { enabled: false }
  kubernetesGateway: { enabled: true }
gateway:
  name: host-gateway
  listeners:
    web:
      port: 8000
      protocol: HTTP
      namespacePolicy: { from: All }         # routes of every tenant may attach
gatewayClass:
  name: host-gateway
tracing:
  serviceName: host-gateway
  otlp:
    enabled: true
    http: { enabled: true, endpoint: "http://otel-collector.monitoring:4318/v1/traces" }
```

</details>

The first address that the gateway opens is Argo CD itself:

Create [`host-cluster/base/gateway/route.yaml`](../host-cluster/base/gateway/route.yaml):

<details><summary><code>host-cluster/base/gateway/route.yaml</code></summary>

```yaml
# route.yaml - the web address of Argo CD
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: argocd
  namespace: argocd
spec:
  parentRefs:
    - { name: host-gateway, namespace: traefik }
  hostnames: ["argocd.example.com"]
  rules:
    - backendRefs:
        - { name: argocd-server, port: 80 }
```

</details>

```bash
./host-cluster/new-app.sh gateway-api 0 default
./host-cluster/new-app.sh gateway 1 traefik
./push.sh "host gateway"
kubectl get applications -n argocd
```

**Check:** after one or two minutes, `gateway-api` and `gateway` are `Synced` and `Healthy`.

### Step 15: The load balancer and the names

This file asks the controller from Step 8 for a load balancer. Only **your own IP address** can open the lab:

Create [`eks/load-balancer.yaml`](../eks/load-balancer.yaml):

<details><summary><code>eks/load-balancer.yaml</code></summary>

```yaml
# load-balancer.yaml - the AWS load balancer in front of the host gateway. CERT_ARN and MY_IP are filled in by the command in the guide
apiVersion: v1
kind: Service
metadata:
  name: public
  namespace: traefik
  annotations:
    service.beta.kubernetes.io/aws-load-balancer-type: external            # the AWS Load Balancer Controller creates it
    service.beta.kubernetes.io/aws-load-balancer-name: tenant-lab-eks
    service.beta.kubernetes.io/aws-load-balancer-scheme: internet-facing
    service.beta.kubernetes.io/aws-load-balancer-nlb-target-type: ip
    service.beta.kubernetes.io/aws-load-balancer-ssl-cert: CERT_ARN        # HTTPS ends at the load balancer
    service.beta.kubernetes.io/aws-load-balancer-ssl-ports: "443"
spec:
  type: LoadBalancer
  loadBalancerSourceRanges: ["MY_IP/32"]     # only your own address can open the lab
  selector:
    app.kubernetes.io/name: traefik
    app.kubernetes.io/instance: traefik-traefik
  ports:
    - { name: https, port: 443, targetPort: web }
```

</details>

The certificate and your IP address are private, so the command fills them in, and they do not go to Git:

```bash
MY_IP=$(curl -s https://checkip.amazonaws.com)
sed "s|CERT_ARN|$CERT|; s|MY_IP|$MY_IP|" eks/load-balancer.yaml | kubectl apply -f -
kubectl get svc public -n traefik
```

**Check:** `EXTERNAL-IP` shows a name that ends with `amazonaws.com`. Now we point our names to it:

Create [`eks/dns.yaml`](../eks/dns.yaml):

<details><summary><code>eks/dns.yaml</code></summary>

```yaml
# dns.yaml - CloudFormation: seven Route 53 names, all for the same load balancer
AWSTemplateFormatVersion: "2010-09-09"
Parameters:
  Domain: { Type: String }
  HostedZoneId: { Type: "AWS::Route53::HostedZone::Id" }
  LoadBalancerDns: { Type: String }
  LoadBalancerZone: { Type: String }
Resources:
  Records:
    Type: AWS::Route53::RecordSetGroup
    Properties:
      HostedZoneId: !Ref HostedZoneId
      RecordSets:
        - { Name: !Sub "tenant-a.${Domain}", Type: A, AliasTarget: { DNSName: !Ref LoadBalancerDns, HostedZoneId: !Ref LoadBalancerZone } }
        - { Name: !Sub "grafana-tenant-a.${Domain}", Type: A, AliasTarget: { DNSName: !Ref LoadBalancerDns, HostedZoneId: !Ref LoadBalancerZone } }
        - { Name: !Sub "tenant-b.${Domain}", Type: A, AliasTarget: { DNSName: !Ref LoadBalancerDns, HostedZoneId: !Ref LoadBalancerZone } }
        - { Name: !Sub "grafana-tenant-b.${Domain}", Type: A, AliasTarget: { DNSName: !Ref LoadBalancerDns, HostedZoneId: !Ref LoadBalancerZone } }
        - { Name: !Sub "platform.${Domain}", Type: A, AliasTarget: { DNSName: !Ref LoadBalancerDns, HostedZoneId: !Ref LoadBalancerZone } }
        - { Name: !Sub "argocd.${Domain}", Type: A, AliasTarget: { DNSName: !Ref LoadBalancerDns, HostedZoneId: !Ref LoadBalancerZone } }
        - { Name: !Sub "grafana-platform.${Domain}", Type: A, AliasTarget: { DNSName: !Ref LoadBalancerDns, HostedZoneId: !Ref LoadBalancerZone } }
```

</details>

```bash
aws elbv2 wait load-balancer-available --names $CLUSTER
LB_DNS=$(aws elbv2 describe-load-balancers --names $CLUSTER --query 'LoadBalancers[0].DNSName' --output text)
LB_ZONE=$(aws elbv2 describe-load-balancers --names $CLUSTER --query 'LoadBalancers[0].CanonicalHostedZoneId' --output text)
aws cloudformation deploy --stack-name tenant-lab-dns --template-file eks/dns.yaml --parameter-overrides Domain=$DOMAIN HostedZoneId=$ZONE LoadBalancerDns=$LB_DNS LoadBalancerZone=$LB_ZONE
curl -s -o /dev/null -w '%{http_code}\n' https://argocd.$DOMAIN
```

**Check:** the last command shows **200**. If it shows `000`, wait a few minutes.

- All seven names point to **one** load balancer. The host gateway reads the name and picks the tenant, so you pay for one only.
- We write `grafana-tenant-a`, not `grafana.tenant-a`, because a wildcard certificate covers only **one** level.

### Step 16: Open Argo CD

This prints the address and the first password. The user is `admin`:

```bash
echo https://argocd.$DOMAIN
kubectl get secret argocd-initial-admin-secret -n argocd -o jsonpath='{.data.password}' | base64 -d; echo
```

**Check:** you see three applications. Keep this page open. You can watch every next step here.

### Step 17: The GPUs (simulated)

A real GPU node costs 0.54 USD per hour, so we start with **simulated** GPUs. Kubernetes sees them like real ones:

Create [`host-cluster/base/gpu-operator/kustomization.yaml`](../host-cluster/base/gpu-operator/kustomization.yaml):

<details><summary><code>host-cluster/base/gpu-operator/kustomization.yaml</code></summary>

```yaml
# gpu-operator - simulated GPU Operator and DCGM exporter
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
helmCharts:
  - name: fake-gpu-operator
    repo: oci://ghcr.io/run-ai/fake-gpu-operator
    version: 0.2.1
    releaseName: gpu-operator
    namespace: gpu-operator
    includeCRDs: true
    skipTests: true
    valuesFile: values.yaml
patches:
  - target: { kind: CustomResourceDefinition }    # resource types are large, so they need server-side apply
    patch: |
      apiVersion: apiextensions.k8s.io/v1
      kind: CustomResourceDefinition
      metadata:
        name: all
        annotations: { argocd.argoproj.io/sync-options: ServerSideApply=true }
```

</details>

Create [`host-cluster/base/gpu-operator/values.yaml`](../host-cluster/base/gpu-operator/values.yaml):

<details><summary><code>host-cluster/base/gpu-operator/values.yaml</code></summary>

```yaml
# values.yaml - one simulated GPU node pool: 4 x T4
topology:
  nodePoolLabelKey: run.ai/simulated-gpu-node-pool
  nodePools:
    t4:
      gpuProduct: Tesla-T4
      gpuCount: 4
      gpuMemory: 15360                  # MiB
```

</details>

The label tells one node to pretend that it has 4 GPUs:

```bash
kubectl label node $(kubectl get nodes -o jsonpath='{.items[0].metadata.name}') run.ai/simulated-gpu-node-pool=t4
./host-cluster/new-app.sh gpu-operator 0 gpu-operator
./push.sh "simulated GPUs"
kubectl get nodes -o custom-columns='NODE:.metadata.name,GPUS:.status.allocatable.nvidia\.com/gpu'
```

**Check:** after a few minutes one node shows `4`.

### Step 18: Monitoring and tracing

The platform team gets **Prometheus** (numbers), **Grafana** (dashboards), **OpenTelemetry Collector** (receives traces) and **Tempo** (stores traces):

Create [`host-cluster/base/monitoring/kustomization.yaml`](../host-cluster/base/monitoring/kustomization.yaml):

<details><summary><code>host-cluster/base/monitoring/kustomization.yaml</code></summary>

```yaml
# monitoring - Prometheus, Grafana, Tempo and the OpenTelemetry Collector of the platform team
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - route.yaml
  - monitors.yaml
  - dashboard.yaml
  - dashboard-gpu.yaml
helmCharts:
  - name: kube-prometheus-stack
    repo: https://prometheus-community.github.io/helm-charts
    version: 94.6.0
    releaseName: monitoring
    namespace: monitoring
    includeCRDs: true
    skipTests: true
    valuesFile: prometheus-values.yaml
  - name: tempo
    repo: https://grafana-community.github.io/helm-charts
    version: 3.2.2
    releaseName: tempo
    namespace: monitoring
    skipTests: true
    valuesFile: tempo-values.yaml
  - name: opentelemetry-collector
    repo: https://open-telemetry.github.io/opentelemetry-helm-charts
    version: 0.185.0
    releaseName: otel-collector
    namespace: monitoring
    skipTests: true
    valuesFile: otel-collector-values.yaml
patches:
  - target: { kind: CustomResourceDefinition }    # resource types are large, so they need server-side apply
    patch: |
      apiVersion: apiextensions.k8s.io/v1
      kind: CustomResourceDefinition
      metadata:
        name: all
        annotations: { argocd.argoproj.io/sync-options: ServerSideApply=true }
```

</details>

Create [`host-cluster/base/monitoring/prometheus-values.yaml`](../host-cluster/base/monitoring/prometheus-values.yaml):

<details><summary><code>host-cluster/base/monitoring/prometheus-values.yaml</code></summary>

```yaml
# prometheus-values.yaml - Prometheus and Grafana of the platform team, on the host cluster
alertmanager: { enabled: false }          # kept small for the lab
nodeExporter: { enabled: false }
defaultRules: { create: false }
kubeApiServer: { enabled: false }
kubelet: { enabled: false }
kubeControllerManager: { enabled: false }
kubeScheduler: { enabled: false }
kubeEtcd: { enabled: false }
kubeProxy: { enabled: false }
coreDns: { enabled: false }

prometheusOperator:
  admissionWebhooks: { enabled: false }
  tls: { enabled: false }

prometheus:
  prometheusSpec:
    scrapeInterval: 10s
    retention: 1d
    podMonitorSelectorNilUsesHelmValues: false       # pick up every PodMonitor and ServiceMonitor
    serviceMonitorSelectorNilUsesHelmValues: false
    resources:
      requests: { cpu: 50m, memory: 256Mi }
      limits: { memory: 768Mi }
    storageSpec:
      volumeClaimTemplate:
        spec:
          accessModes: [ReadWriteOnce]
          resources: { requests: { storage: 1Gi } }

grafana:
  admin:
    existingSecret: grafana-login                    # the platform team's login
  defaultDashboardsEnabled: false
  persistence: { enabled: true, size: 1Gi }
  sidecar:
    datasources: { uid: prometheus }
  additionalDataSources:                             # the traces, see tempo-values.yaml
    - { name: Tempo, type: tempo, uid: tempo, url: "http://tempo.monitoring:3200", access: proxy }
  grafana.ini:
    analytics: { check_for_updates: false, check_for_plugin_updates: false }
```

</details>

Create [`host-cluster/base/monitoring/otel-collector-values.yaml`](../host-cluster/base/monitoring/otel-collector-values.yaml):

<details><summary><code>host-cluster/base/monitoring/otel-collector-values.yaml</code></summary>

```yaml
# otel-collector-values.yaml - OpenTelemetry Collector: receives the traces of all tenants and sends them to Tempo
fullnameOverride: otel-collector
mode: deployment
image: { repository: otel/opentelemetry-collector-k8s }
clusterRole:                                  # the right to look up which pod sent a trace
  create: true
  rules:
    - { apiGroups: [""], resources: [pods, namespaces], verbs: [get, list, watch] }
    - { apiGroups: [apps], resources: [replicasets], verbs: [get, list, watch] }
ports:                                        # only OTLP over HTTP
  otlp: { enabled: false }
  jaeger-compact: { enabled: false }
  jaeger-thrift: { enabled: false }
  jaeger-grpc: { enabled: false }
  zipkin: { enabled: false }
config:
  receivers:
    jaeger: null
    zipkin: null
    prometheus: null
  processors:
    resource/clean:                           # never trust the tenant name written by the sender
      attributes:
        - { key: k8s.namespace.name, action: delete }
        - { key: k8s.pod.name, action: delete }
    batch: null
    k8s_attributes:                           # look it up from the sender's real IP address
      extract:
        metadata: [k8s.namespace.name, k8s.pod.name]
      pod_association:
        - sources: [ { from: connection } ]
  exporters:
    otlp_http/tempo:
      endpoint: http://tempo.monitoring:4318
  service:
    pipelines:
      logs: null
      metrics: null
      traces:
        receivers: [otlp]
        processors: [memory_limiter, resource/clean, k8s_attributes]
        exporters: [otlp_http/tempo]
resources:
  requests: { cpu: 50m, memory: 128Mi }
  limits: { memory: 256Mi }
```

</details>

Create [`host-cluster/base/monitoring/tempo-values.yaml`](../host-cluster/base/monitoring/tempo-values.yaml):

<details><summary><code>host-cluster/base/monitoring/tempo-values.yaml</code></summary>

```yaml
# tempo-values.yaml - Grafana Tempo stores the traces. Only the platform team can read them
fullnameOverride: tempo
tempo:
  retention: 24h
  reportingEnabled: false                     # no usage reports to the vendor
  resources:
    requests: { cpu: 50m, memory: 256Mi }
    limits: { memory: 768Mi }
persistence: { enabled: true, size: 2Gi }
```

</details>

Create [`host-cluster/base/monitoring/monitors.yaml`](../host-cluster/base/monitoring/monitors.yaml):

<details><summary><code>host-cluster/base/monitoring/monitors.yaml</code></summary>

```yaml
# monitors.yaml - what the platform's Prometheus reads: the gateway, vLLM and the GPUs
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: litellm
  namespace: ai-platform
spec:
  selector:
    matchLabels: { app: litellm }
  endpoints:
    - port: http
      path: /metrics/
      authorization:                                 # the page needs the admin key
        credentials: { name: litellm, key: LITELLM_MASTER_KEY }
---
apiVersion: monitoring.coreos.com/v1
kind: PodMonitor
metadata:
  name: vllm
  namespace: ai-platform
spec:
  selector:
    matchLabels: { app: vllm }
  podMetricsEndpoints:
    - port: http
---
apiVersion: monitoring.coreos.com/v1
kind: ServiceMonitor
metadata:
  name: dcgm-exporter
  namespace: gpu-operator
spec:
  selector:
    matchLabels: { app: nvidia-dcgm-exporter }
  endpoints:
    - port: gpu-metrics
      honorLabels: true                              # keep the pod and namespace that use the GPU
```

</details>

Create [`host-cluster/base/monitoring/route.yaml`](../host-cluster/base/monitoring/route.yaml):

<details><summary><code>host-cluster/base/monitoring/route.yaml</code></summary>

```yaml
# route.yaml - the web address of the platform team's Grafana
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: grafana
  namespace: monitoring
spec:
  parentRefs:
    - { name: host-gateway, namespace: traefik }
  hostnames: ["grafana-platform.example.com"]
  rules:
    - backendRefs:
        - { name: monitoring-grafana, port: 80 }
```

</details>

Two dashboards. Each panel is one long line, so **copy** these files and do not type them:

Create [`host-cluster/base/monitoring/dashboard.yaml`](../host-cluster/base/monitoring/dashboard.yaml):

<details><summary><code>host-cluster/base/monitoring/dashboard.yaml</code></summary>

```yaml
# dashboard.yaml - the platform team's dashboard: all tenants; Grafana loads every ConfigMap labelled grafana_dashboard
apiVersion: v1
kind: ConfigMap
metadata:
  name: all-tenants
  namespace: monitoring
  labels: { grafana_dashboard: "1" }
data:
  all-tenants.json: |
    {"uid": "all-tenants", "title": "AI platform - all tenants", "time": {"from": "now-15m", "to": "now"}, "refresh": "10s", "schemaVersion": 39, "panels": [
      {"id": 1, "type": "timeseries", "title": "Requests per second by tenant", "gridPos": {"x": 0, "y": 0, "w": 12, "h": 8}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "reqps", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}}, "overrides": []}, "targets": [{"refId": "A", "expr": "sum by (api_key_alias, status_code) (rate(litellm_proxy_total_requests_metric_total{api_key_alias=~\"tenant-a|tenant-b\"}[1m]))", "legendFormat": "{{api_key_alias}} - {{status_code}}"}]},
      {"id": 2, "type": "timeseries", "title": "Spend by tenant (USD)", "gridPos": {"x": 12, "y": 0, "w": 12, "h": 8}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "currencyUSD", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}}, "overrides": []}, "targets": [{"refId": "A", "expr": "sum by (api_key_alias) (litellm_spend_metric_total{api_key_alias=~\"tenant-a|tenant-b\"})", "legendFormat": "{{api_key_alias}}"}]},
      {"id": 3, "type": "timeseries", "title": "vLLM requests: running and waiting", "gridPos": {"x": 0, "y": 8, "w": 12, "h": 8}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "short", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}}, "overrides": []}, "targets": [{"refId": "A", "expr": "sum(vllm:num_requests_running)", "legendFormat": "running"}, {"refId": "B", "expr": "sum(vllm:num_requests_waiting)", "legendFormat": "waiting"}]},
      {"id": 4, "type": "timeseries", "title": "GPUs in use by namespace", "gridPos": {"x": 12, "y": 8, "w": 12, "h": 8}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "short", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}}, "overrides": []}, "targets": [{"refId": "A", "expr": "sum by (namespace) (kube_pod_container_resource_requests{resource=\"nvidia_com_gpu\"})", "legendFormat": "{{namespace}}"}]}
    ]}
```

</details>

Create [`host-cluster/base/monitoring/dashboard-gpu.yaml`](../host-cluster/base/monitoring/dashboard-gpu.yaml):

<details><summary><code>host-cluster/base/monitoring/dashboard-gpu.yaml</code></summary>

```yaml
# dashboard-gpu.yaml - the platform team's second dashboard: GPUs (DCGM) and the model (vLLM)
# DCGM exporter 4.9 has new metric names (for example ..._GPU_UTIL_RATIO), so each query accepts the old and the new name
apiVersion: v1
kind: ConfigMap
metadata:
  name: gpu-model
  namespace: monitoring
  labels: { grafana_dashboard: "1" }
data:
  gpu-model.json: |
    {"uid": "gpu-model", "title": "GPUs and model", "time": {"from": "now-15m", "to": "now"}, "refresh": "10s", "schemaVersion": 39, "panels": [
      {"id": 1, "type": "timeseries", "title": "GPU utilisation", "gridPos": {"x": 0, "y": 0, "w": 12, "h": 7}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "percentunit", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}, "max": 1}, "overrides": []}, "targets": [{"refId": "A", "expr": "max by (gpu) (DCGM_FI_DEV_GPU_UTIL / 100 or DCGM_FI_DEV_GPU_UTIL_RATIO)", "legendFormat": "GPU {{gpu}}"}]},
      {"id": 2, "type": "timeseries", "title": "GPU memory utilisation", "gridPos": {"x": 12, "y": 0, "w": 12, "h": 7}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "percentunit", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}, "max": 1}, "overrides": []}, "targets": [{"refId": "A", "expr": "max by (gpu) ((DCGM_FI_DEV_FB_USED * 1048576 or DCGM_FI_DEV_FB_USED_BYTES) / ((DCGM_FI_DEV_FB_USED * 1048576 or DCGM_FI_DEV_FB_USED_BYTES) + (DCGM_FI_DEV_FB_FREE * 1048576 or DCGM_FI_DEV_FB_FREE_BYTES)))", "legendFormat": "GPU {{gpu}}"}]},
      {"id": 3, "type": "timeseries", "title": "GPU memory per workload", "gridPos": {"x": 0, "y": 7, "w": 12, "h": 7}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "bytes", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}}, "overrides": []}, "targets": [{"refId": "A", "expr": "sum by (namespace, pod) ((DCGM_FI_DEV_FB_USED{pod!=\"\"} * 1048576 or DCGM_FI_DEV_FB_USED_BYTES{pod!=\"\"}))", "legendFormat": "{{namespace}} / {{pod}}"}]},
      {"id": 4, "type": "timeseries", "title": "GPU temperature and power (real GPUs only)", "gridPos": {"x": 12, "y": 7, "w": 12, "h": 7}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "none", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}}, "overrides": []}, "targets": [{"refId": "A", "expr": "max by (gpu) (DCGM_FI_DEV_GPU_TEMP or DCGM_FI_DEV_GPU_TEMP_CELSIUS)", "legendFormat": "GPU {{gpu}} temperature (C)"}, {"refId": "B", "expr": "max by (gpu) (DCGM_FI_DEV_POWER_USAGE or DCGM_FI_DEV_BOARD_POWER_WATTS)", "legendFormat": "GPU {{gpu}} power (W)"}], "description": "The simulated GPUs do not report temperature and power"},
      {"id": 5, "type": "timeseries", "title": "Inference queue", "gridPos": {"x": 0, "y": 14, "w": 12, "h": 7}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "none", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}}, "overrides": []}, "targets": [{"refId": "A", "expr": "sum(vllm:num_requests_waiting)", "legendFormat": "waiting"}, {"refId": "B", "expr": "sum(vllm:num_requests_running)", "legendFormat": "running"}]},
      {"id": 6, "type": "timeseries", "title": "Tokens per second", "gridPos": {"x": 12, "y": 14, "w": 12, "h": 7}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "none", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}}, "overrides": []}, "targets": [{"refId": "A", "expr": "sum(rate(vllm:generation_tokens_total[1m]))", "legendFormat": "generated"}, {"refId": "B", "expr": "sum(rate(vllm:prompt_tokens_total[1m]))", "legendFormat": "prompt"}]},
      {"id": 7, "type": "timeseries", "title": "Time to first token (TTFT)", "gridPos": {"x": 0, "y": 21, "w": 12, "h": 7}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "s", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}}, "overrides": []}, "targets": [{"refId": "A", "expr": "histogram_quantile(0.5, sum by (le) (rate(vllm:time_to_first_token_seconds_bucket[1m])))", "legendFormat": "typical"}, {"refId": "B", "expr": "histogram_quantile(0.95, sum by (le) (rate(vllm:time_to_first_token_seconds_bucket[1m])))", "legendFormat": "95%"}]},
      {"id": 8, "type": "timeseries", "title": "Inter-token latency", "gridPos": {"x": 12, "y": 21, "w": 12, "h": 7}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "s", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}}, "overrides": []}, "targets": [{"refId": "A", "expr": "histogram_quantile(0.5, sum by (le) (rate(vllm:inter_token_latency_seconds_bucket[1m])))", "legendFormat": "typical"}, {"refId": "B", "expr": "histogram_quantile(0.95, sum by (le) (rate(vllm:inter_token_latency_seconds_bucket[1m])))", "legendFormat": "95%"}]}
    ]}
```

</details>

```bash
./host-cluster/new-app.sh monitoring 2 monitoring
./push.sh "monitoring"
kubectl get pods -n monitoring
```

**Check:** after a few minutes all pods are `Running`, and `https://grafana-platform.` with your domain opens. The user is `admin`, and the password is in `platform.key`.

### Step 19: The model and the AI gateway

**vLLM** runs the model. Here it is a simulator that answers with sample text. There are 2 pods with 4 slots each, so the platform can answer **8 requests at a time**:

Create [`host-cluster/base/ai-service/vllm.yaml`](../host-cluster/base/ai-service/vllm.yaml):

<details><summary><code>host-cluster/base/ai-service/vllm.yaml</code></summary>

```yaml
# vllm.yaml - the shared model: 2 vLLM pods (simulated), 4 batch slots each, 1 GPU each
apiVersion: apps/v1
kind: Deployment
metadata:
  name: vllm
  namespace: ai-platform
spec:
  replicas: 2
  strategy: { type: Recreate }               # free the GPU before the new pod starts
  selector:
    matchLabels: { app: vllm }
  template:
    metadata:
      labels: { app: vllm }
      annotations:
        run.ai/simulated-gpu-utilization: "40-60"      # the simulated GPUs report 40-60 % use
    spec:
      containers:
        - name: vllm
          image: ghcr.io/llm-d/llm-d-inference-sim:v0.8.0
          args: ["--model", "Qwen/Qwen2.5-1.5B-Instruct", "--port", "8000", "--max-num-seqs", "4",
                 "--max-model-len", "4096",      # question + answer, in tokens
                 "--time-to-first-token", "300ms", "--inter-token-latency", "25ms"]
          env:
            - name: POD_NAME
              valueFrom: { fieldRef: { fieldPath: metadata.name } }
            - name: NAMESPACE
              valueFrom: { fieldRef: { fieldPath: metadata.namespace } }
          ports:
            - { name: http, containerPort: 8000 }
          readinessProbe:
            httpGet: { path: /health, port: 8000 }
          resources:
            limits:
              nvidia.com/gpu: 1
---
apiVersion: v1
kind: Service
metadata:
  name: vllm
  namespace: ai-platform
spec:
  selector: { app: vllm }
  ports:
    - { name: http, port: 8000 }
```

</details>

**LiteLLM** is the only door to the model. It knows every tenant's key and limits, and keeps them in Postgres:

Create [`host-cluster/base/ai-service/litellm.yaml`](../host-cluster/base/ai-service/litellm.yaml):

<details><summary><code>host-cluster/base/ai-service/litellm.yaml</code></summary>

```yaml
# litellm.yaml - the only door to the model: LiteLLM + Postgres (stores tenant keys, limits and spend)
# The Secret "litellm" is not in Git. create-secrets.sh makes it
apiVersion: v1
kind: ConfigMap
metadata:
  name: litellm-config
  namespace: ai-platform
data:
  config.yaml: |
    model_list:
      - model_name: qwen
        litellm_params:
          model: hosted_vllm/Qwen/Qwen2.5-1.5B-Instruct
          api_base: http://vllm.ai-platform.svc.cluster.local:8000/v1
          timeout: 120                           # seconds for a complete answer
          stream_timeout: 30                     # seconds to wait for the next piece of a streamed answer
          input_cost_per_token: 0.0000001        # internal price (USD), so spend is tracked per tenant
          output_cost_per_token: 0.0000004
    litellm_settings:
      callbacks: ["prometheus", "otel", "limits.limits"]     # /metrics per tenant, and the output limit in limits.py
      forward_traceparent_to_llm_provider: true  # the real vLLM continues the same trace
    router_settings:
      num_retries: 0                             # a retry would add more load to a busy GPU
      disable_cooldowns: true                    # one tenant's failed request must not pause the model for everyone
    general_settings:
      master_key: os.environ/LITELLM_MASTER_KEY
      database_url: os.environ/DATABASE_URL
      cancel_on_disconnect: true                 # the user left: stop the request and free the GPU slot
  limits.py: |
    # one tenant must not hold a GPU slot with a very long answer
    from litellm.integrations.custom_logger import CustomLogger

    class Limits(CustomLogger):
        async def async_pre_call_hook(self, user_api_key_dict, cache, data, call_type):
            limit = (user_api_key_dict.metadata or {}).get("max_output_tokens", 256)      # set on the tenant's key
            asked = data.pop("max_completion_tokens", None) or data.get("max_tokens") or limit
            data["max_tokens"] = min(asked, limit)
            for name in ("n", "extra_body", "num_retries", "timeout", "stream_timeout"):      # the tenant may not change these
                data.pop(name, None)
            return data

    limits = Limits()
---
apiVersion: v1
kind: PersistentVolumeClaim                      # keeps the keys and spend when the lab is stopped
metadata:
  name: litellm-db
  namespace: ai-platform
spec:
  accessModes: [ReadWriteOnce]
  resources: { requests: { storage: 1Gi } }
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: litellm-db
  namespace: ai-platform
spec:
  strategy: { type: Recreate }
  selector:
    matchLabels: { app: litellm-db }
  template:
    metadata:
      labels: { app: litellm-db }
    spec:
      containers:
        - name: postgres
          image: postgres:17-alpine
          env:
            - { name: POSTGRES_USER, value: litellm }
            - name: POSTGRES_PASSWORD
              valueFrom: { secretKeyRef: { name: litellm, key: DB_PASSWORD } }
            - { name: POSTGRES_DB, value: litellm }
          ports:
            - containerPort: 5432
          readinessProbe:
            exec: { command: ["pg_isready", "-U", "litellm"] }
          volumeMounts:
            - { name: data, mountPath: /var/lib/postgresql/data, subPath: pgdata }
      volumes:
        - name: data
          persistentVolumeClaim: { claimName: litellm-db }
---
apiVersion: v1
kind: Service
metadata:
  name: litellm-db
  namespace: ai-platform
spec:
  selector: { app: litellm-db }
  ports:
    - port: 5432
---
apiVersion: apps/v1
kind: Deployment
metadata:
  name: litellm
  namespace: ai-platform
spec:
  selector:
    matchLabels: { app: litellm }
  template:
    metadata:
      labels: { app: litellm }
    spec:
      containers:
        - name: litellm
          image: ghcr.io/berriai/litellm:v1.113.0
          args: ["--config", "/app/config.yaml", "--port", "4000"]
          envFrom:
            - secretRef: { name: litellm }
          env:                                   # traces, without the text of questions and answers
            - { name: LITELLM_OTEL_V2, value: "true" }
            - { name: OTEL_EXPORTER, value: otlp_http }
            - { name: OTEL_ENDPOINT, value: "http://otel-collector.monitoring:4318" }
            - { name: OTEL_SERVICE_NAME, value: litellm }
          ports:
            - { name: http, containerPort: 4000 }
          startupProbe:                          # the first start creates the database tables
            httpGet: { path: /health/liveliness, port: 4000 }
            periodSeconds: 5
            failureThreshold: 60
          readinessProbe:
            httpGet: { path: /health/readiness, port: 4000 }
          volumeMounts:
            - { name: config, mountPath: /app/config.yaml, subPath: config.yaml }
            - { name: config, mountPath: /app/limits.py, subPath: limits.py }
      volumes:
        - name: config
          configMap: { name: litellm-config }
---
apiVersion: v1
kind: Service
metadata:
  name: litellm
  namespace: ai-platform
  labels: { app: litellm }
spec:
  selector: { app: litellm }
  ports:
    - { name: http, port: 4000 }
```

</details>

Two network rules protect the model and the database:

Create [`host-cluster/base/ai-service/network.yaml`](../host-cluster/base/ai-service/network.yaml):

<details><summary><code>host-cluster/base/ai-service/network.yaml</code></summary>

```yaml
# network.yaml - protect the platform: Postgres accepts only LiteLLM; vLLM accepts LiteLLM and the platform's Prometheus
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: postgres
  namespace: ai-platform
spec:
  podSelector:
    matchLabels: { app: litellm-db }
  policyTypes: [Ingress]
  ingress:
    - from:
        - podSelector:
            matchLabels: { app: litellm }
---
apiVersion: networking.k8s.io/v1
kind: NetworkPolicy
metadata:
  name: vllm
  namespace: ai-platform
spec:
  podSelector:
    matchLabels: { app: vllm }
  policyTypes: [Ingress]
  ingress:
    - from:
        - podSelector:
            matchLabels: { app: litellm }
        - namespaceSelector:
            matchLabels: { kubernetes.io/metadata.name: monitoring }
```

</details>

Create [`host-cluster/base/ai-service/kustomization.yaml`](../host-cluster/base/ai-service/kustomization.yaml):

<details><summary><code>host-cluster/base/ai-service/kustomization.yaml</code></summary>

```yaml
# ai-service - vLLM, the AI gateway (LiteLLM) and its database
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - vllm.yaml
  - litellm.yaml
  - network.yaml
```

</details>

```bash
./host-cluster/new-app.sh ai-service 3 ai-platform
./push.sh "model and AI gateway"
kubectl get pods -n ai-platform
```

**Check:** two `vllm` pods, `litellm` and `litellm-db` are `Running` and ready (`1/1`). LiteLLM needs a few minutes, because it creates its tables first.

### Step 20: vCluster Platform

This is the web page that shows all virtual clusters:

Create [`host-cluster/base/vcluster-platform/kustomization.yaml`](../host-cluster/base/vcluster-platform/kustomization.yaml):

<details><summary><code>host-cluster/base/vcluster-platform/kustomization.yaml</code></summary>

```yaml
# vcluster-platform - the web UI for the tenant clusters
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - route.yaml
helmCharts:
  - name: vcluster-platform
    repo: https://charts.loft.sh
    version: 5.0.1
    releaseName: vcluster-platform
    namespace: vcluster-platform
    includeCRDs: true
    skipTests: true
    valuesFile: values.yaml
patches:
  - target: { kind: CustomResourceDefinition }    # resource types are large, so they need server-side apply
    patch: |
      apiVersion: apiextensions.k8s.io/v1
      kind: CustomResourceDefinition
      metadata:
        name: all
        annotations: { argocd.argoproj.io/sync-options: ServerSideApply=true }
```

</details>

Create [`host-cluster/base/vcluster-platform/values.yaml`](../host-cluster/base/vcluster-platform/values.yaml):

<details><summary><code>host-cluster/base/vcluster-platform/values.yaml</code></summary>

```yaml
# values.yaml - vCluster Platform: one web UI for all the tenant clusters
admin:
  username: admin
  passwordSecretRef: { name: platform-admin, key: password }
env:
  DISABLE_LOFT_ROUTER: "true"                # do not publish this UI on the internet through the vendor's domain
config:
  loftHost: platform.example.com             # the address of the UI
resources:                                   # smaller than the default
  requests: { cpu: 100m, memory: 512Mi }
  limits: { cpu: "2", memory: 2Gi }
```

</details>

Create [`host-cluster/base/vcluster-platform/route.yaml`](../host-cluster/base/vcluster-platform/route.yaml):

<details><summary><code>host-cluster/base/vcluster-platform/route.yaml</code></summary>

```yaml
# route.yaml - the web address of vCluster Platform
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: vcluster-platform
  namespace: vcluster-platform
spec:
  parentRefs:
    - { name: host-gateway, namespace: traefik }
  hostnames: ["platform.example.com"]
  rules:
    - backendRefs:
        - { name: loft, port: 80 }
```

</details>

```bash
./host-cluster/new-app.sh vcluster-platform 4 vcluster-platform
./push.sh "vCluster Platform"
kubectl get applications -n argocd
```

Output:

```text
NAME                SYNC STATUS   HEALTH STATUS
ai-service          Synced        Healthy
gateway             Synced        Healthy
gateway-api         Synced        Healthy
gpu-operator        Synced        Healthy
monitoring          Synced        Healthy
root                Synced        Healthy
vcluster-platform   Synced        Healthy
```

**Check:** all of them are `Synced` and `Healthy`. **The host cluster is ready.**

## 6. Build the tenant clusters

Each tenant gets two parts. `vcluster` is installed on the **host** and makes the virtual cluster. `inside` is installed **in** the virtual cluster. What is the same for every tenant goes into the **base**.

### Step 21: What every tenant gets

The limits and the network rules of every virtual cluster are in one file:

Create [`tenant-cluster/base/vcluster-values.yaml`](../tenant-cluster/base/vcluster-values.yaml):

<details><summary><code>tenant-cluster/base/vcluster-values.yaml</code></summary>

```yaml
# vcluster-values.yaml - the same for every tenant: limits, network rules, and the shared services it can see
controlPlane:
  # only one copy runs, so it needs no election. A lost one would restart the virtual cluster
  distro: { k8s: { controllerManager: { extraArgs: ["--leader-elect=false"] } } }
  statefulSet:
    resources: { limits: { cpu: "2" } }      # the first installation needs more than 1
    persistence:
      volumeClaim:
        size: 1Gi

networking:
  replicateServices:
    fromHost:                                # the AI gateway appears inside the virtual cluster
      - from: ai-platform/litellm
        to: default/ai-gateway
      - from: monitoring/otel-collector      # and the place to send traces
        to: default/otel-collector

policies:
  resourceQuota:                             # the most this tenant can take from the host cluster
    enabled: true
    quota:
      requests.nvidia.com/gpu: 1
      requests.cpu: 4
      requests.memory: 8Gi
      count/pods: 20
      services.nodeports: 0                  # no open ports on the nodes
  networkPolicy:                             # the tenant's own pods can always talk to each other
    enabled: true
    controlPlane:
      egress:                                # the virtual cluster reports to vCluster Platform
        - to:
            - namespaceSelector:
                matchLabels: { kubernetes.io/metadata.name: vcluster-platform }
    workload:
      publicEgress:
        enabled: false
      ingress:                               # in: only from the host gateway
        - from:
            - namespaceSelector:
                matchLabels: { kubernetes.io/metadata.name: traefik }
      egress:                                # out: only to the AI gateway and the trace collector
        - to:
            - namespaceSelector:
                matchLabels: { kubernetes.io/metadata.name: ai-platform }
              podSelector:
                matchLabels: { app: litellm }
          ports:
            - { port: 4000, protocol: TCP }
        - to:
            - namespaceSelector:
                matchLabels: { kubernetes.io/metadata.name: monitoring }
              podSelector:
                matchLabels: { app.kubernetes.io/name: opentelemetry-collector }
          ports:
            - { port: 4318, protocol: TCP }
```

</details>

- `replicateServices`: puts the AI gateway and the trace collector inside the virtual cluster, as ai-gateway and otel-collector
- `resourceQuota`: the most a tenant can take: 1 GPU, 4 CPUs and 8 GB of memory
- `networkPolicy`: closes the network, except the host gateway (in), and the AI gateway and trace collector (out)

Every tenant has its own gateway, and its own Prometheus and Grafana:

Create [`tenant-cluster/base/gateway-values.yaml`](../tenant-cluster/base/gateway-values.yaml):

<details><summary><code>tenant-cluster/base/gateway-values.yaml</code></summary>

```yaml
# gateway-values.yaml - the tenant's own gateway (inside the virtual cluster)
fullnameOverride: gateway
service:
  spec:
    type: ClusterIP                          # only the host gateway can reach it
providers:
  kubernetesIngress: { enabled: false }
  kubernetesCRD: { enabled: false }
  kubernetesGateway: { enabled: true }
gateway:
  name: tenant-gateway
  listeners:
    web:
      port: 8000
      protocol: HTTP
      namespacePolicy: { from: All }
gatewayClass:
  name: tenant-gateway
resources:
  requests: { cpu: 50m, memory: 64Mi }
tracing:
  otlp:
    enabled: true
    http: { enabled: true, endpoint: "http://otel-collector.default:4318/v1/traces" }
```

</details>

Create [`tenant-cluster/base/monitoring-values.yaml`](../tenant-cluster/base/monitoring-values.yaml):

<details><summary><code>tenant-cluster/base/monitoring-values.yaml</code></summary>

```yaml
# monitoring-values.yaml - the tenant's own Prometheus and Grafana
alertmanager: { enabled: false }          # kept small for the lab
nodeExporter: { enabled: false }
defaultRules: { create: false }
kubeApiServer: { enabled: false }
kubelet: { enabled: false }
kubeControllerManager: { enabled: false }
kubeScheduler: { enabled: false }
kubeEtcd: { enabled: false }
kubeProxy: { enabled: false }
coreDns: { enabled: false }

prometheusOperator:
  admissionWebhooks: { enabled: false }
  tls: { enabled: false }

prometheus:
  prometheusSpec:
    scrapeInterval: 10s
    retention: 1d
    podMonitorSelectorNilUsesHelmValues: false       # pick up every PodMonitor and ServiceMonitor
    serviceMonitorSelectorNilUsesHelmValues: false
    resources:
      requests: { cpu: 50m, memory: 256Mi }
      limits: { memory: 768Mi }
    storageSpec:
      volumeClaimTemplate:
        spec:
          accessModes: [ReadWriteOnce]
          resources: { requests: { storage: 1Gi } }

grafana:
  admin:
    existingSecret: grafana-login                    # every tenant has its own login
  defaultDashboardsEnabled: false
  persistence: { enabled: true, size: 1Gi }
  sidecar:
    datasources: { uid: prometheus }
  grafana.ini:
    analytics: { check_for_updates: false, check_for_plugin_updates: false }
```

</details>

### Step 22: The tenant's chat app

A small Python app sends the question to the AI gateway with the tenant's key. It also counts its requests and sends traces:

Create [`tenant-cluster/base/app/app.py`](../tenant-cluster/base/app/app.py):

<details><summary><code>tenant-cluster/base/app/app.py</code></summary>

```python
# app.py - a small web app: GET /ask?q=... sends the question to the AI gateway with the tenant's key
# It also counts its own requests, tokens and waiting time on port 9000 for the tenant's Prometheus,
# and sends one trace span per question to the OpenTelemetry Collector
import json, os, queue, threading, time, urllib.error, urllib.request
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

TENANT = os.environ["TENANT"]
HEADERS = {"Content-Type": "application/json", "Authorization": "Bearer " + os.environ["API_KEY"]}
BUCKETS = [0.25, 0.5, 1, 2, 4, 8, 16]                # seconds
requests, waits, totals, lock = Counter(), Counter(), Counter(), threading.Lock()
spans = queue.Queue(1000)

def send_spans():                                    # a real app uses the OpenTelemetry SDK; this is the same data, by hand
    while True:
        batch = [spans.get()]
        while not spans.empty() and len(batch) < 100:
            batch.append(spans.get())
        body = {"resourceSpans": [{"resource": {"attributes": [{"key": "service.name", "value": {"stringValue": TENANT + "-app"}}]},
                                   "scopeSpans": [{"spans": batch}]}]}
        try:
            urllib.request.urlopen(urllib.request.Request("http://otel-collector:4318/v1/traces", json.dumps(body).encode(),
                                                          {"Content-Type": "application/json"}), timeout=5).close()
        except OSError:
            pass                                     # tracing must never break the app

def ask(question, load_test, traceparent):
    parts = (traceparent or "").split("-")           # the gateway's trace: version-trace_id-span_id-flags
    trace_id, parent = (parts[1], parts[2]) if len(parts) == 4 else (os.urandom(16).hex(), "")
    span_id, began = os.urandom(8).hex(), time.time_ns()
    body = {"model": "qwen", "stream": True, "stream_options": {"include_usage": True}, "max_tokens": 60,
            "ignore_eos": load_test, "messages": [{"role": "user", "content": question}]}
    req = urllib.request.Request("http://ai-gateway:4000/v1/chat/completions", json.dumps(body).encode(),
                                 {**HEADERS, "traceparent": f"00-{trace_id}-{span_id}-01"})   # LiteLLM continues the same trace
    start, first, text, tokens = time.perf_counter(), None, "", 0
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            for line in r:                           # the answer arrives token by token
                if not line.startswith(b"data: {"):
                    continue
                chunk = json.loads(line[6:])
                if chunk.get("usage"):
                    tokens = chunk["usage"]["total_tokens"]
                if chunk.get("choices") and chunk["choices"][0]["delta"].get("content"):
                    first = first or time.perf_counter() - start      # time to first token
                    text += chunk["choices"][0]["delta"]["content"]
        code = 200
    except urllib.error.HTTPError as e:              # e.g. 429 = over the tenant's limit
        code, text = e.code, "the AI gateway refused the request"
    except OSError:                                  # no connection, or no answer in time
        code, text = 503, "the AI gateway did not answer"
    span = {"traceId": trace_id, "spanId": span_id, "parentSpanId": parent, "name": "ask the model", "kind": 3,
            "startTimeUnixNano": str(began), "endTimeUnixNano": str(time.time_ns()), "status": {"code": 1 if code == 200 else 2},
            "attributes": [{"key": "http.response.status_code", "value": {"intValue": str(code)}},
                           {"key": "first_token_s", "value": {"doubleValue": first or 0}}]}
    if not spans.full():
        spans.put(span)
    with lock:
        requests[code] += 1
        if first:
            totals["tokens"] += tokens; totals["wait"] += first; totals["count"] += 1
            for b in BUCKETS:
                waits[b] += first <= b
    return code, {"tenant": TENANT, "answer": text, "first_token_s": round(first, 2) if first else None, "trace_id": trace_id}

def metrics():                                       # the text format that Prometheus reads
    t = f'tenant="{TENANT}"'
    with lock:
        lines = ["# TYPE chat_requests_total counter"] + [f'chat_requests_total{{{t},code="{c}"}} {n}' for c, n in requests.items()]
        lines += ["# TYPE chat_tokens_total counter", f"chat_tokens_total{{{t}}} {totals['tokens']}", "# TYPE chat_first_token_seconds histogram"]
        lines += [f'chat_first_token_seconds_bucket{{{t},le="{b}"}} {waits[b]}' for b in BUCKETS]
        lines += [f'chat_first_token_seconds_bucket{{{t},le="+Inf"}} {totals["count"]}',
                  f"chat_first_token_seconds_sum{{{t}}} {totals['wait']}", f"chat_first_token_seconds_count{{{t}}} {totals['count']}"]
    return "\n".join(lines) + "\n"

class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.server.server_port == 9000:
            code, kind, body = 200, "text/plain", metrics()
        else:
            q = parse_qs(urlparse(self.path).query)
            code, answer = ask(q["q"][0], "load" in q, self.headers.get("traceparent")) if "q" in q else (200, {"tenant": TENANT, "help": "use /ask?q=your question"})
            kind, body = "application/json", json.dumps(answer) + "\n"
        self.send_response(code)
        self.send_header("Content-Type", kind)
        self.end_headers()
        self.wfile.write(body.encode())
    def log_message(self, *args):
        pass

ThreadingHTTPServer.request_queue_size = 128
threading.Thread(target=send_spans, daemon=True).start()
threading.Thread(target=ThreadingHTTPServer(("", 9000), Handler).serve_forever, daemon=True).start()
ThreadingHTTPServer(("", 8000), Handler).serve_forever()
```

</details>

We use this second script for the load test in Step 33:

Create [`tenant-cluster/base/app/load_client.py`](../tenant-cluster/base/app/load_client.py):

<details><summary><code>tenant-cluster/base/app/load_client.py</code></summary>

```python
# load_client.py - many users ask the tenant's own app at the same time; report how fast the answers start
# Usage: python load_client.py <users> <seconds>      e.g. python load_client.py 2 12
import json, sys, time, urllib.error, urllib.request, uuid
from collections import Counter
from concurrent.futures import ThreadPoolExecutor

users, seconds = int(sys.argv[1]), int(sys.argv[2])
stop_at = time.time() + seconds
codes, waits = Counter(), []

def user(_):
    while time.time() < stop_at:
        try:
            with urllib.request.urlopen(f"http://localhost:8000/ask?load=1&q=Ticket+{uuid.uuid4().hex}", timeout=120) as r:
                waits.append(json.load(r)["first_token_s"])
                codes[200] += 1
        except urllib.error.HTTPError as e:          # 429 = over the tenant's limit
            codes[e.code] += 1
            time.sleep(0.5)

with ThreadPoolExecutor(users) as pool:
    list(pool.map(user, range(users)))
t = sorted(w for w in waits if w)
print("answered (200):", codes[200], "| blocked (429):", codes[429], "| other:", sum(codes.values()) - codes[200] - codes[429])
if t:
    print(f"time to first token: typical {t[len(t) // 2]:.2f} s, worst {t[-1]:.2f} s")
```

</details>

Create [`tenant-cluster/base/app/app.yaml`](../tenant-cluster/base/app/app.yaml):

<details><summary><code>tenant-cluster/base/app/app.yaml</code></summary>

```yaml
# app.yaml - a tenant's web app, deployed inside its own virtual cluster
apiVersion: apps/v1
kind: Deployment
metadata:
  name: chat-app
  namespace: default
spec:
  replicas: 1                                # change it in Git, and Argo CD changes it for every tenant
  selector:
    matchLabels: { app: chat-app }
  template:
    metadata:
      labels: { app: chat-app }
    spec:
      containers:
        - name: app
          image: python:3.12-slim
          command: ["python", "/app/app.py"]
          envFrom:
            - secretRef: { name: ai-key }      # TENANT and API_KEY
          ports:
            - { name: http, containerPort: 8000 }
            - { name: metrics, containerPort: 9000 }     # not exposed outside the cluster
          readinessProbe:
            httpGet: { path: /, port: 8000 }
          volumeMounts:
            - { name: code, mountPath: /app }
      volumes:
        - name: code
          configMap: { name: app-code }
---
apiVersion: v1
kind: Service
metadata:
  name: chat-app
  namespace: default
spec:
  selector: { app: chat-app }
  ports:
    - port: 8000
```

</details>

Create [`tenant-cluster/base/app/namespaces.yaml`](../tenant-cluster/base/app/namespaces.yaml):

<details><summary><code>tenant-cluster/base/app/namespaces.yaml</code></summary>

```yaml
# namespaces.yaml - the namespaces of the tenant's own gateway and monitoring
apiVersion: v1
kind: Namespace
metadata: { name: gateway }
---
apiVersion: v1
kind: Namespace
metadata: { name: monitoring }
```

</details>

Create [`tenant-cluster/base/app/monitor.yaml`](../tenant-cluster/base/app/monitor.yaml):

<details><summary><code>tenant-cluster/base/app/monitor.yaml</code></summary>

```yaml
# monitor.yaml - tells the tenant's Prometheus to read the tenant's app
apiVersion: monitoring.coreos.com/v1
kind: PodMonitor
metadata:
  name: chat-app
  namespace: default
spec:
  selector:
    matchLabels: { app: chat-app }
  podMetricsEndpoints:
    - port: metrics
```

</details>

Create [`tenant-cluster/base/app/dashboard.yaml`](../tenant-cluster/base/app/dashboard.yaml):

<details><summary><code>tenant-cluster/base/app/dashboard.yaml</code></summary>

```yaml
# dashboard.yaml - the tenant's own dashboard; Grafana loads every ConfigMap labelled grafana_dashboard
apiVersion: v1
kind: ConfigMap
metadata:
  name: my-ai-usage
  namespace: monitoring
  labels: { grafana_dashboard: "1" }
data:
  my-ai-usage.json: |
    {"uid": "my-ai-usage", "title": "My AI usage", "time": {"from": "now-15m", "to": "now"}, "refresh": "10s", "schemaVersion": 39, "panels": [
      {"id": 1, "type": "timeseries", "title": "Requests per second", "gridPos": {"x": 0, "y": 0, "w": 12, "h": 8}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "reqps", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}}, "overrides": []}, "targets": [{"refId": "A", "expr": "sum by (tenant, code) (rate(chat_requests_total[1m]))", "legendFormat": "{{tenant}} - {{code}}"}]},
      {"id": 2, "type": "timeseries", "title": "Time to first token (95% of requests are faster)", "gridPos": {"x": 12, "y": 0, "w": 12, "h": 8}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "s", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}}, "overrides": []}, "targets": [{"refId": "A", "expr": "histogram_quantile(0.95, sum by (tenant, le) (rate(chat_first_token_seconds_bucket[1m])))", "legendFormat": "{{tenant}}"}]},
      {"id": 3, "type": "timeseries", "title": "Tokens per second", "gridPos": {"x": 0, "y": 8, "w": 12, "h": 8}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "short", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}}, "overrides": []}, "targets": [{"refId": "A", "expr": "sum by (tenant) (rate(chat_tokens_total[1m]))", "legendFormat": "{{tenant}}"}]},
      {"id": 4, "type": "timeseries", "title": "Pods in my cluster", "gridPos": {"x": 12, "y": 8, "w": 12, "h": 8}, "datasource": {"type": "prometheus", "uid": "prometheus"}, "fieldConfig": {"defaults": {"unit": "short", "min": 0, "custom": {"lineWidth": 2, "fillOpacity": 10}}, "overrides": []}, "targets": [{"refId": "A", "expr": "count by (namespace) (kube_pod_info)", "legendFormat": "{{namespace}}"}]}
    ]}
```

</details>

Create [`tenant-cluster/base/app/kustomization.yaml`](../tenant-cluster/base/app/kustomization.yaml):

<details><summary><code>tenant-cluster/base/app/kustomization.yaml</code></summary>

```yaml
# app - the tenant's chat app, its metrics and its dashboard
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - namespaces.yaml
  - app.yaml
  - monitor.yaml
  - dashboard.yaml
configMapGenerator:                            # new code gets a new name, so the app restarts by itself
  - name: app-code
    files: [app.py, load_client.py]
```

</details>

### Step 23: Tenant A and Tenant B

**The overlay has only what is different for one tenant.** First Tenant A's virtual cluster, on the host:

Create [`tenant-cluster/overlays/tenant-a/vcluster/kustomization.yaml`](../tenant-cluster/overlays/tenant-a/vcluster/kustomization.yaml):

<details><summary><code>tenant-cluster/overlays/tenant-a/vcluster/kustomization.yaml</code></summary>

```yaml
# Tenant A's virtual cluster and its door, on the HOST cluster
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - host-route.yaml
helmCharts:
  - name: vcluster
    repo: https://charts.loft.sh
    version: 0.38.1
    releaseName: tenant-a
    namespace: tenant-a
    skipTests: true
    valuesFile: ../../../base/vcluster-values.yaml
    valuesInline:                              # only what is different for this tenant
      exportKubeConfig: { context: tenant-a, server: "https://localhost:8443" }
```

</details>

The host gateway sends all addresses of Tenant A to Tenant A's own gateway:

Create [`tenant-cluster/overlays/tenant-a/vcluster/host-route.yaml`](../tenant-cluster/overlays/tenant-a/vcluster/host-route.yaml):

<details><summary><code>tenant-cluster/overlays/tenant-a/vcluster/host-route.yaml</code></summary>

```yaml
# host-route.yaml - Tenant A's addresses (applied by the platform team on the HOST cluster)
# host gateway -> Tenant A's own gateway
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: tenant-a
  namespace: tenant-a
spec:
  parentRefs:
    - { name: host-gateway, namespace: traefik }
  hostnames: ["tenant-a.example.com", "grafana-tenant-a.example.com"]
  rules:
    - backendRefs:
        - { name: gateway-x-gateway-x-tenant-a, port: 80 }
```

</details>

`gateway-x-gateway-x-tenant-a` is the name vCluster gives the tenant's gateway Service on the host: **service-x-namespace-x-vcluster**.

Now what is installed **inside** the virtual cluster, and what each address opens there:

Create [`tenant-cluster/overlays/tenant-a/inside/kustomization.yaml`](../tenant-cluster/overlays/tenant-a/inside/kustomization.yaml):

<details><summary><code>tenant-cluster/overlays/tenant-a/inside/kustomization.yaml</code></summary>

```yaml
# Tenant A's own tools and app, INSIDE its virtual cluster
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.0/standard-install.yaml
  - ../../../base/app
  - routes.yaml
helmCharts:
  - name: traefik
    repo: https://traefik.github.io/charts
    version: 43.4.0
    releaseName: gateway
    namespace: gateway
    skipTests: true
    valuesFile: ../../../base/gateway-values.yaml
    valuesInline:
      tracing: { serviceName: tenant-a-gateway }
  - name: kube-prometheus-stack
    repo: https://prometheus-community.github.io/helm-charts
    version: 94.6.0
    releaseName: monitoring
    namespace: monitoring
    includeCRDs: true
    skipTests: true
    valuesFile: ../../../base/monitoring-values.yaml
patches:
  - target: { kind: CustomResourceDefinition }    # install the resource types before the things that use them
    patch: |
      apiVersion: apiextensions.k8s.io/v1
      kind: CustomResourceDefinition
      metadata:
        name: all
        annotations: { argocd.argoproj.io/sync-wave: "-1", argocd.argoproj.io/sync-options: ServerSideApply=true }
```

</details>

Create [`tenant-cluster/overlays/tenant-a/inside/routes.yaml`](../tenant-cluster/overlays/tenant-a/inside/routes.yaml):

<details><summary><code>tenant-cluster/overlays/tenant-a/inside/routes.yaml</code></summary>

```yaml
# routes.yaml - Tenant A decides what each of its addresses opens (inside the virtual cluster)
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: chat-app
  namespace: default
spec:
  parentRefs:
    - { name: tenant-gateway, namespace: gateway }
  hostnames: ["tenant-a.example.com"]
  rules:
    - backendRefs:
        - { name: chat-app, port: 8000 }
---
apiVersion: gateway.networking.k8s.io/v1
kind: HTTPRoute
metadata:
  name: grafana
  namespace: monitoring
spec:
  parentRefs:
    - { name: tenant-gateway, namespace: gateway }
  hostnames: ["grafana-tenant-a.example.com"]
  rules:
    - backendRefs:
        - { name: monitoring-grafana, port: 80 }
```

</details>

**Tenant B is a copy** with another name and port. You add every new tenant like this:

```bash
cp -R tenant-cluster/overlays/tenant-a tenant-cluster/overlays/tenant-b
perl -pi -e 's/tenant-a/tenant-b/g; s/Tenant A/Tenant B/g; s/8443/8444/g' tenant-cluster/overlays/tenant-b/*/*.yaml
grep -rc tenant-b tenant-cluster/overlays/tenant-b
```

**Check:** every file shows a number above 0.

### Step 24: Create the virtual clusters

An **ApplicationSet** makes the Applications for us: one virtual cluster for each folder in `overlays`, and the tools inside each tenant that we connect:

Create [`host-cluster/base/apps/tenants.yaml`](../host-cluster/base/apps/tenants.yaml):

<details><summary><code>host-cluster/base/apps/tenants.yaml</code></summary>

```yaml
# tenants.yaml - two ApplicationSets: they create the applications of every tenant
# 1. One virtual cluster for each folder in tenant-cluster/overlays
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata:
  name: tenant-vclusters
  namespace: argocd
  annotations: { argocd.argoproj.io/sync-wave: "5" }
spec:
  goTemplate: true
  generators:
    - git:
        repoURL: https://github.com/your-github-name/multi-tenant-ai-inference-platform.git
        revision: main
        directories: [{ path: "tenant-cluster/overlays/*" }]
  template:
    metadata:
      name: "{{.path.basename}}-vcluster"
      annotations: { argocd.argoproj.io/manifest-generate-paths: /tenant-cluster }
    spec:
      project: platform
      source:
        repoURL: https://github.com/your-github-name/multi-tenant-ai-inference-platform.git
        targetRevision: main
        path: "{{.path.path}}/vcluster"
      destination: { name: in-cluster, namespace: "{{.path.basename}}" }
      ignoreDifferences:
        - group: gateway.networking.k8s.io
          kind: HTTPRoute
          jqPathExpressions: [".spec.rules[].filters"]                     # vCluster Platform adds a filter, for its sleep mode
      syncPolicy:
        automated: { prune: true, selfHeal: true }
        syncOptions: [CreateNamespace=true, SkipDryRunOnMissingResource=true]
        retry: { limit: 10, refresh: true, backoff: { duration: 15s, factor: 1, maxDuration: 3m } }
---
# 2. The tenant's own tools and app, inside each virtual cluster that connect.sh has registered
apiVersion: argoproj.io/v1alpha1
kind: ApplicationSet
metadata:
  name: tenant-apps
  namespace: argocd
  annotations: { argocd.argoproj.io/sync-wave: "5" }
spec:
  goTemplate: true
  generators:
    - clusters:
        selector:
          matchLabels: { type: tenant }
  template:
    metadata:
      name: "{{.name}}-apps"
      annotations: { argocd.argoproj.io/manifest-generate-paths: /tenant-cluster }
    spec:
      project: tenants
      source:
        repoURL: https://github.com/your-github-name/multi-tenant-ai-inference-platform.git
        targetRevision: main
        path: "tenant-cluster/overlays/{{.name}}/inside"
      destination: { name: "{{.name}}", namespace: default }
      syncPolicy:
        automated: { prune: true, selfHeal: true }
        syncOptions: [SkipDryRunOnMissingResource=true]
        retry: { limit: 10, refresh: true, backoff: { duration: 15s, factor: 1, maxDuration: 3m } }
```

</details>

```bash
echo '  - tenants.yaml' >> host-cluster/base/apps/kustomization.yaml
./push.sh "two tenants"
kubectl get pods -n tenant-a
kubectl get pods -n tenant-b
```

**Check:** after a few minutes `tenant-a-0` and `tenant-b-0` show `1/1` and `Running`. **Wait for this** before you go on. In Argo CD, the two `vcluster` applications stay `Degraded` until the next step. That is correct: the route is there, but the tenant's own gateway is not.

### Step 25: Connect the tenants

The admin page of LiteLLM and the tenants' Kubernetes APIs are **not** on the internet. This script brings them to your laptop:

Create [`eks/port-forward.sh`](../eks/port-forward.sh):

<details><summary><code>eks/port-forward.sh</code></summary>

```bash
#!/usr/bin/env bash
# port-forward.sh - brings three private ports of the cluster to your laptop. Stop with Ctrl+C.
#   4000 = LiteLLM (platform admin)   8443 = Tenant A's Kubernetes API   8444 = Tenant B's Kubernetes API
trap 'kill 0' EXIT
forward() { while true; do kubectl port-forward -n "$1" "svc/$2" "$3" 2>/dev/null; sleep 1; done; }     # reconnects after a restart
forward ai-platform litellm 4000:4000 &
forward tenant-a tenant-a 8443:443 &
forward tenant-b tenant-b 8444:443 &
wait
```

</details>

```bash
chmod +x eks/port-forward.sh
```

Open a **second terminal** in the project folder and leave this running:

```bash
source env.sh
./eks/port-forward.sh
```

This script creates a tenant's key for the AI gateway, and later sets its limits:

Create [`tenant-cluster/tenant_key.py`](../tenant-cluster/tenant_key.py):

<details><summary><code>tenant-cluster/tenant_key.py</code></summary>

```python
# tenant_key.py - the platform admin creates or changes a tenant's key in LiteLLM
# Usage: python tenant_key.py create <tenant>            no limits yet
#        python tenant_key.py limit  <tenant>            4 requests at a time, 20,000 tokens/min, 200 tokens per answer, 5 USD per 30 days
#        python tenant_key.py info   <tenant>            limits and money spent
# A tenant key may only call the chat API and list the models, so tenants cannot open the gateway's /metrics page
import json, os, pathlib, sys, urllib.request

action, tenant = sys.argv[1], sys.argv[2]
master = os.environ["LITELLM_MASTER_KEY"]              # env.sh sets it
file = pathlib.Path(f"{tenant}.key")                   # the key is kept in this file (lab only)

def call(path, body=None):
    req = urllib.request.Request("http://localhost:4000" + path, json.dumps(body).encode() if body else None,
                                 {"Content-Type": "application/json", "Authorization": "Bearer " + master})
    return json.load(urllib.request.urlopen(req, timeout=30))

if action == "create":
    file.touch(mode=0o600)                              # only you can read it
    file.write_text(call("/key/generate", {"key_alias": tenant, "models": ["qwen"],
                                                 "allowed_routes": ["/v1/chat/completions", "/v1/models"]})["key"])
    print("key saved in", file)
elif action == "limit":
    call("/key/update", {"key": file.read_text(), "max_parallel_requests": 4, "tpm_limit": 20000,
                         "max_budget": 5, "budget_duration": "30d", "metadata": {"max_output_tokens": 200}})
    print("limits set for", tenant)
info = call("/key/info?key=" + file.read_text())["info"]
info["spend"] = round(info["spend"], 4)
print({k: info[k] for k in ("key_alias", "models", "max_parallel_requests", "tpm_limit", "max_budget", "spend", "metadata")})
```

</details>

Argo CD does not have the **keys** of the virtual clusters yet, so it cannot install anything inside them. This script does three things for one tenant:

Create [`tenant-cluster/connect.sh`](../tenant-cluster/connect.sh):

<details><summary><code>tenant-cluster/connect.sh</code></summary>

```bash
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
```

</details>

```bash
chmod +x tenant-cluster/connect.sh
```

First **Tenant A**:

```bash
./tenant-cluster/connect.sh tenant-a
kubectl get applications -n argocd
```

**Check:** there is a new application, `tenant-a-apps`. Wait until it is `Synced` and `Healthy`, and then `tenant-a-vcluster` is `Healthy` too. It took 2 to 4 minutes in our test. Then connect **Tenant B**:

```bash
./tenant-cluster/connect.sh tenant-b
kubectl get applications -n argocd
```

Output:

```text
NAME                SYNC STATUS   HEALTH STATUS
ai-service          Synced        Healthy
gateway             Synced        Healthy
gateway-api         Synced        Healthy
gpu-operator        Synced        Healthy
monitoring          Synced        Healthy
root                Synced        Healthy
tenant-a-apps       Synced        Healthy
tenant-a-vcluster   Synced        Healthy
tenant-b-apps       Synced        Healthy
tenant-b-vcluster   Synced        Healthy
vcluster-platform   Synced        Healthy
```

![Tree of the root application in Argo CD: six applications of the host cluster, two ApplicationSets that created the four tenant applications, and two projects](argocd.png)

*The root application and everything it created*

### Step 26: Ask a question

```bash
curl "https://tenant-a.$DOMAIN/ask?q=Hello"
curl "https://tenant-b.$DOMAIN/ask?q=Hello"
curl -H "Host: tenant-z.$DOMAIN" https://tenant-a.$DOMAIN/
```

Output:

```text
{"tenant": "tenant-a", "answer": "Today is a nice sunny day. To be or not ", "first_token_s": 0.45, "trace_id": "f21f1d9f1db01d12d58424b929159d54"}
404 page not found
```

**Check:** each answer has the tenant's name in it. There is no tenant called tenant-z, so it gets 404.

- The model is simulated, so the answers are sample text and not real answers.
- The keys have **no limits** yet. We add the limits in Step 33.

### Step 27: Show both in the vCluster Platform UI

- Open `https://platform.` with your domain. The user is `admin`. The password is in the file `platform.key`.
- The first time, activate it with your **email address**. The Free plan needs an account but no card.

> The platform contacts the vendor's licence server and sends usage data. A new install must be activated again.

After the activation, register both tenants:

Create [`tenant-cluster/platform-ui.yaml`](../tenant-cluster/platform-ui.yaml):

<details><summary><code>tenant-cluster/platform-ui.yaml</code></summary>

```yaml
# platform-ui.yaml - registers the tenants' virtual clusters in vCluster Platform
# external: true = the platform shows and opens them; Argo CD still installs and upgrades them
apiVersion: management.loft.sh/v1
kind: VirtualClusterInstance
metadata:
  name: tenant-a
  namespace: p-default                       # the project "Default Project"
spec:
  displayName: Tenant A
  external: true
  template:
    helmRelease:
      chart: { version: 0.38.1 }
  owner: { user: admin }
  clusterRef: { cluster: loft-cluster, namespace: tenant-a, virtualCluster: tenant-a }
---
apiVersion: management.loft.sh/v1
kind: VirtualClusterInstance
metadata:
  name: tenant-b
  namespace: p-default
spec:
  displayName: Tenant B
  external: true
  template:
    helmRelease:
      chart: { version: 0.38.1 }
  owner: { user: admin }
  clusterRef: { cluster: loft-cluster, namespace: tenant-b, virtualCluster: tenant-b }
```

</details>

This script gives each virtual cluster its own connection key and restarts it:

Create [`tenant-cluster/connect_platform_ui.py`](../tenant-cluster/connect_platform_ui.py):

<details><summary><code>tenant-cluster/connect_platform_ui.py</code></summary>

```python
# connect_platform_ui.py - gives a tenant's virtual cluster its own connection key for vCluster Platform
# Usage: python connect_platform_ui.py <tenant>        (run it after platform-ui.yaml is applied)
import json, subprocess, sys

tenant = sys.argv[1]
api = f"/apis/management.loft.sh/v1/namespaces/p-default/virtualclusterinstances/{tenant}/accesskey"
key = json.loads(subprocess.check_output(["kubectl", "get", "--raw", api]))["accessKey"]

secret = {"apiVersion": "v1", "kind": "Secret",
          "metadata": {"name": "vcluster-platform-api-key", "namespace": tenant},    # vCluster looks for this name
          "stringData": {"accessKey": key, "host": "https://loft.vcluster-platform.svc.cluster.local",
                         "insecure": "true", "project": "default", "name": tenant}}  # insecure: self-signed certificate (lab)
subprocess.run(["kubectl", "apply", "-f", "-"], input=json.dumps(secret).encode(), check=True)
subprocess.run(["kubectl", "rollout", "restart", f"statefulset/{tenant}", "-n", tenant], check=True)
```

</details>

```bash
kubectl apply -f tenant-cluster/platform-ui.yaml
python3 tenant-cluster/connect_platform_ui.py tenant-a
python3 tenant-cluster/connect_platform_ui.py tenant-b
```

**Check:** open **Clusters** in the UI. After about a minute both tenants are **Running**.

## 7. Use the platform

### Step 28: Look from both sides

**As Tenant A**, in its own cluster:

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml get pods -A
```

Output:

```text
NAMESPACE     NAME                                                   READY   STATUS
default       chat-app-576b764c56-qhkdf                              1/1     Running
gateway       gateway-69c85d4b4f-n7bmt                               1/1     Running
kube-system   coredns-df8c87f55-8gxfp                                1/1     Running
monitoring    monitoring-grafana-6ffc5ffb4d-22f5z                    3/3     Running
monitoring    monitoring-kube-prometheus-operator-86c6466949-bgbrm   1/1     Running
monitoring    monitoring-kube-state-metrics-599b97c458-wrhk9         1/1     Running
monitoring    prometheus-monitoring-kube-prometheus-prometheus-0     2/2     Running
```

Tenant A cannot see Tenant B, vLLM or any host namespace. **As the platform team**, on the host:

```bash
kubectl get pods -n tenant-a
```

Output:

```text
NAME                                                              READY   STATUS
chat-app-576b764c56-qhkdf-x-default-x-tenant-a                    1/1     Running
coredns-df8c87f55-8gxfp-x-kube-system-x-tenant-a                  1/1     Running
gateway-69c85d4b4f-n7bmt-x-gateway-x-tenant-a                     1/1     Running
monitoring-grafana-6ffc5ffb4d-22f5z-x-monitoring-x-tenant-a       3/3     Running
monitoring-kube-prometheus-operator-86c6466949-bgbrm-728022fea3   1/1     Running
monitoring-kube-state-metrics-599b97c458-wrhk9-x-mon-33a4ac58f3   1/1     Running
prometheus-monitoring-kube-prometheus-prometheus-0-x-1b8510b5a8   2/2     Running
tenant-a-0                                                        1/1     Running
```

- `tenant-a-0` is the virtual control plane.
- vCluster copied the tenant's pods to the host and renamed them: **pod-x-namespace-x-cluster**. Long names are cut short.

**How does a request find its tenant?**

All users come in through the same door. The **hostname** in the web address decides which tenant gets the request:

| Step | What happens |
|---|---|
| **1. Entry point** | Route 53 points every address to one load balancer, which sends the traffic to the host gateway. |
| **2. Host gateway** | It reads the hostname, for example `tenant-a.example.com`, and finds the matching route in the tenant's `host-route.yaml`. |
| **3. Tenant's gateway** | It reads the hostname again. The tenant's `routes.yaml` sends `tenant-a.example.com` to the chat app and `grafana-tenant-a.example.com` to Grafana. |

> The hostname only chooses the route. It is **not a login**: anyone who can reach the host gateway can open Tenant B's address. On a real platform, every app also needs its own login.

**Open the addresses**

| What opens | Address (https) |
|---|---|
| Tenant A's app | `tenant-a.example.com/ask?q=Hello` |
| Tenant B's app | `tenant-b.example.com/ask?q=Hello` |
| Tenant A's Grafana | `grafana-tenant-a.example.com` |
| Tenant B's Grafana | `grafana-tenant-b.example.com` |
| The platform team's Grafana | `grafana-platform.example.com` |
| Argo CD | `argocd.example.com` |
| vCluster Platform | `platform.example.com` |

The user is always `admin`. The passwords are in `tenant-a-grafana.key` and `tenant-b-grafana.key`. For the platform team's Grafana and vCluster Platform use the one in `platform.key`. Argo CD has its own password, from Step 16.

### Step 29: Change something in Git

From now on, a change is a **commit**. In `tenant-cluster/base/app/app.yaml` change `replicas: 1` to `replicas: 2`, and send it to GitHub:

```bash
perl -pi -e 's/replicas: 1 /replicas: 2 /' tenant-cluster/base/app/app.yaml
./push.sh "two copies of the chat app"
```

Argo CD needs 1 to 4 minutes, or less if you press **Refresh** on `tenant-a-apps` and `tenant-b-apps`. Then look at both tenants:

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml get deployment chat-app
kubectl --kubeconfig tenant-b-kubeconfig.yaml get deployment chat-app
```

**Check:** both show `2/2`. One line in the **base** changed every tenant. For only one tenant, make the change in its **overlay**.

To go back, undo the commit. The history in Git shows who changed what, and when:

```bash
git revert --no-edit HEAD
git push
```

### Step 30: Change something by hand

Delete the app in Tenant A's cluster, as if it was a mistake, and look again after some seconds:

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml delete deployment chat-app
kubectl --kubeconfig tenant-a-kubeconfig.yaml get deployment chat-app
```

**Check:** the app is back. In our test it took 9 seconds. The setting `selfHeal: true` does this.

- **prune: true** also deletes things from the cluster when you delete them from Git.
- The passwords, the tenants' keys and their limits are **not** in Git, so Argo CD does not touch them.
- The project `tenants` in `projects.yaml` may install only inside the virtual clusters, never on the host.

## 8. Test the isolation

### Step 31: Can a tenant take more GPUs than its share?

Tenant A asks for 2 GPUs, but its quota is 1:

Create [`tenant-cluster/gpu-pods.yaml`](../tenant-cluster/gpu-pods.yaml):

<details><summary><code>tenant-cluster/gpu-pods.yaml</code></summary>

```yaml
# gpu-pods.yaml - a tenant asks for 2 GPUs of its own, but its quota is 1
apiVersion: apps/v1
kind: Deployment
metadata:
  name: notebook
spec:
  replicas: 2
  selector:
    matchLabels: { app: notebook }
  template:
    metadata:
      labels: { app: notebook }
    spec:
      containers:
        - name: notebook
          image: python:3.12-slim
          command: ["sleep", "infinity"]
          resources:
            limits:
              nvidia.com/gpu: 1
```

</details>

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml apply -f tenant-cluster/gpu-pods.yaml
kubectl --kubeconfig tenant-a-kubeconfig.yaml get pods
```

Output:

```text
NAME                        READY   STATUS    RESTARTS   AGE
chat-app-576b764c56-qhkdf   1/1     Running   0          103s
notebook-649bdc56f9-945dm   1/1     Running   0          12s
notebook-649bdc56f9-q5d9p   0/1     Pending   0          12s
```

The second pod stays Pending. The reason is in the events:

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml get events --field-selector type=Warning
```

Output:

```text
Error syncing to host cluster: ... exceeded quota: vc-tenant-a, requested: requests.nvidia.com/gpu=1,
used: requests.nvidia.com/gpu=1, limited: requests.nvidia.com/gpu=1
```

```bash
kubectl --kubeconfig tenant-a-kubeconfig.yaml delete -f tenant-cluster/gpu-pods.yaml
```

### Step 32: Can Tenant A reach something it should not?

We tried these addresses from inside Tenant A's app pod:

| From Tenant A to | Result |
|---|---|
| The AI gateway | **Reached** (200) |
| vLLM directly | **Blocked** (timed out) |
| Tenant B's app, gateway and Prometheus | **Blocked** (timed out) |
| Argo CD, and the platform's Prometheus, Tempo and database | **Blocked** (timed out) |
| Tenant B's Kubernetes API, and the internet | **Blocked** (timed out) |
| The AI gateway's `/metrics` page, with Tenant A's key | **Refused** (401) |
| Tenant B's Grafana, with Tenant A's password | **Refused** (401) |

The `/metrics` page shows the usage of **every** tenant. That is why a tenant key may only call the chat API and list the models.

Try vLLM yourself. The first command saves its address. The second runs inside Tenant A's app pod, which the platform team also sees on the host cluster:

```bash
VLLM=$(kubectl get svc vllm -n ai-platform -o jsonpath='{.spec.clusterIP}')
kubectl exec -n tenant-a $(kubectl get pod -n tenant-a -l app=chat-app -o name | head -1) -- python -c "import urllib.request as u; u.urlopen('http://$VLLM:8000/health', timeout=4)"
```

**Check:** it fails with `timed out`. If it works, Calico is not enforcing the rules: go back to Step 7.

### Step 33: Can a noisy tenant slow down the others?

This is the most important test. `load_client.py` sends requests and measures the **time to first token**. First, Tenant B alone with 2 users for 12 seconds:

```bash
kubectl exec -n tenant-b $(kubectl get pod -n tenant-b -l app=chat-app -o name | head -1) -- python /app/load_client.py 2 12
```

Now start 40 users from Tenant A in a **new terminal**, and run Tenant B for 25 seconds while Tenant A is busy:

```bash
kubectl exec -n tenant-a $(kubectl get pod -n tenant-a -l app=chat-app -o name | head -1) -- python /app/load_client.py 40 32
kubectl exec -n tenant-b $(kubectl get pod -n tenant-b -l app=chat-app -o name | head -1) -- python /app/load_client.py 2 25
```

Tenant B becomes very slow, because Tenant A fills all 8 slots. Set the limits and repeat the same test:

```bash
python3 tenant-cluster/tenant_key.py limit tenant-a
python3 tenant-cluster/tenant_key.py limit tenant-b
```

Our results, from the local test cluster with simulated GPUs. Your numbers on EKS will be different:

|  | Tenant B alone | Noisy Tenant A, no limits | Noisy Tenant A, with limits |
|---|---|---|---|
| **Tenant B: typical wait** | 0.41 s | **9.21 s** | **0.51 s** |
| **Tenant B: worst wait** | 0.71 s | 9.54 s | 0.97 s |
| **Tenant B: answers** | 14 in 12 s | 6 in 25 s | 26 in 25 s |
| **Tenant A: blocked (429)** | - | 0 | 1,841 |

**With limits, Tenant B gets its answers quickly again.** Tenant A still gets 4 requests at a time, and the rest are refused with error 429.

- `max_parallel_requests`: 4 requests at the same time
- `tpm_limit`: 20,000 tokens per minute
- `max_budget`: 5 USD every 30 days, then the key stops working
- `max_output_tokens`: 200 tokens in one answer

> The first three are built into LiteLLM. `max_output_tokens` is **our own** setting: LiteLLM only stores it, and our small script `limits.py` checks it.

## 9. Watch it in Grafana

### Step 34: Open the dashboards

Open the three Grafana pages from Step 28:

- **Tenant A's and Tenant B's Grafana** show only that tenant. You can see the 429 errors start when the limit is set.
- **The platform team's Grafana** shows every tenant, the spend, the vLLM queue and the GPUs. With simulated GPUs, temperature and power say **No data**.

### Step 35: Follow one request with OpenTelemetry

Every answer from the app has a `trace_id`. In the platform team's Grafana open **Explore**, choose **Tempo** and **TraceQL**, and paste the ID. You see the time spent in both gateways, the app, LiteLLM and the model call.

You can also search. Slow Tenant B requests, and Tenant A requests that were refused:

```text
{resource.service.name="tenant-b-app" && trace:duration>2s}
{resource.k8s.namespace.name="tenant-a" && span.http.response.status_code=429}
```

## 10. Use a real GPU

### Step 36: Change to the NVIDIA T4

Skip this step if you do not need a real GPU. It adds about 0.54 USD per hour. The overlay `real-gpu` has only what is different. First the list:

Create [`host-cluster/overlays/real-gpu/kustomization.yaml`](../host-cluster/overlays/real-gpu/kustomization.yaml):

<details><summary><code>host-cluster/overlays/real-gpu/kustomization.yaml</code></summary>

```yaml
# real-gpu - the base with the real NVIDIA GPU Operator and the real vLLM
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - ../../base/apps
patches:
  - target: { kind: Application, name: gpu-operator }
    patch: |
      - { op: replace, path: /spec/source/path, value: host-cluster/overlays/real-gpu/gpu-operator }
  - target: { kind: Application, name: ai-service }
    patch: |
      - { op: replace, path: /spec/source/path, value: host-cluster/overlays/real-gpu/ai-service }
```

</details>

The **real** NVIDIA GPU Operator, in place of the simulated one:

Create [`host-cluster/overlays/real-gpu/gpu-operator/kustomization.yaml`](../host-cluster/overlays/real-gpu/gpu-operator/kustomization.yaml):

<details><summary><code>host-cluster/overlays/real-gpu/gpu-operator/kustomization.yaml</code></summary>

```yaml
# gpu-operator with a real GPU
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
helmCharts:
  - name: gpu-operator
    repo: https://helm.ngc.nvidia.com/nvidia
    version: v26.7.3
    releaseName: gpu-operator
    namespace: gpu-operator
    includeCRDs: true
    skipTests: true
    valuesFile: values.yaml
patches:
  - target: { kind: CustomResourceDefinition }    # resource types are large, so they need server-side apply
    patch: |
      apiVersion: apiextensions.k8s.io/v1
      kind: CustomResourceDefinition
      metadata:
        name: all
        annotations: { argocd.argoproj.io/sync-options: ServerSideApply=true }
```

</details>

Create [`host-cluster/overlays/real-gpu/gpu-operator/values.yaml`](../host-cluster/overlays/real-gpu/gpu-operator/values.yaml):

<details><summary><code>host-cluster/overlays/real-gpu/gpu-operator/values.yaml</code></summary>

```yaml
# values.yaml - the real NVIDIA GPU Operator, on the HOST cluster only
driver: { enabled: false }                   # already inside the EKS GPU image
toolkit: { enabled: false }                  # already inside the EKS GPU image
dcgmExporter: { enabled: true }              # GPU metrics for the platform team's Prometheus
```

</details>

And the **real** vLLM:

Create [`host-cluster/overlays/real-gpu/ai-service/kustomization.yaml`](../host-cluster/overlays/real-gpu/ai-service/kustomization.yaml):

<details><summary><code>host-cluster/overlays/real-gpu/ai-service/kustomization.yaml</code></summary>

```yaml
# ai-service with the real vLLM
apiVersion: kustomize.config.k8s.io/v1beta1
kind: Kustomization
resources:
  - ../../../base/ai-service
patches:
  - path: vllm-gpu.yaml
```

</details>

Create [`host-cluster/overlays/real-gpu/ai-service/vllm-gpu.yaml`](../host-cluster/overlays/real-gpu/ai-service/vllm-gpu.yaml):

<details><summary><code>host-cluster/overlays/real-gpu/ai-service/vllm-gpu.yaml</code></summary>

```yaml
# vllm-gpu.yaml - changes the simulated vLLM into the real one, on the T4
apiVersion: apps/v1
kind: Deployment
metadata:
  name: vllm
  namespace: ai-platform
spec:
  replicas: 1                                # one GPU, one pod
  template:
    metadata:
      annotations:
        run.ai/simulated-gpu-utilization: null
    spec:
      enableServiceLinks: false              # else Kubernetes sets VLLM_PORT to an address, and vLLM stops with an error
      nodeSelector: { alpha.eksctl.io/nodegroup-name: gpu }
      tolerations:
        - { key: nvidia.com/gpu, operator: Exists, effect: NoSchedule }
      containers:
        - name: vllm
          image: vllm/vllm-openai:v0.36.0
          args: ["--model", "Qwen/Qwen2.5-1.5B-Instruct", "--port", "8000", "--max-num-seqs", "8",
                 "--dtype", "half", "--max-model-len", "4096",       # half: a T4 has no bfloat16; 8 slots, as 2 x 4 in the simulated lab
                 "--otlp-traces-endpoint", "http://otel-collector.monitoring:4318/v1/traces"]
          env:                               # the real vLLM adds its own step to each trace
            - { name: OTEL_SERVICE_NAME, value: vllm }
            - { name: OTEL_EXPORTER_OTLP_TRACES_PROTOCOL, value: http/protobuf }
          ports:
            - { name: http, containerPort: 8000 }
          startupProbe:                      # the first start downloads the model (about 3 GB)
            httpGet: { path: /health, port: 8000 }
            periodSeconds: 10
            failureThreshold: 90
          readinessProbe:
            httpGet: { path: /health, port: 8000 }
          resources:
            requests: { cpu: "2", memory: 8Gi }
            limits:
              nvidia.com/gpu: 1
          volumeMounts:
            - { name: shm, mountPath: /dev/shm }
      volumes:
        - name: shm
          emptyDir: { medium: Memory, sizeLimit: 2Gi }
```

</details>

- `enableServiceLinks: false` is important. Our Service is called `vllm`, so Kubernetes would set `VLLM_PORT` to an address, and vLLM would stop with an error.
- `--dtype half` is needed because a T4 does not know the newer number format bfloat16.

Stop Argo CD from putting the simulated GPUs back, and remove them:

```bash
kubectl patch application root -n argocd --type merge -p '{"spec":{"syncPolicy":{"automated":null}}}'
kubectl delete application gpu-operator ai-service -n argocd --cascade=orphan
kubectl delete deployment vllm -n ai-platform
kubectl delete deploy,ds,cm,svc --all -n gpu-operator
kubectl delete crd clusterpolicies.nvidia.com computedomains.resource.nvidia.com --ignore-not-found
kubectl label node --all run.ai/simulated-gpu-node-pool-
```

> The simulated operator brings a cut-down copy of two resource types, so we delete these before the real operator installs its own.

Start the GPU node. Then point the root application to the overlay and send it to GitHub:

```bash
eksctl scale nodegroup --cluster $CLUSTER --name gpu --nodes 1
perl -pi -e 's|path: host-cluster/base/apps.*|path: host-cluster/overlays/real-gpu|' argocd/root.yaml
./push.sh "use the real GPU"
kubectl apply -f argocd/root.yaml
kubectl get applications -n argocd
```

**Check:** `gpu-operator` and `ai-service` come back, and after some minutes they are `Healthy`. The first start downloads a large image and the model (about 3 GB). Then check the GPU and ask a question:

```bash
kubectl get nodes -o custom-columns='NODE:.metadata.name,GPUS:.status.allocatable.nvidia\.com/gpu'
curl "https://tenant-a.$DOMAIN/ask?q=What+is+Kubernetes"
```

**Check:** the new node shows `1`, and the answer is now **real**, from Qwen 2.5 on the T4. Repeat Step 33 to get real numbers.

- The trace should show one more step, from **vLLM** itself.
- There is only **one** GPU, and vLLM uses all of it. So Step 31 works only with the simulated GPUs.
- A T4 has **no MIG**. To split a GPU between Tenant A and Tenant B you need an A100 or H100, which costs much more.

## 11. Delete the lab

### Step 37: Clean up

**Do not skip this step.** The load balancer and the disks must go **before** the cluster, or you keep paying for them. Stop the script `port-forward.sh` with Ctrl+C. Then check where you are:

```bash
source env.sh
kubectl config current-context
```

**Check:** the name contains `tenant-lab-eks`. If not, **stop**. One command below deletes **every disk claim in the cluster**.

Argo CD goes first, or it would install everything again while we delete it:

```bash
helm uninstall argocd -n argocd
aws cloudformation delete-stack --stack-name tenant-lab-dns
kubectl delete -f tenant-cluster/platform-ui.yaml --ignore-not-found
kubectl delete service public -n traefik
aws elbv2 wait load-balancers-deleted --names $CLUSTER
kubectl delete namespace tenant-a tenant-b ai-platform monitoring
kubectl delete pvc --all -A
kubectl get pv
```

**Check:** the last command says `No resources found`. Repeat it until it does. Now delete the cluster, with its add-ons, nodes and network:

```bash
eksctl delete cluster --name $CLUSTER --region $AWS_REGION --disable-nodegroup-eviction --wait
aws cloudformation delete-stack --stack-name tenant-lab-cert
rm -f *.key *-kubeconfig.yaml
```

Look for anything that is left:

```bash
aws eks list-clusters
aws elbv2 describe-load-balancers --query 'LoadBalancers[].LoadBalancerName'
aws ec2 describe-instances --filters Name=instance-state-name,Values=running --query 'Reservations[].Instances[].InstanceType'
aws ec2 describe-volumes --filters Name=status,Values=available --query 'Volumes[].VolumeId'
```

**Check:** nothing from this lab is in the lists. Look at **Billing** in the AWS console the next day too.

A record that starts with `_` may stay in Route 53. It is the certificate's proof record, it is free, and you can delete it. Your files stay on your laptop and on GitHub. To build the lab again, start at Step 4. All files are there, so it is much faster. If you did Step 36, first change `path` in `argocd/root.yaml` back to `host-cluster/base/apps`.

## 12. Common errors

### The EKS cluster

| Problem | What to do |
|---|---|
| `eksctl create cluster` fails | Open **CloudFormation** in the console and read the first red line. Often the vCPU quota is too low (Step 2). Delete the half-made cluster with `eksctl delete cluster --name $CLUSTER`, and try again |
| `kubectl` says `connection refused` or finds no cluster | Run `source env.sh` in this terminal. If the file is missing: `aws eks update-kubeconfig --name $CLUSTER` |
| An add-on is `DEGRADED` | Run `aws eks describe-addon --cluster-name $CLUSTER --addon-name <name>`. The reason is under `issues` |
| Pods stay Pending with `unbound PersistentVolumeClaims` | The default disk type is missing (Step 6) |
| `EXTERNAL-IP` stays `<pending>` | Run `kubectl logs -n kube-system deploy/aws-load-balancer-controller`. The reason is in the last lines |
| The certificate does not finish | The domain must use the name servers of this Route 53 zone. Compare them with `dig NS $DOMAIN` |
| The browser cannot open any address | Your IP address changed. Set `CERT` again (the second command in the last part of Step 9), and repeat the first commands of Step 15 |
| The GPU node does not start | AWS may have no free T4 at the moment. Wait and try again, and check the GPU quota (Step 2) |
| A variable is empty in a new terminal | `ZONE`, `CERT` and the others live in one terminal only. Run the command that sets it again |

### Argo CD and the platform

| Problem | What to do |
|---|---|
| Argo CD shows `repository not found` | The repository must be public, and `GITHUB_USER` in `env.sh` must be your name |
| Your change does not arrive | Did you run `push.sh`? Argo CD reads GitHub, not your laptop |
| An application is not `Healthy` | Open it in Argo CD and click the red part. Or run `kubectl describe application <name> -n argocd` |
| `error converting YAML` or `yaml: line ...` | The spaces at the start of a line are wrong. Copy the file again. YAML needs the exact spaces |
| vLLM pods stay Pending | Check the node label in Step 17 and the pods in the `gpu-operator` namespace |
| `tenant-a-apps` shows `certificate signed by unknown authority` | The virtual cluster was deleted and made again. Run `connect.sh tenant-a`, then `kubectl rollout restart statefulset argocd-application-controller -n argocd` |
| `connection refused` on 8443, 8444 or 4000 | The script `port-forward.sh` from Step 25 is not running |
| `503` or `404` from an address | Check both routes: `kubectl get httproute -A` on the host and in the tenant |
| 401 from the AI gateway | Run `connect.sh` for this tenant again and restart the app |
| Grafana does not find a trace | Wait about 10 seconds. Tempo keeps the traces for 24 hours. Check `kubectl logs -n monitoring deploy/otel-collector` |
