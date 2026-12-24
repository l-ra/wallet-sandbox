#!/usr/bin/env python3
"""Ověří listový alias Wallet Provideru a důvěru Trust Validatoru. Tajné hodnoty nevypisuje."""
from __future__ import annotations

import base64
import importlib.util
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.request
from pathlib import Path

NAMESPACE = os.environ.get("NAMESPACE", "edw-sbx")
WALLET_PROVIDER_CA_URL = "https://trust.sandbox.walletmap.eu/wallet-provider-ca.pem"


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def load_stage04():
    spec = importlib.util.spec_from_file_location(
        "ci_stage04", Path(__file__).resolve().parent / "ci-stage04.py"
    )
    if spec is None or spec.loader is None:
        fail("Skript etapy 04 se nepodařilo načíst.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def http_json(url: str, data: bytes | None = None, headers: dict[str, str] | None = None) -> tuple[int, bytes]:
    request = urllib.request.Request(
        url, data=data, headers=headers or {}, method="POST" if data is not None else "GET"
    )
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def pem_from_der(der: bytes) -> str:
    body = base64.b64encode(der).decode("ascii")
    lines = "\n".join(body[i : i + 64] for i in range(0, len(body), 64))
    return f"-----BEGIN CERTIFICATE-----\n{lines}\n-----END CERTIFICATE-----\n"


def export_leaf(stage04, password: str, work: Path) -> bytes:
    jks = stage04.load_wallet_keystore(password, work)
    if jks is None:
        fail("Keystore Wallet Provideru v clusteru chybí.")
    count = stage04.alias_certificate_count(jks, password, "wallet-provider")
    if count != 1:
        jks.unlink(missing_ok=True)
        fail(f"Alias wallet-provider má {count} certifikátů, očekává se 1.")
    leaf = work / "wallet-provider-leaf.der"
    exported = subprocess.run(
        [
            "keytool",
            "-exportcert",
            "-alias",
            "wallet-provider",
            "-keystore",
            str(jks),
            "-storetype",
            "JKS",
            "-storepass",
            password,
            "-file",
            str(leaf),
        ],
        capture_output=True,
        text=True,
    )
    jks.unlink(missing_ok=True)
    if exported.returncode or not leaf.is_file():
        fail("Listový certifikát aliasu wallet-provider se nepodařilo vyexportovat. Hodnota se nevypisuje.")
    der = leaf.read_bytes()
    leaf.unlink(missing_ok=True)
    return der


def verify_leaf_against_ca(leaf_der: bytes) -> None:
    status, payload = http_json(WALLET_PROVIDER_CA_URL)
    if status != 200:
        fail(f"Veřejný certifikát Wallet Provider CA vrátil HTTP {status}.")
    with tempfile.TemporaryDirectory() as tmp:
        leaf = Path(tmp) / "leaf.pem"
        ca = Path(tmp) / "ca.pem"
        leaf.write_text(pem_from_der(leaf_der))
        ca.write_bytes(payload)
        verified = subprocess.run(
            ["openssl", "verify", "-partial_chain", "-CAfile", str(ca), str(leaf)],
            capture_output=True,
            text=True,
        )
        if verified.returncode:
            fail("Listový certifikát Wallet Provideru neověřuje Wallet Provider CA.")
    print("Alias wallet-provider má 1 certifikát a list ověřuje Wallet Provider CA.")


def post_trust(leaf_der: bytes) -> None:
    local_port = "18081"
    process = subprocess.Popen(
        ["kubectl", "-n", NAMESPACE, "port-forward", "svc/trust-validator", f"{local_port}:8080"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        ready = False
        for _ in range(30):
            if process.poll() is not None:
                fail("Port-forward na Trust Validator skončil. Služba se nerestartovala.")
            try:
                urllib.request.urlopen(f"http://127.0.0.1:{local_port}/actuator/health", timeout=2)
                ready = True
                break
            except Exception:
                time.sleep(1)
        if not ready:
            fail("Trust Validator přes port-forward neodpověděl na /actuator/health.")
        body = json.dumps(
            {
                "chain": [base64.b64encode(leaf_der).decode("ascii")],
                "verificationContext": "WalletProviderAttestation",
            }
        ).encode()
        status, payload = http_json(
            f"http://127.0.0.1:{local_port}/trust",
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
        )
        parsed: dict = {}
        if payload:
            try:
                loaded = json.loads(payload.decode())
                if isinstance(loaded, dict):
                    parsed = loaded
            except json.JSONDecodeError:
                parsed = {}
        if status != 200 or "trusted" not in parsed:
            fail(
                "ABCA dotaz WalletProviderAttestation s listem Wallet Provideru "
                f"vrátil HTTP {status}. Tělo odpovědi se nevypisuje."
            )
        trusted = bool(parsed.get("trusted"))
        print(
            "ABCA dotaz WalletProviderAttestation s listovým certifikátem Wallet Provideru "
            f"vrátil HTTP 200, trusted={trusted}."
        )
        if not trusted:
            fail("Trust Validator nepřijal listový certifikát Wallet Provideru jako důvěryhodný.")
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()


def main() -> int:
    stage04 = load_stage04()
    work = Path(os.environ.get("RUNNER_TEMP") or tempfile.mkdtemp(prefix="wallet-leaf-verify-"))
    password = stage04.stored_keystore_password(
        "wallet-provider-env", "SIGNINGKEY_KEYSTOREPASSWORD", "wallet-provider-keystore"
    )
    if not password:
        fail("Heslo keystore Wallet Provideru v clusteru chybí. Hodnota se nevypisuje.")
    leaf_der = export_leaf(stage04, password, work)
    verify_leaf_against_ca(leaf_der)
    post_trust(leaf_der)
    print(
        "Wallet Provider publikuje listový řetězec a Trust Validator list přijímá. "
        "Certifikáty ani tajné hodnoty se nevypisují."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
