# The same platform on AWS EKS

> **Status: checked, but not yet run on AWS.** The cluster costs money every hour (about 0.55 USD, or 1.09 USD with the GPU node, in us-west-2, December 2026). Delete everything when you finish.

`host-cluster/` and `tenants/` stay the same. This folder has only what is different on AWS. Run every command from the root of the repo.

You need eksctl, the AWS CLI and a domain in Route 53. The files use `example.com`, so put in your own domain first:

```bash
DOMAIN=your-domain.com
grep -rl 'example\.com' eks host-cluster tenants --include='*.yaml' | xargs perl -pi -e "s/example\.com/$DOMAIN/g"
```

| File | What it does |
|---|---|
| `cluster.yaml` | EKS cluster with 2 normal nodes, and a GPU node group with 0 nodes |
| `storageclass.yaml` | Default disk type (EBS gp3) |
| `calico.yaml` | Enforces the network rules between the tenants |
| `certificate.yaml` | One HTTPS certificate for all addresses |
| `gateway-values.yaml` | The host gateway gets a Network Load Balancer |
| `dns.yaml` | Six names in Route 53 |
| `platform-values.yaml` | Address of the vCluster Platform UI |
| `port-forward.sh` | Brings LiteLLM and the tenants' Kubernetes APIs to your laptop |
| `gpu-operator-values.yaml`, `vllm-gpu.yaml` | The real GPU and the real vLLM |

## Part 1: EKS with simulated GPUs

### A. Create the cluster

```bash
export AWS_REGION=us-west-2
eksctl create cluster -f eks/cluster.yaml --install-nvidia-plugin=false
kubectl apply -f eks/storageclass.yaml
kubectl label node $(kubectl get nodes -o jsonpath='{.items[0].metadata.name}') run.ai/simulated-gpu-node-pool=t4
```

### B. Turn on the network rules

On EKS a NetworkPolicy does nothing until something enforces it. Here Calico does.

```bash
kubectl create clusterrole aws-node-patch-pods --verb=patch --resource=pods
kubectl create clusterrolebinding aws-node-patch-pods --clusterrole=aws-node-patch-pods --serviceaccount=kube-system:aws-node
kubectl create -f https://raw.githubusercontent.com/projectcalico/calico/v3.33.1/manifests/v3_projectcalico_org.yaml
kubectl create -f https://raw.githubusercontent.com/projectcalico/calico/v3.33.1/manifests/tigera-operator.yaml
kubectl wait --for=condition=Established crd/installations.operator.tigera.io
kubectl apply -f eks/calico.yaml
kubectl get tigerastatus
```

### C. The load balancer controller

```bash
VPC=$(aws eks describe-cluster --name tenant-lab-eks --query cluster.resourcesVpcConfig.vpcId --output text)
helm upgrade -i aws-load-balancer-controller aws-load-balancer-controller --repo https://aws.github.io/eks-charts --version 3.8.0 -n kube-system --set clusterName=tenant-lab-eks --set region=us-west-2 --set vpcId=$VPC --set serviceAccount.create=false --set serviceAccount.name=aws-load-balancer-controller
kubectl rollout status deployment/aws-load-balancer-controller -n kube-system
```

### D. The HTTPS certificate

```bash
ZONE=$(aws route53 list-hosted-zones-by-name --dns-name $DOMAIN --query "HostedZones[?Name=='$DOMAIN.']|[0].Id" --output text | cut -d/ -f3)
echo $ZONE
aws cloudformation deploy --stack-name tenant-lab-cert --template-file eks/certificate.yaml --parameter-overrides HostedZoneId=$ZONE
CERT=$(aws cloudformation describe-stacks --stack-name tenant-lab-cert --query 'Stacks[0].Outputs[0].OutputValue' --output text)
```

If `echo $ZONE` shows `None`, this AWS account does not have the domain.

### E. The simulated GPUs and the host gateway

Only your own IP address can open the lab.

```bash
helm upgrade -i gpu-operator oci://ghcr.io/run-ai/fake-gpu-operator/fake-gpu-operator --version 0.2.1 -n gpu-operator --create-namespace -f host-cluster/1-gpu/fake-gpu-values.yaml
kubectl apply --server-side -f https://github.com/kubernetes-sigs/gateway-api/releases/download/v1.7.0/standard-install.yaml
sed "s|CERT_ARN|$CERT|; s|MY_IP|$(curl -s https://checkip.amazonaws.com)|" eks/gateway-values.yaml | helm upgrade -i traefik traefik --repo https://traefik.github.io/charts --version 43.4.0 -n traefik --create-namespace -f host-cluster/2-gateway/values.yaml -f -
kubectl get svc traefik -n traefik
```

### F. The names in Route 53

```bash
aws elbv2 wait load-balancer-available --names tenant-lab-eks
LB=$(aws elbv2 describe-load-balancers --names tenant-lab-eks --query 'LoadBalancers[0].[DNSName,CanonicalHostedZoneId]' --output text)
aws cloudformation deploy --stack-name tenant-lab-dns --template-file eks/dns.yaml --parameter-overrides HostedZoneId=$ZONE LoadBalancerDns=$(echo $LB | awk '{print $1}') LoadBalancerZone=$(echo $LB | awk '{print $2}')
```

### G. The rest

Continue with steps 3 to 6 of the [main README](../README.md), with these changes:

- Use your own long passwords. These pages are on the internet.
- In step 5, add `-f eks/platform-values.yaml` at the end of the helm command.
- In step 6, keep `./eks/port-forward.sh` running in a second terminal.

Then open `https://tenant-a.your-domain.com/ask?q=Hello`.

## Part 2: A real GPU

You need an AWS quota of at least 4 vCPUs for "Running On-Demand G and VT instances".

```bash
kubectl delete deployment vllm -n ai-platform
helm uninstall gpu-operator -n gpu-operator
kubectl delete crd clusterpolicies.nvidia.com computedomains.resource.nvidia.com --ignore-not-found
kubectl label node --all run.ai/simulated-gpu-node-pool-
eksctl scale nodegroup --cluster tenant-lab-eks --name gpu --nodes 1
helm upgrade -i gpu-operator gpu-operator --repo https://helm.ngc.nvidia.com/nvidia --version v26.7.3 -n gpu-operator -f eks/gpu-operator-values.yaml
kubectl apply -f eks/vllm-gpu.yaml
kubectl rollout status deployment/vllm -n ai-platform --timeout=20m
```

## Delete everything on AWS

First run `kubectl config current-context` and check that it names `tenant-lab-eks`. One command below deletes every disk claim in the cluster. The load balancer and the disks must go before the cluster.

```bash
aws cloudformation delete-stack --stack-name tenant-lab-dns
kubectl delete -f host-cluster/5-vcluster-platform/tenants.yaml
helm uninstall traefik -n traefik
aws elbv2 wait load-balancers-deleted --names tenant-lab-eks
kubectl delete namespace tenant-a tenant-b ai-platform monitoring
kubectl delete pvc --all -A
kubectl get pv
```

Wait until `kubectl get pv` shows nothing. Then:

```bash
eksctl delete cluster --name tenant-lab-eks --region us-west-2 --disable-nodegroup-eviction --wait
aws cloudformation delete-stack --stack-name tenant-lab-cert
aws elbv2 describe-load-balancers --query 'LoadBalancers[].LoadBalancerName'
aws ec2 describe-volumes --filters Name=status,Values=available --query 'Volumes[].VolumeId'
```

The last two commands show what is left. `tenant-lab-eks` must not be in the list, and there must be no disks from this lab.
