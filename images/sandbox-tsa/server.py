#!/usr/bin/env python3
"""Interní RFC 3161 TSA sandboxu. Tajné hodnoty nevypisuje."""
from __future__ import annotations

import os
import subprocess
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

WORKDIR = Path(os.environ.get("TSA_WORKDIR", "/var/lib/sandbox-tsa"))
CNF = Path(os.environ.get("TSA_CNF", "/etc/sandbox-tsa/tsa.cnf"))
CERT = Path(os.environ.get("TSA_CERT", "/etc/sandbox-tsa/tsa.crt"))
KEY = Path(os.environ.get("TSA_KEY", "/etc/sandbox-tsa/tsa.key"))
CHAIN = Path(os.environ.get("TSA_CHAIN", "/etc/sandbox-tsa/chain.pem"))
PORT = int(os.environ.get("TSA_PORT", "3161"))


class Handler(BaseHTTPRequestHandler):
    def log_message(self, format: str, *args) -> None:  # noqa: A003
        return

    def do_GET(self) -> None:  # noqa: N802
        if self.path in ("/", "/health"):
            body = b"ok\n"
            self.send_response(200)
            self.send_header("Content-Type", "text/plain")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
            return
        self.send_error(404)

    def do_POST(self) -> None:  # noqa: N802
        length = int(self.headers.get("Content-Length", "0"))
        query = self.rfile.read(length)
        if not query:
            self.send_error(400)
            return
        WORKDIR.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=WORKDIR) as tmp:
            query_path = Path(tmp) / "query.tsq"
            reply_path = Path(tmp) / "reply.tsr"
            query_path.write_bytes(query)
            result = subprocess.run(
                [
                    "openssl",
                    "ts",
                    "-reply",
                    "-config",
                    str(CNF),
                    "-section",
                    "tsa_config",
                    "-queryfile",
                    str(query_path),
                    "-out",
                    str(reply_path),
                ],
                capture_output=True,
                text=True,
            )
            if result.returncode or not reply_path.exists():
                self.send_error(500)
                return
            body = reply_path.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", "application/timestamp-reply")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


def main() -> None:
    serial = WORKDIR / "tsa-serial"
    WORKDIR.mkdir(parents=True, exist_ok=True)
    if not serial.exists():
        serial.write_text("01\n")
    for required in (CNF, CERT, KEY, CHAIN):
        if not required.is_file():
            raise SystemExit("Chybí konfigurační soubor TSA. Tajné hodnoty se nevypisují.")
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()


if __name__ == "__main__":
    main()
