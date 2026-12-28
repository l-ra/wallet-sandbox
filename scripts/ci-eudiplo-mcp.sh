#!/usr/bin/env bash
# Připraví bearer token MCP serveru a po nasazení ověří živé MCP.
# Hodnoty secretů se nevypisují.
set -euo pipefail
namespace=${NAMESPACE:-edw-sbx}
command=${1:-}
case "$command" in
  prepare)
    if [[ -z $(kubectl -n "$namespace" get secret eudiplo-sandbox-tenant --ignore-not-found -o name) ]]; then
      printf 'Chybí Secret eudiplo-sandbox-tenant; MCP se nenasadí.\n' >&2
      exit 1
    fi
    if [[ -z $(kubectl -n "$namespace" get secret eudiplo-mcp-auth --ignore-not-found -o name) ]]; then
      token=$(head -c 32 /dev/urandom | base64 | tr -d '\n=' | tr '+/' '-_')
      kubectl -n "$namespace" create secret generic eudiplo-mcp-auth --from-literal=token="$token" >/dev/null
      printf 'Secret eudiplo-mcp-auth založen. Hodnota se nevypisuje.\n'
    else
      printf 'Secret eudiplo-mcp-auth už existuje.\n'
    fi
    ;;
  verify)
    kubectl -n "$namespace" rollout status deployment/eudiplo-mcp --timeout=5m
    token=$(kubectl -n "$namespace" get secret eudiplo-mcp-auth -o jsonpath='{.data.token}' | base64 -d)
    MCP_TOKEN="$token" python3 - <<'PY'
import json, os, time, urllib.error, urllib.request
url = "https://eudiplo-mcp.sandbox.walletmap.eu/mcp"
def rpc(method, params=None):
    body = json.dumps({"jsonrpc": "2.0", "id": 1, "method": method, "params": params or {}}).encode()
    req = urllib.request.Request(url, data=body, method="POST", headers={
        "Authorization": "Bearer " + os.environ["MCP_TOKEN"],
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    })
    with urllib.request.urlopen(req, timeout=60) as resp:
        return json.load(resp)
for attempt in range(30):
    try:
        init = rpc("initialize", {"protocolVersion": "2025-03-26", "capabilities": {}, "clientInfo": {"name": "ci-verify", "version": "1"}})
        assert init["result"]["serverInfo"]["name"] == "eudiplo-mcp", init
        tools = rpc("tools/list")["result"]["tools"]
        assert len(tools) == 180, len(tools)
        names = {t["name"] for t in tools}
        assert "app_controller_get_version" in names
        call = rpc("tools/call", {"name": "app_controller_get_version", "arguments": {}})
        assert not call["result"].get("isError"), call
        break
    except (urllib.error.URLError, AssertionError):
        if attempt == 29:
            raise
        time.sleep(10)
print(f"MCP ověřeno: initialize ok, {len(tools)} nástrojů, read-only volání ok.")
PY
    ;;
  *)
    printf 'Neznámý příkaz. Použijte prepare nebo verify.\n' >&2
    exit 1
    ;;
esac
