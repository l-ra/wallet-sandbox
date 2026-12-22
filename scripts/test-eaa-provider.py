#!/usr/bin/env python3
"""Lokální test attribute provideru bez clusteru a bez výpisu PID."""
from __future__ import annotations

import importlib.util
import json
import threading
import urllib.error
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("eaa_server", ROOT / "eaa-provider" / "files" / "server.py")
module = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(module)


def main() -> int:
    server = ThreadingHTTPServer(("127.0.0.1", 0), module.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    host, port = server.server_address
    try:
        with urllib.request.urlopen(f"http://{host}:{port}/health", timeout=5) as resp:
            assert resp.status == 200
        body = json.dumps(
            {
                "session": "session-1",
                "credential_configuration_id": "sandbox-membership",
                "credentials": [
                    {
                        "id": "pid",
                        "values": [{"given_name": "Petr", "family_name": "Svoboda"}],
                    }
                ],
            }
        ).encode()
        req = urllib.request.Request(
            f"http://{host}:{port}/claims",
            data=body,
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=5) as resp:
            payload = json.load(resp)
        assert payload["session"] == "session-1"
        assert payload["sandbox-membership"]["given_name"] == "Petr"
        missing = urllib.request.Request(
            f"http://{host}:{port}/claims",
            data=json.dumps({"session": "session-1", "credential_configuration_id": "sandbox-membership"}).encode(),
            method="POST",
            headers={"Content-Type": "application/json"},
        )
        try:
            urllib.request.urlopen(missing, timeout=5)
            raise SystemExit("Provider měl odmítnout žádost bez PID.")
        except urllib.error.HTTPError as exc:
            assert exc.code == 404
    finally:
        server.shutdown()
    print("Attribute provider vrací jméno z PID a bez PID odpovídá 404.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
