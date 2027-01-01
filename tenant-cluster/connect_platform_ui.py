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
