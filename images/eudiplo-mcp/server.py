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
import hmac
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

VERSION = "0.1.0"
OPENAPI_PATH = Path(os.environ.get("OPENAPI_PATH", Path(__file__).with_name("openapi.json")))
EUDIPLO_API_URL = os.environ.get("EUDIPLO_API_URL", "https://eudiplo-api.sandbox.walletmap.eu").rstrip("/")
CLIENT_ID = os.environ.get("EUDIPLO_CLIENT_ID", "")
CLIENT_SECRET = os.environ.get("EUDIPLO_CLIENT_SECRET", "")
MCP_BEARER_TOKEN = os.environ.get("MCP_BEARER_TOKEN", "")
PORT = int(os.environ.get("PORT", "8080"))
MAX_BODY = 8 * 1024 * 1024
PROTOCOL_VERSIONS = ("2025-03-26", "2024-11-05")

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

    def _send(self, status: int, body: bytes, content_type: str = "application/json") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _authorized(self) -> bool:
        if not MCP_BEARER_TOKEN:
            return False
        header = self.headers.get("Authorization", "")
        return hmac.compare_digest(header, f"Bearer {MCP_BEARER_TOKEN}")

    def do_GET(self) -> None:
        if self.path.split("?")[0] == "/health":
            self._send(200, json.dumps({"status": "ok", "tools": len(TOOLS), "version": VERSION}).encode())
        elif self.path.split("?")[0] == "/":
            self._send(200, json.dumps({
                "name": "eudiplo-mcp",
                "description": "MCP server for the EUDIPLO management API. POST JSON-RPC to /mcp with a bearer token.",
                "tools": len(TOOLS),
            }).encode())
        else:
            self._send(404, b'{"error":"not found"}')

    def do_POST(self) -> None:
        if self.path.split("?")[0] != "/mcp":
            self._send(404, b'{"error":"not found"}')
            return
        if not self._authorized():
            self._send(401, b'{"error":"unauthorized"}')
            return
        length = int(self.headers.get("Content-Length") or 0)
        if length <= 0 or length > MAX_BODY:
            self._send(400, b'{"error":"invalid body size"}')
            return
        try:
            payload = json.loads(self.rfile.read(length))
        except json.JSONDecodeError:
            self._send(400, b'{"jsonrpc":"2.0","id":null,"error":{"code":-32700,"message":"Parse error"}}')
            return
        if isinstance(payload, list):
            responses = [r for r in (handle_rpc(item) for item in payload) if r is not None]
            if not responses:
                self._send(202, b"")
                return
            self._send(200, json.dumps(responses).encode())
            return
        response = handle_rpc(payload)
        if response is None:
            self._send(202, b"")
            return
        self._send(200, json.dumps(response).encode())


def main() -> None:
    print(f"eudiplo-mcp {VERSION}: {len(TOOLS)} tools, listening on {PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
