#!/usr/bin/env python3
"""Připraví Secrets a schéma etapy 05. Tajné hodnoty nevypisuje."""
from __future__ import annotations

import base64
import json
import os
import secrets
import string
import subprocess
import sys
import tempfile
from pathlib import Path

NAMESPACE = "edw-sbx"
ALPHABET = string.ascii_letters + string.digits


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def kubectl(args: list[str], stdin: str | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(["kubectl", *args], input=stdin, capture_output=True, text=True)
    if check and result.returncode:
        fail("Příkaz kubectl selhal. Výstup se kvůli možným tajným hodnotám nevypisuje.")
    return result


def secret_exists(name: str) -> bool:
    result = kubectl(["-n", NAMESPACE, "get", "secret", name, "-o", "name"], check=False)
    return result.returncode == 0 and bool(result.stdout.strip())


def secret_bytes(name: str) -> dict[str, bytes]:
    result = kubectl(["-n", NAMESPACE, "get", "secret", name, "-o", "json"])
    payload = json.loads(result.stdout)
    return {key: base64.b64decode(value) for key, value in (payload.get("data") or {}).items()}


def secret_data(name: str) -> dict[str, str]:
    return {key: value.decode("utf-8", "surrogateescape") for key, value in secret_bytes(name).items()}


def apply_secret(name: str, literals: dict[str, str] | None = None, files: dict[str, Path] | None = None) -> None:
    payload = {
        "apiVersion": "v1",
        "kind": "Secret",
        "metadata": {"name": name, "namespace": NAMESPACE},
        "type": "Opaque",
        "data": {},
    }
    for key, value in (literals or {}).items():
        payload["data"][key] = base64.b64encode(value.encode()).decode()
    for key, path in (files or {}).items():
        payload["data"][key] = base64.b64encode(path.read_bytes()).decode()
    kubectl(["apply", "-f", "-"], stdin=json.dumps(payload))
    print(f"Kubernetes Secret {name} je založený. Obsah se nevypisuje.")


def rand(length: int) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def restore_pki(pki_dir: Path) -> None:
    if not secret_exists("sandbox-pki"):
        fail("Chybí Kubernetes Secret sandbox-pki. Nejprve spusťte workflow etapy 03.")
    data = secret_bytes("sandbox-pki")
    private = pki_dir / "private"
    public = pki_dir / "public"
    private.mkdir(parents=True, exist_ok=True)
    public.mkdir(parents=True, exist_ok=True)
    os.chmod(private, 0o700)
    for key, value in data.items():
        target = (private if key.endswith(".key") else public) / key
        target.write_bytes(value)
        os.chmod(target, 0o600 if key.endswith(".key") else 0o644)


def run(args: list[str]) -> None:
    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode:
        fail("Příprava klíčů selhala. Tajné hodnoty se nevypisují.")


def ensure_verifier_keystore(pki_dir: Path, work: Path) -> None:
    if secret_exists("rp-verifier-keys") and secret_exists("rp-verifier-env"):
        print("Keystore verifieru už existuje; klíče se znovu použijí.")
        return
    password = rand(32)
    jks = work / "verifier.jks"
    p12 = work / "verifier.p12"
    run(
        [
            "openssl",
            "pkcs12",
            "-export",
            "-inkey",
            str(pki_dir / "private" / "rp-verifier-access.key"),
            "-in",
            str(pki_dir / "public" / "rp-verifier-access.crt"),
            "-certfile",
            str(pki_dir / "public" / "wrpac-ca.crt"),
            "-name",
            "rp-verifier-access",
            "-out",
            str(p12),
            "-passout",
            f"pass:{password}",
        ]
    )
    run(
        [
            "keytool",
            "-importkeystore",
            "-srckeystore",
            str(p12),
            "-srcstoretype",
            "PKCS12",
            "-srcstorepass",
            password,
            "-destkeystore",
            str(jks),
            "-deststoretype",
            "JKS",
            "-deststorepass",
            password,
            "-alias",
            "rp-verifier-access",
            "-noprompt",
        ]
    )
    if not secret_exists("rp-verifier-keys"):
        apply_secret("rp-verifier-keys", files={"verifier.jks": jks})
    if not secret_exists("rp-verifier-env"):
        apply_secret(
            "rp-verifier-env",
            literals={
                "VERIFIER_ACCESS_CERTIFICATE_KEYSTORE_PASSWORD": password,
                "VERIFIER_ACCESS_CERTIFICATE_PASSWORD": password,
            },
        )


def ensure_tsa_material(pki_dir: Path, work: Path) -> None:
    if secret_exists("sandbox-tsa"):
        data = secret_bytes("sandbox-tsa")
        missing = [key for key in ("tsa.crt", "tsa.key", "chain.pem") if key not in data]
        if missing:
            fail("Secret sandbox-tsa nemá očekávané klíče. Tajné hodnoty se nevypisují.")
        print("Secret sandbox-tsa už existuje; TSA materiál se znovu použije.")
        return
    key = work / "tsa.key"
    csr = work / "tsa.csr"
    crt = work / "tsa.crt"
    chain = work / "chain.pem"
    ext = work / "tsa.ext"
    run(["openssl", "ecparam", "-name", "prime256v1", "-genkey", "-noout", "-out", str(key)])
    os.chmod(key, 0o600)
    run(
        [
            "openssl",
            "req",
            "-new",
            "-key",
            str(key),
            "-sha256",
            "-subj",
            "/C=CZ/O=Wallet Sandbox/CN=Wallet Sandbox TSA",
            "-out",
            str(csr),
        ]
    )
    ext.write_text(
        "\n".join(
            [
                "basicConstraints = critical, CA:FALSE",
                "keyUsage = critical, digitalSignature, nonRepudiation",
                "extendedKeyUsage = critical, timeStamping",
                "subjectKeyIdentifier = hash",
                "authorityKeyIdentifier = keyid:always,issuer",
                "",
            ]
        )
    )
    run(
        [
            "openssl",
            "x509",
            "-req",
            "-in",
            str(csr),
            "-sha256",
            "-days",
            "825",
            "-CA",
            str(pki_dir / "public" / "root.crt"),
            "-CAkey",
            str(pki_dir / "private" / "root.key"),
            "-CAcreateserial",
            "-extfile",
            str(ext),
            "-out",
            str(crt),
        ]
    )
    chain.write_bytes(crt.read_bytes() + (pki_dir / "public" / "root.crt").read_bytes())
    apply_secret("sandbox-tsa", files={"tsa.crt": crt, "tsa.key": key, "chain.pem": chain})


def ensure_registrar_material(pki_dir: Path) -> None:
    if not secret_exists("rp-registrar-trusted-cas"):
        apply_secret(
            "rp-registrar-trusted-cas",
            files={"pid-ca.crt": pki_dir / "public" / "pid-ca.crt"},
        )
    if not secret_exists("rp-registrar-wrprc"):
        apply_secret(
            "rp-registrar-wrprc",
            files={
                "wrprc-signer.key": pki_dir / "private" / "wrprc-signer.key",
                "wrprc-signer.crt": pki_dir / "public" / "wrprc-signer.crt",
            },
        )


def resolve_mariadb_pod() -> str:
    script = Path(__file__).with_name("resolve-statefulset-pod.py")
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--namespace",
            os.environ["MARIADB_NAMESPACE"],
            "--statefulset",
            os.environ["MARIADB_STATEFULSET"],
            "--kubeconfig",
            os.environ["KUBECONFIG"],
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        fail("Ready pod MariaDB StatefulSetu není dostupný.")
    return result.stdout.strip()


def apply_schema() -> None:
    creds = secret_data("rp-registrar-db")
    pod = resolve_mariadb_pod()
    sql = (Path(__file__).resolve().parents[1] / "rp-registrar" / "schema" / "relying_party_reg.sql").read_text()
    result = subprocess.run(
        [
            "kubectl",
            "-n",
            os.environ["MARIADB_NAMESPACE"],
            "exec",
            "-i",
            pod,
            "-c",
            os.environ["MARIADB_CONTAINER"],
            "--",
            "env",
            f"MYSQL_PWD={creds['password']}",
            "mariadb",
            "-u",
            creds["username"],
            "wallet_sandbox_rp_registrar",
        ],
        input=sql,
        capture_output=True,
        text=True,
    )
    if result.returncode:
        detail = (result.stderr or result.stdout or "").strip().splitlines()
        safe = []
        for line in detail[-8:]:
            lowered = line.lower()
            if any(token in lowered for token in ("password", "passwd", "secret", "mysql_pwd")):
                continue
            safe.append(line)
        if safe:
            print("Chyba SQL schématu bez tajných hodnot:", file=sys.stderr)
            for line in safe:
                print(line, file=sys.stderr)
        fail("Inicializace schématu registrátoru selhala. Tajné hodnoty se nevypisují.")
    print("Schéma databáze wallet_sandbox_rp_registrar je připravené.")


def require_env() -> None:
    needed = (
        "KUBECONFIG",
        "MARIADB_NAMESPACE",
        "MARIADB_STATEFULSET",
        "MARIADB_CONTAINER",
        "MARIADB_HOST",
        "MARIADB_PORT",
    )
    missing = [name for name in needed if not os.environ.get(name)]
    if missing:
        fail("Chybí " + ", ".join(missing) + ". Cíl se nemění.")


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "prepare-secrets":
        require_env()
        work = Path(os.environ.get("RUNNER_TEMP") or tempfile.mkdtemp(prefix="stage05-"))
        pki_dir = work / "pki"
        restore_pki(pki_dir)
        ensure_verifier_keystore(pki_dir, work)
        ensure_tsa_material(pki_dir, work)
        ensure_registrar_material(pki_dir)
        if not secret_exists("ejbca-env"):
            apply_secret("ejbca-env", literals={"TLS_SETUP_ENABLED": "simple"})
        print("Secrets etapy 05 jsou připravené. Tajné hodnoty se nevypisují.")
        return 0
    if command == "schema":
        require_env()
        apply_schema()
        return 0
    if command == "registrar-ready":
        if secret_exists("rp-registrar-ejbca") and secret_exists("rp-registrar-env"):
            print("Klientský materiál EJBCA pro registrátor je v clusteru.")
            return 0
        print("Chybí Secret rp-registrar-ejbca nebo rp-registrar-env. Registrátor se nenasadí, dokud EJBCA nevydá klientský P12.")
        return 2
    fail("Použití: ci-stage05.py prepare-secrets|schema|registrar-ready")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
