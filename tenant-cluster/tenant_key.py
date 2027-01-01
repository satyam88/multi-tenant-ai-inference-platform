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
