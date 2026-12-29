#!/usr/bin/env python3
"""MCP server for the EUDIPLO management API.

Tools are generated from a pinned OpenAPI snapshot (openapi.json, EUDIPLO
11.3.0): every management operation becomes one MCP tool with an English
description, input schema, example and MCP annotations. The server speaks
MCP streamable HTTP (JSON-RPC over POST /mcp), is protected by a bearer
token, and authenticates to EUDIPLO with OAuth2 client credentials.
Only the Python standard library is used.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import html
import secrets
import json
import os
import re
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

VERSION = "0.2.1"
OPENAPI_PATH = Path(os.environ.get("OPENAPI_PATH", Path(__file__).with_name("openapi.json")))
EUDIPLO_API_URL = os.environ.get("EUDIPLO_API_URL", "https://eudiplo-api.sandbox.walletmap.eu").rstrip("/")
CLIENT_ID = os.environ.get("EUDIPLO_CLIENT_ID", "")
CLIENT_SECRET = os.environ.get("EUDIPLO_CLIENT_SECRET", "")
MCP_BEARER_TOKEN = os.environ.get("MCP_BEARER_TOKEN", "")
PORT = int(os.environ.get("PORT", "8080"))
MAX_BODY = 8 * 1024 * 1024
PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05", "2025-06-18")
PUBLIC_BASE_URL = os.environ.get("PUBLIC_BASE_URL", "https://eudiplo-mcp.sandbox.walletmap.eu").rstrip("/")
RESOURCE_URL = PUBLIC_BASE_URL + "/mcp"
OAUTH_SCOPE = "mcp"
ACCESS_TOKEN_TTL = 3600
REFRESH_TOKEN_TTL = 30 * 24 * 3600
CODE_TTL = 300

# Minimal OAuth 2.1 authorization server state (in memory). The operator
# approves authorization requests with the static bearer token, which also
# serves as the HMAC signing key for issued JWT access/refresh tokens, so
# tokens survive restarts while client registrations and codes do not.
OAUTH_CLIENTS: dict[str, dict] = {}
OAUTH_CODES: dict[str, dict] = {}
OAUTH_LOCK = threading.Lock()


def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()


def _b64url_decode(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def issue_jwt(kind: str, client_id: str, ttl: int) -> str:
    now = int(time.time())
    header = {"alg": "HS256", "typ": "JWT"}
    claims = {
        "iss": PUBLIC_BASE_URL,
        "sub": "operator",
        "aud": RESOURCE_URL,
        "client_id": client_id,
        "scope": OAUTH_SCOPE,
        "token_type": kind,
        "iat": now,
        "exp": now + ttl,
        "jti": uuid.uuid4().hex,
    }
    signing_input = _b64url(json.dumps(header).encode()) + "." + _b64url(json.dumps(claims).encode())
    signature = hmac.new(MCP_BEARER_TOKEN.encode(), signing_input.encode(), hashlib.sha256).digest()
    return signing_input + "." + _b64url(signature)


def verify_jwt(token: str, kind: str) -> dict | None:
    if not MCP_BEARER_TOKEN or token.count(".") != 2:
        return None
    signing_input, _, signature = token.rpartition(".")
    expected = hmac.new(MCP_BEARER_TOKEN.encode(), signing_input.encode(), hashlib.sha256).digest()
    try:
        if not hmac.compare_digest(_b64url_decode(signature), expected):
            return None
        claims = json.loads(_b64url_decode(signing_input.split(".")[1]))
    except Exception:
        return None
    if claims.get("iss") != PUBLIC_BASE_URL or claims.get("aud") != RESOURCE_URL:
        return None
    if claims.get("token_type") != kind or claims.get("exp", 0) < time.time():
        return None
    if OAUTH_SCOPE not in str(claims.get("scope", "")).split():
        return None
    return claims


# Curated guidance per tag, prepended to generated tool descriptions so a
# model understands where an operation belongs and what to check first.
TAG_GUIDANCE = {
    "App": "Service metadata. Start here to confirm the EUDIPLO version.",
    "Authentication": "OAuth2 caller identity. The MCP server already holds a tenant client token; these tools only inspect it.",
    "Tenant": "Tenant administration. The sandbox tenant is 'sandbox'. Deleting a tenant removes all of its configuration and data.",
    "Client": "OAuth2 clients of the tenant. Client secrets are shown once at creation; store them immediately and never log them.",
    "User": "Users of the tenant administration.",
    "Issuer": "Credential issuer configuration and issuance: credential configurations, offers, issuance sessions and deferred issuance. Configure a credential before creating offers for wallets.",
    "Verifier": "Verifier (relying party) presentation configuration and sessions: DCQL presentation configs, presentation requests and their results.",
    "Session": "Issuance and presentation sessions. Poll a session to follow wallet interaction; session payloads can contain personal data, handle with care.",
    "Session Events": "Events emitted during sessions.",
    "Key Chain": "Signing/access key chains of the tenant, including import of PEM keys and certificates. Private key material must never be logged or echoed back.",
    "Secrets": "Tenant secrets referenced by configurations. Values are write-oriented; avoid reading secrets unless necessary and never log them.",
    "Trust": "Trust configuration: trusted authorities, LoTE/trust lists and registration certificates used to verify issuers and relying parties.",
    "EUDI Hub": "Registration with an EUDI Hub compatible registrar: organizations, access certificates and registration certificates.",
    "status-lists": "Token status lists for revocation/suspension of issued credentials.",
    "status-list-config": "Configuration of status list signing and allocation.",
    "Configuration portability": "Export/import of tenant configuration bundles. Exports can contain sensitive material; treat them as secrets.",
    "Tenant export": "Full tenant export. Treat the result as sensitive.",
    "Cache Management": "Operational caches (trust lists, metadata). Clearing a cache forces a refresh on next use.",
    "Event Register": "Tamper-evident register of management events.",
    "Audit Log": "Audit log search and retention for management actions.",
    "Webhook Events": "Webhook delivery events for session notifications.",
    "Storage": "File storage of the tenant (uploads referenced by configurations).",
}


def load_openapi() -> dict:
    return json.loads(OPENAPI_PATH.read_text())


def resolve_ref(spec: dict, schema, depth: int = 0):
    """Inline local $refs with a depth cap so schemas stay self-contained."""
    if depth > 6 or not isinstance(schema, dict):
        return schema
    if "$ref" in schema:
        ref = schema["$ref"]
        if ref.startswith("#/components/schemas/"):
            name = ref.rsplit("/", 1)[-1]
            target = spec.get("components", {}).get("schemas", {}).get(name)
            if target is not None:
                merged = dict(resolve_ref(spec, target, depth + 1))
                for key, value in schema.items():
                    if key != "$ref":
                        merged[key] = value
                return merged
        return {"type": "object", "description": f"See OpenAPI schema {ref}"}
    out = {}
    for key, value in schema.items():
        if key in ("example", "examples"):
            continue
        if isinstance(value, dict):
            out[key] = resolve_ref(spec, value, depth + 1)
        elif isinstance(value, list):
            out[key] = [resolve_ref(spec, item, depth + 1) if isinstance(item, dict) else item for item in value]
        else:
            out[key] = value
    return out


def tool_name(operation_id: str) -> str:
    name = re.sub(r"[^A-Za-z0-9]+", "_", operation_id).strip("_")
    name = re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", name).lower()
    return name[:128]


def example_for(schema) -> object:
    if not isinstance(schema, dict):
        return None
    if "example" in schema:
        return schema["example"]
    if "default" in schema:
        return schema["default"]
    if "enum" in schema and schema["enum"]:
        return schema["enum"][0]
    kind = schema.get("type")
    if kind == "object" or "properties" in schema:
        return {k: example_for(v) for k, v in list(schema.get("properties", {}).items())[:6]}
    if kind == "array":
        return [example_for(schema.get("items", {}))]
    if kind == "integer" or kind == "number":
        return 1
    if kind == "boolean":
        return True
    if schema.get("format") == "date-time":
        return "2026-12-29T00:00:00Z"
    return "string"


def build_tools(spec: dict) -> tuple[list[dict], dict[str, dict]]:
    tools: list[dict] = []
    operations: dict[str, dict] = {}
    for path, methods in sorted(spec["paths"].items()):
        for method, op in methods.items():
            if method not in ("get", "post", "put", "patch", "delete"):
                continue
            name = tool_name(op.get("operationId") or f"{method}_{path}")
            tag = (op.get("tags") or ["EUDIPLO"])[0]
            summary = op.get("summary") or name
            description = op.get("description") or ""
            destructive = method == "delete" or any(
                word in name for word in ("delete", "remove", "revoke", "clear", "purge")
            )
            read_only = method == "get"
            properties: dict = {}
            required: list[str] = []
            example_args: dict = {}
            for param in op.get("parameters", []):
                schema = resolve_ref(spec, param.get("schema", {"type": "string"}))
                schema = dict(schema)
                note = f"({param['in']} parameter)"
                schema["description"] = ((param.get("description") or param["name"]) + " " + note).strip()
                properties[param["name"]] = schema
                if param.get("required"):
                    required.append(param["name"])
                    example_args[param["name"]] = example_for(schema)
            body_content = (op.get("requestBody") or {}).get("content", {})
            body_kind = None
            if body_content:
                if "application/json" in body_content:
                    body_kind = "json"
                elif "multipart/form-data" in body_content:
                    body_kind = "multipart"
                elif "application/x-www-form-urlencoded" in body_content:
                    body_kind = "form"
                else:
                    body_kind = next(iter(body_content))
                media = body_content.get("application/json") or next(iter(body_content.values()))
                body_schema = resolve_ref(spec, media.get("schema", {"type": "object"}))
                if body_kind == "multipart":
                    properties["file_base64"] = {
                        "type": "string",
                        "description": "Base64-encoded file content to upload (multipart form field 'file').",
                    }
                    properties["filename"] = {
                        "type": "string",
                        "description": "File name for the upload.",
                    }
                    required += ["file_base64", "filename"]
                    example_args.update({"file_base64": "aGVsbG8=", "filename": "file.txt"})
                else:
                    properties["body"] = body_schema
                    if (op.get("requestBody") or {}).get("required"):
                        required.append("body")
                    example_args["body"] = example_for(body_schema)
            lines = [
                f"[{tag}] {summary}.",
                TAG_GUIDANCE.get(tag, ""),
                description,
                f"Calls {method.upper()} {path} on the EUDIPLO management API (tenant client authentication is handled by this MCP server).",
            ]
            if destructive:
                lines.append("DESTRUCTIVE: this operation deletes or revokes data. Confirm the target id before calling and prefer a read tool first to verify what will be affected.")
            elif not read_only:
                lines.append("This operation changes EUDIPLO state. Verify identifiers with a read tool first when unsure.")
            if example_args:
                lines.append("Example arguments: " + json.dumps(example_args, ensure_ascii=False)[:600])
            tool = {
                "name": name,
                "title": summary,
                "description": "\n".join(line for line in lines if line),
                "inputSchema": {
                    "type": "object",
                    "properties": properties,
                    "required": required,
                    "additionalProperties": False,
                },
                "annotations": {
                    "title": summary,
                    "readOnlyHint": read_only,
                    "destructiveHint": destructive,
                    "idempotentHint": method in ("get", "put", "delete"),
                    "openWorldHint": True,
                },
            }
            tools.append(tool)
            operations[name] = {
                "method": method,
                "path": path,
                "parameters": op.get("parameters", []),
                "body_kind": body_kind,
            }
    tools.sort(key=lambda t: t["name"])
    return tools, operations


SPEC = load_openapi()
TOOLS, OPERATIONS = build_tools(SPEC)


class EudiploClient:
    def __init__(self) -> None:
        self._token = ""
        self._expires = 0.0
        self._lock = threading.Lock()

    def token(self) -> str:
        with self._lock:
            if self._token and time.time() < self._expires - 30:
                return self._token
            body = urllib.parse.urlencode(
                {
                    "grant_type": "client_credentials",
                    "client_id": CLIENT_ID,
                    "client_secret": CLIENT_SECRET,
                }
            ).encode()
            req = urllib.request.Request(
                f"{EUDIPLO_API_URL}/api/oauth2/token",
                data=body,
                method="POST",
                headers={"Content-Type": "application/x-www-form-urlencoded"},
            )
            with urllib.request.urlopen(req, timeout=30) as resp:
                payload = json.load(resp)
            self._token = payload["access_token"]
            self._expires = time.time() + float(payload.get("expires_in", 300))
            return self._token

    def call(self, operation: dict, arguments: dict) -> tuple[int, str, bytes]:
        path = operation["path"]
        query = {}
        for param in operation["parameters"]:
            value = arguments.get(param["name"])
            if value is None:
                continue
            if param["in"] == "path":
                path = path.replace("{" + param["name"] + "}", urllib.parse.quote(str(value), safe=""))
            elif param["in"] == "query":
                query[param["name"]] = value
        url = EUDIPLO_API_URL + path
        if query:
            url += "?" + urllib.parse.urlencode(query, doseq=True)
        data = None
        headers = {"Authorization": f"Bearer {self.token()}", "Accept": "application/json"}
        kind = operation["body_kind"]
        if kind == "json" and "body" in arguments:
            data = json.dumps(arguments["body"]).encode()
            headers["Content-Type"] = "application/json"
        elif kind == "form" and "body" in arguments:
            data = urllib.parse.urlencode(arguments["body"]).encode()
            headers["Content-Type"] = "application/x-www-form-urlencoded"
        elif kind == "multipart":
            boundary = "----eudiplo-mcp-" + uuid.uuid4().hex
            raw = base64.b64decode(arguments.get("file_base64", ""))
            filename = str(arguments.get("filename", "file")).replace('"', "")
            data = (
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
                "Content-Type: application/octet-stream\r\n\r\n"
            ).encode() + raw + f"\r\n--{boundary}--\r\n".encode()
            headers["Content-Type"] = f"multipart/form-data; boundary={boundary}"
        req = urllib.request.Request(url, data=data, method=operation["method"].upper(), headers=headers)
        try:
            with urllib.request.urlopen(req, timeout=60) as resp:
                return resp.status, resp.headers.get_content_type(), resp.read()
        except urllib.error.HTTPError as exc:
            return exc.code, exc.headers.get_content_type() if exc.headers else "text/plain", exc.read()


CLIENT = EudiploClient()


def call_tool(name: str, arguments: dict) -> dict:
    operation = OPERATIONS.get(name)
    if operation is None:
        return {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}
    try:
        status, content_type, raw = CLIENT.call(operation, arguments or {})
    except Exception as exc:  # network/auth failure; never leak secrets
        return {
            "content": [{"type": "text", "text": f"EUDIPLO request failed: {type(exc).__name__}"}],
            "isError": True,
        }
    if content_type.startswith("image/"):
        content = [{"type": "image", "data": base64.b64encode(raw).decode(), "mimeType": content_type}]
    elif content_type in ("application/zip", "application/octet-stream"):
        content = [{
            "type": "text",
            "text": json.dumps({
                "http_status": status,
                "content_type": content_type,
                "base64": base64.b64encode(raw).decode(),
            }),
        }]
    else:
        text = raw.decode("utf-8", "replace")
        content = [{"type": "text", "text": text if text else json.dumps({"http_status": status})}]
    return {"content": content, "isError": status >= 400}


def handle_rpc(payload: dict) -> dict | None:
    method = payload.get("method", "")
    request_id = payload.get("id")
    params = payload.get("params") or {}
    if method.startswith("notifications/"):
        return None
    if method == "initialize":
        requested = params.get("protocolVersion", PROTOCOL_VERSIONS[0])
        version = requested if requested in PROTOCOL_VERSIONS else PROTOCOL_VERSIONS[0]
        result = {
            "protocolVersion": version,
            "capabilities": {"tools": {"listChanged": False}},
            "serverInfo": {"name": "eudiplo-mcp", "title": "EUDIPLO Management MCP", "version": VERSION},
            "instructions": (
                "Tools wrap the complete EUDIPLO 11.3.0 management API (tenant 'sandbox'). "
                "Each tool description names its area, HTTP operation and an example. "
                "Prefer read tools to verify identifiers before write or destructive calls. "
                "Never log secrets, private keys or personal data returned by tools."
            ),
        }
    elif method == "ping":
        result = {}
    elif method == "tools/list":
        result = {"tools": TOOLS}
    elif method == "tools/call":
        result = call_tool(params.get("name", ""), params.get("arguments") or {})
    else:
        return {
            "jsonrpc": "2.0",
            "id": request_id,
            "error": {"code": -32601, "message": f"Method not found: {method}"},
        }
    return {"jsonrpc": "2.0", "id": request_id, "result": result}


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, fmt, *args):  # keep logs free of payloads/secrets
        print(f"{self.command} {self.path.split('?')[0]}", flush=True)

    def _send(self, status: int, body: bytes, content_type: str = "application/json", headers: dict | None = None) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        for key, value in (headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, status: int, payload: dict, headers: dict | None = None) -> None:
        self._send(status, json.dumps(payload).encode(), headers=headers)

    def _unauthorized(self) -> None:
        self._send_json(401, {"error": "unauthorized"}, headers={
            "WWW-Authenticate": (
                f'Bearer resource_metadata="{PUBLIC_BASE_URL}/.well-known/oauth-protected-resource", '
                f'scope="{OAUTH_SCOPE}"'
            ),
        })

    def _read_body(self) -> bytes:
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            return b""
        return self.rfile.read(length)

    def _authorized(self) -> bool:
        if not MCP_BEARER_TOKEN:
            return False
        header = self.headers.get("Authorization", "")
        if hmac.compare_digest(header, f"Bearer {MCP_BEARER_TOKEN}"):
            return True
        if header.startswith("Bearer "):
            return verify_jwt(header[7:].strip(), "access") is not None
        return False

    def do_GET(self) -> None:
        path = self.path.split("?")[0]
        if path == "/health":
            self._send_json(200, {"status": "ok", "tools": len(TOOLS), "version": VERSION})
        elif path == "/":
            self._send_json(200, {
                "name": "eudiplo-mcp",
                "description": "MCP server for the EUDIPLO management API. POST JSON-RPC to /mcp with a bearer token or OAuth 2.1 access token.",
                "tools": len(TOOLS),
            })
        elif path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            self._send_json(200, {
                "resource": RESOURCE_URL,
                "authorization_servers": [PUBLIC_BASE_URL],
                "scopes_supported": [OAUTH_SCOPE],
                "bearer_methods_supported": ["header"],
                "resource_name": "EUDIPLO Management MCP",
            })
        elif path in ("/.well-known/oauth-authorization-server", "/.well-known/openid-configuration"):
            self._send_json(200, {
                "issuer": PUBLIC_BASE_URL,
                "authorization_endpoint": PUBLIC_BASE_URL + "/oauth/authorize",
                "token_endpoint": PUBLIC_BASE_URL + "/oauth/token",
                "registration_endpoint": PUBLIC_BASE_URL + "/oauth/register",
                "response_types_supported": ["code"],
                "grant_types_supported": ["authorization_code", "refresh_token"],
                "code_challenge_methods_supported": ["S256"],
                "token_endpoint_auth_methods_supported": ["none", "client_secret_post"],
                "scopes_supported": [OAUTH_SCOPE],
            })
        elif path == "/oauth/authorize":
            self._authorize_form()
        elif path == "/mcp":
            if not self._authorized():
                self._unauthorized()
            else:
                self._send_json(405, {"error": "method not allowed"}, headers={"Allow": "POST"})
        else:
            self._send_json(404, {"error": "not found"})

    def _authorize_params(self, query: str) -> dict:
        params = {k: v[0] for k, v in urllib.parse.parse_qs(query).items()}
        return params

    def _registered_client(self, params: dict) -> dict | None:
        # RFC 6749 section 4.1.2.1: only a registered client with an
        # exactly matching redirect_uri may receive codes or errors.
        with OAUTH_LOCK:
            client = OAUTH_CLIENTS.get(params.get("client_id", ""))
        if client is None or params.get("redirect_uri", "") not in client["redirect_uris"]:
            return None
        return client

    def _authorize_error(self, params: dict, error: str, description: str) -> None:
        redirect_uri = params.get("redirect_uri", "")
        if self._registered_client(params) is not None:
            sep = "&" if "?" in redirect_uri else "?"
            location = redirect_uri + sep + urllib.parse.urlencode(
                {"error": error, "error_description": description, "state": params.get("state", "")}
            )
            self._send(302, b"", headers={"Location": location})
        else:
            self._send_json(400, {"error": error, "error_description": description})

    def _authorize_form(self, error: str = "") -> None:
        params = self._authorize_params(urllib.parse.urlparse(self.path).query)
        client = self._registered_client(params)
        if client is None:
            self._send_json(400, {"error": "invalid_client",
                                  "error_description": "Unknown client_id or redirect_uri is not registered for this client"})
            return
        if params.get("response_type") != "code" or not params.get("redirect_uri") or not params.get("client_id"):
            self._authorize_error(params, "invalid_request", "response_type=code, client_id and redirect_uri are required")
            return
        if params.get("code_challenge_method", "S256") != "S256" or not params.get("code_challenge"):
            self._authorize_error(params, "invalid_request", "PKCE with S256 is required")
            return
        resource = params.get("resource", RESOURCE_URL)
        if resource != RESOURCE_URL:
            self._authorize_error(params, "invalid_target", "Unknown resource")
            return
        hidden = "".join(
            f'<input type="hidden" name="{html.escape(k)}" value="{html.escape(v)}">'
            for k, v in params.items()
        )
        error_html = f'<p style="color:#b00">{html.escape(error)}</p>' if error else ""
        page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>EUDIPLO MCP authorization</title></head>
<body style="font-family:sans-serif;max-width:32rem;margin:3rem auto;padding:0 1rem">
<h1>EUDIPLO Management MCP</h1>
<p>Client <strong>{html.escape(client.get('client_name',''))}</strong>
(<code>{html.escape(params.get('client_id',''))}</code>) requests access; the
authorization code will be sent to
<code>{html.escape(urllib.parse.urlparse(params.get('redirect_uri','')).netloc)}</code>.
It requests access
(scope <code>{OAUTH_SCOPE}</code>) to all EUDIPLO management tools, including
write and destructive operations. Approve only if you started this yourself.</p>
{error_html}
<form method="post" action="/oauth/authorize">{hidden}
<label>Operator token<br><input type="password" name="operator_token" required
style="width:100%;padding:.5rem"></label>
<p><button type="submit" style="padding:.5rem 1.5rem">Authorize</button></p>
</form></body></html>"""
        self._send(200, page.encode(), "text/html; charset=utf-8")

    def _authorize_submit(self) -> None:
        form = {k: v[0] for k, v in urllib.parse.parse_qs(self._read_body().decode()).items()}
        if self._registered_client(form) is None:
            self._send_json(400, {"error": "invalid_client",
                                  "error_description": "Unknown client_id or redirect_uri is not registered for this client"})
            return
        token = form.pop("operator_token", "")
        if not MCP_BEARER_TOKEN or not hmac.compare_digest(token, MCP_BEARER_TOKEN):
            self.path = "/oauth/authorize?" + urllib.parse.urlencode(form)
            self._authorize_form("Invalid operator token.")
            return
        if form.get("response_type") != "code" or not form.get("redirect_uri") or not form.get("code_challenge"):
            self._authorize_error(form, "invalid_request", "Missing authorization parameters")
            return
        code = secrets.token_urlsafe(32)
        with OAUTH_LOCK:
            OAUTH_CODES[hashlib.sha256(code.encode()).hexdigest()] = {
                "client_id": form.get("client_id", ""),
                "redirect_uri": form["redirect_uri"],
                "code_challenge": form["code_challenge"],
                "scope": OAUTH_SCOPE,
                "resource": form.get("resource", RESOURCE_URL),
                "expires": time.time() + CODE_TTL,
            }
        sep = "&" if "?" in form["redirect_uri"] else "?"
        location = form["redirect_uri"] + sep + urllib.parse.urlencode(
            {"code": code, "state": form.get("state", "")}
        )
        self._send(302, b"", headers={"Location": location})

    def _register(self) -> None:
        try:
            payload = json.loads(self._read_body() or b"{}")
        except json.JSONDecodeError:
            self._send_json(400, {"error": "invalid_client_metadata"})
            return
        redirect_uris = payload.get("redirect_uris") or []
        if not redirect_uris or not all(
            isinstance(u, str) and (u.startswith("https://") or u.startswith("http://localhost"))
            for u in redirect_uris
        ):
            self._send_json(400, {"error": "invalid_redirect_uri"})
            return
        client_id = "mcp-" + uuid.uuid4().hex
        client = {
            "client_id": client_id,
            "client_name": str(payload.get("client_name", "MCP client"))[:200],
            "redirect_uris": redirect_uris,
            "grant_types": ["authorization_code", "refresh_token"],
            "response_types": ["code"],
            "token_endpoint_auth_method": "none",
            "scope": OAUTH_SCOPE,
        }
        with OAUTH_LOCK:
            OAUTH_CLIENTS[client_id] = client
        self._send_json(201, client)

    def _token(self) -> None:
        form = {k: v[0] for k, v in urllib.parse.parse_qs(self._read_body().decode()).items()}
        grant = form.get("grant_type", "")
        if form.get("resource") and form["resource"] != RESOURCE_URL:
            self._send_json(400, {"error": "invalid_target"})
            return
        if grant == "refresh_token":
            claims = verify_jwt(form.get("refresh_token", ""), "refresh")
            if claims is None:
                self._send_json(400, {"error": "invalid_grant"})
                return
            client_id = claims.get("client_id", "")
        elif grant == "authorization_code":
            code_hash = hashlib.sha256(form.get("code", "").encode()).hexdigest()
            with OAUTH_LOCK:
                record = OAUTH_CODES.pop(code_hash, None)
            verifier = form.get("code_verifier", "")
            challenge = _b64url(hashlib.sha256(verifier.encode()).digest()) if verifier else ""
            if (
                record is None
                or record["expires"] < time.time()
                or form.get("redirect_uri") != record["redirect_uri"]
                or (form.get("client_id") and form["client_id"] != record["client_id"])
                or not hmac.compare_digest(challenge, record["code_challenge"])
            ):
                self._send_json(400, {"error": "invalid_grant"})
                return
            client_id = record["client_id"]
        else:
            self._send_json(400, {"error": "unsupported_grant_type"})
            return
        self._send_json(200, {
            "access_token": issue_jwt("access", client_id, ACCESS_TOKEN_TTL),
            "token_type": "Bearer",
            "expires_in": ACCESS_TOKEN_TTL,
            "refresh_token": issue_jwt("refresh", client_id, REFRESH_TOKEN_TTL),
            "scope": OAUTH_SCOPE,
        }, headers={"Cache-Control": "no-store"})

    def do_POST(self) -> None:
        path = self.path.split("?")[0]
        if path == "/oauth/register":
            self._register()
            return
        if path == "/oauth/token":
            self._token()
            return
        if path == "/oauth/authorize":
            self._authorize_submit()
            return
        if path != "/mcp":
            self._send_json(404, {"error": "not found"})
            return
        if not self._authorized():
            self._unauthorized()
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            self._send_json(400, {"error": "invalid body size"})
            return
        try:
            payload = json.loads(self.rfile.read(length))
        except json.JSONDecodeError:
            self._send_json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            return
        if isinstance(payload, list):
            responses = [r for r in (handle_rpc(item) for item in payload) if r is not None]
            if not responses:
                self._send(202, b"")
                return
            self._send_json(200, responses)
            return
        response = handle_rpc(payload)
        if response is None:
            self._send(202, b"")
            return
        self._send_json(200, response)


def main() -> None:
    print(f"eudiplo-mcp {VERSION}: {len(TOOLS)} tools, listening on {PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
