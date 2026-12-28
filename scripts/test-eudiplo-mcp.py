#!/usr/bin/env python3
"""Mock test MCP serveru EUDIPLO bez clusteru a bez tajných hodnot."""
import importlib.util
import json
import os
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

os.environ["MCP_BEARER_TOKEN"] = "test-token"
os.environ["EUDIPLO_CLIENT_ID"] = "sandbox-admin"
os.environ["EUDIPLO_CLIENT_SECRET"] = "test-secret"

calls = []


class MockEudiplo(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _reply(self, payload):
        body = json.dumps(payload).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        calls.append(("GET", self.path, self.headers.get("Authorization")))
        self._reply({"version": "11.3.0"})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length)
        calls.append(("POST", self.path, raw.decode()))
        if self.path == "/api/oauth2/token":
            assert "grant_type=client_credentials" in raw.decode()
            self._reply({"access_token": "mock-token", "expires_in": 300})
        else:
            self._reply({"ok": True})


mock = ThreadingHTTPServer(("127.0.0.1", 0), MockEudiplo)
threading.Thread(target=mock.serve_forever, daemon=True).start()
os.environ["EUDIPLO_API_URL"] = f"http://127.0.0.1:{mock.server_address[1]}"

spec = importlib.util.spec_from_file_location(
    "eudiplo_mcp", Path(__file__).parent.parent / "images/eudiplo-mcp/server.py"
)
server = importlib.util.module_from_spec(spec)
spec.loader.exec_module(server)

assert len(server.TOOLS) == 180, len(server.TOOLS)
names = [t["name"] for t in server.TOOLS]
assert len(set(names)) == 180
for tool in server.TOOLS:
    assert tool["description"], tool["name"]
    assert tool["inputSchema"]["type"] == "object"
    assert "readOnlyHint" in tool["annotations"]
destructive = [t for t in server.TOOLS if t["annotations"]["destructiveHint"]]
assert destructive and all("DESTRUCTIVE" in t["description"] for t in destructive)

init = server.handle_rpc({"jsonrpc": "2.0", "id": 1, "method": "initialize",
                          "params": {"protocolVersion": "2025-03-26"}})
assert init["result"]["serverInfo"]["name"] == "eudiplo-mcp"
listed = server.handle_rpc({"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
assert len(listed["result"]["tools"]) == 180
call = server.handle_rpc({"jsonrpc": "2.0", "id": 3, "method": "tools/call",
                          "params": {"name": "app_controller_get_version", "arguments": {}}})
assert not call["result"].get("isError"), call
assert "11.3.0" in call["result"]["content"][0]["text"]
assert any(c[0] == "GET" and c[2] == "Bearer mock-token" for c in calls)
print("Test MCP EUDIPLO prošel: 180 nástrojů, initialize, tools/list, tools/call.")
