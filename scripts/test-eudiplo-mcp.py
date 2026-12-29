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

# OAuth 2.1 flow against the real HTTP handler.
import base64 as _b64
import hashlib as _hashlib
import urllib.request as _urlreq
import urllib.error as _urlerr
import urllib.parse as _urlparse

mcp_http = ThreadingHTTPServer(("127.0.0.1", 0), server.Handler)
threading.Thread(target=mcp_http.serve_forever, daemon=True).start()
base = f"http://127.0.0.1:{mcp_http.server_address[1]}"
server.PUBLIC_BASE_URL = base
server.RESOURCE_URL = base + "/mcp"


def http(method, path, body=None, headers=None, raw=False):
    data = body if raw or body is None else json.dumps(body).encode()
    req = _urlreq.Request(base + path, data=data, method=method,
                          headers={"Content-Type": "application/json", **(headers or {})})

    class NoRedirect(_urlreq.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None

    opener = _urlreq.build_opener(NoRedirect)
    try:
        with opener.open(req, timeout=10) as resp:
            return resp.status, dict(resp.headers), resp.read()
    except _urlerr.HTTPError as exc:
        return exc.code, dict(exc.headers), exc.read()


status, headers, _ = http("POST", "/mcp", {"jsonrpc": "2.0", "id": 1, "method": "ping"})
assert status == 401 and "resource_metadata=" in headers.get("Www-Authenticate", headers.get("WWW-Authenticate", "")), (status, headers)
status, _, body = http("GET", "/.well-known/oauth-protected-resource")
meta = json.loads(body)
assert status == 200 and meta["resource"] == base + "/mcp" and meta["authorization_servers"] == [base]
status, _, body = http("GET", "/.well-known/oauth-authorization-server")
as_meta = json.loads(body)
assert status == 200 and as_meta["code_challenge_methods_supported"] == ["S256"]
assert as_meta["registration_endpoint"] == base + "/oauth/register"
status, _, body = http("POST", "/oauth/register",
                       {"client_name": "Test", "redirect_uris": ["https://example.com/callback"]})
client = json.loads(body)
assert status == 201 and client["client_id"], body
verifier = "test-verifier-" + "x" * 40
challenge = _b64.urlsafe_b64encode(_hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
auth_q = _urlparse.urlencode({
    "response_type": "code", "client_id": client["client_id"],
    "redirect_uri": "https://example.com/callback", "state": "s1",
    "code_challenge": challenge, "code_challenge_method": "S256",
    "resource": base + "/mcp", "scope": "mcp",
})
status, _, body = http("GET", "/oauth/authorize?" + auth_q)
assert status == 200 and b"Operator token" in body and b"Test" in body and b"example.com" in body
# unregistered client_id and foreign redirect_uri are refused without redirect
bad_q = _urlparse.urlencode({
    "response_type": "code", "client_id": "mcp-unknown",
    "redirect_uri": "https://attacker.example/callback", "state": "s1",
    "code_challenge": challenge, "code_challenge_method": "S256",
    "resource": base + "/mcp", "scope": "mcp",
})
status, headers, body = http("GET", "/oauth/authorize?" + bad_q)
assert status == 400 and "Location" not in headers, (status, headers)
bad_form = {k: v[0] for k, v in _urlparse.parse_qs(bad_q).items()}
bad_form["operator_token"] = "test-token"
status, headers, body = http("POST", "/oauth/authorize", _urlparse.urlencode(bad_form).encode(),
                             {"Content-Type": "application/x-www-form-urlencoded"}, raw=True)
assert status == 400 and "Location" not in headers, (status, headers)
foreign_q = _urlparse.urlencode({
    "response_type": "code", "client_id": client["client_id"],
    "redirect_uri": "https://attacker.example/callback", "state": "s1",
    "code_challenge": challenge, "code_challenge_method": "S256",
    "resource": base + "/mcp", "scope": "mcp",
})
status, headers, body = http("GET", "/oauth/authorize?" + foreign_q)
assert status == 400 and "Location" not in headers, (status, headers)
foreign_form = {k: v[0] for k, v in _urlparse.parse_qs(foreign_q).items()}
foreign_form["operator_token"] = "test-token"
status, headers, body = http("POST", "/oauth/authorize", _urlparse.urlencode(foreign_form).encode(),
                             {"Content-Type": "application/x-www-form-urlencoded"}, raw=True)
assert status == 400 and "Location" not in headers, (status, headers)
form = _urlparse.parse_qs(auth_q)
form = {k: v[0] for k, v in form.items()}
form["operator_token"] = "wrong"
status, _, body = http("POST", "/oauth/authorize", _urlparse.urlencode(form).encode(),
                       {"Content-Type": "application/x-www-form-urlencoded"}, raw=True)
assert status == 200 and b"Invalid operator token" in body
form["operator_token"] = "test-token"
status, headers, _ = http("POST", "/oauth/authorize", _urlparse.urlencode(form).encode(),
                          {"Content-Type": "application/x-www-form-urlencoded"}, raw=True)
assert status == 302, status
location = headers.get("Location", "")
code = _urlparse.parse_qs(_urlparse.urlparse(location).query)["code"][0]
token_form = _urlparse.urlencode({
    "grant_type": "authorization_code", "code": code,
    "redirect_uri": "https://example.com/callback",
    "client_id": client["client_id"], "code_verifier": verifier,
    "resource": base + "/mcp",
}).encode()
status, _, body = http("POST", "/oauth/token", token_form,
                       {"Content-Type": "application/x-www-form-urlencoded"}, raw=True)
tokens = json.loads(body)
assert status == 200 and tokens["access_token"] and tokens["refresh_token"], body
status, _, body = http("POST", "/mcp", {"jsonrpc": "2.0", "id": 9, "method": "initialize",
                                        "params": {"protocolVersion": "2025-06-18"}},
                       {"Authorization": "Bearer " + tokens["access_token"]})
assert status == 200 and json.loads(body)["result"]["serverInfo"]["version"] == "0.2.1", body
# code is single-use, wrong audience rejected
status, _, _ = http("POST", "/oauth/token", token_form,
                    {"Content-Type": "application/x-www-form-urlencoded"}, raw=True)
assert status == 400
refresh_form = _urlparse.urlencode({"grant_type": "refresh_token",
                                    "refresh_token": tokens["refresh_token"]}).encode()
status, _, body = http("POST", "/oauth/token", refresh_form,
                       {"Content-Type": "application/x-www-form-urlencoded"}, raw=True)
assert status == 200 and json.loads(body)["access_token"]
print("OAuth 2.1 test prošel: discovery, DCR, PKCE, token, refresh, MCP initialize.")
