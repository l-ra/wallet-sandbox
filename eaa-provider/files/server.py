#!/usr/bin/env python3
"""Vrátí jméno a příjmení z ověřeného PID. Hodnoty PID neloguje."""
from __future__ import annotations

import json
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def claims_from_pid(payload: dict) -> dict[str, str] | None:
    for credential in payload.get("credentials") or []:
        if "pid" not in str(credential.get("id") or ""):
            continue
        for values in credential.get("values") or []:
            given = values.get("given_name")
            family = values.get("family_name")
            if given and family:
                return {"given_name": given, "family_name": family}
    return None


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A003
        # Výchozí access log by nesl jen cestu; vlastní záznam níže nese
        # výsledek a tvar credentials bez hodnot PID.
        return

    def log_result(self, status: int, detail: str = "") -> None:
        print(f"{self.command} {self.path} {status} {detail}".rstrip(), flush=True)

    def do_GET(self) -> None:  # noqa: N802
        if self.path == "/health":
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.end_headers()
            self.wfile.write(b"ok")
            return
        self.send_response(404)
        self.end_headers()

    def do_POST(self) -> None:  # noqa: N802
        if self.path != "/claims":
            self.send_response(404)
            self.end_headers()
            return
        length = int(self.headers.get("Content-Length", "0"))
        raw = self.rfile.read(length)
        try:
            payload = json.loads(raw.decode())
        except (UnicodeDecodeError, json.JSONDecodeError):
            self.send_response(400)
            self.end_headers()
            return
        session = payload.get("session")
        config_id = payload.get("credential_configuration_id")
        claims = claims_from_pid(payload)
        shape = [
            (c.get("id"), [sorted(v.keys()) for v in c.get("values") or []
                           if isinstance(v, dict)])
            for c in payload.get("credentials") or [] if isinstance(c, dict)
        ]
        if not session or not config_id or claims is None:
            self.log_result(404, f"config={config_id} credentials={shape}")
            self.send_response(404)
            self.end_headers()
            return
        self.log_result(200, f"config={config_id} credentials={shape}")
        body = json.dumps({"session": session, config_id: claims}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    ThreadingHTTPServer(("0.0.0.0", 8080), Handler).serve_forever()


if __name__ == "__main__":
    main()
