#!/usr/bin/env python3
"""Vydá Wallet Status list, nainstaluje podpis stavových seznamů a ověří důvěru.

Tajné hodnoty, privátní klíče, API klíč, JWT ani těla certifikátů nevypisuje.
"""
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
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

NAMESPACE = os.environ.get("NAMESPACE", "edw-sbx")
WALLET_COUNTRY = "WS"
PID_COUNTRY = "CZ"
WRPRC_COUNTRY = "RC"
WALLET_DOCTYPE = "oauth-client-attestation+jwt"
PID_DOCTYPE = "eu.europa.ec.eudi.pid.1"
# Doctype, který registrátor posílá při take stavu WRPRC (vidět
# v URI status listu v WRPRC: /token_status_list/<země>/wrprc/<id>).
# Jiný doctype Status List odmítne HTTP 400 (ALLOWED_DOCTYPES).
WRPRC_DOCTYPE = "wrprc"
STATUS_PUBLIC = "https://status.sandbox.walletmap.eu"
WALLET_STATUS_CN = "Wallet Sandbox Wallet Status"
WALLET_STATUS_CA_CN = "Wallet Sandbox Wallet Status CA"
PID_STATUS_CN = "Wallet Sandbox PID Status"
PID_STATUS_CA_CN = "Wallet Sandbox PID Status CA"
WRPRC_STATUS_CN = "Wallet Sandbox WRPRC Status"
WRPRC_STATUS_CA_CN = "Wallet Sandbox WRPRC Status CA"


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


def kubectl(args: list[str], stdin: str | bytes | None = None, check: bool = True) -> subprocess.CompletedProcess[str]:
    result = subprocess.run(
        ["kubectl", *args],
        input=stdin,
        capture_output=True,
        text=not isinstance(stdin, bytes),
    )
    if check and result.returncode:
        fail("Příkaz kubectl selhal. Výstup se kvůli možným tajným hodnotám nevypisuje.")
    return result


def http(
    url: str,
    data: bytes | None = None,
    headers: dict[str, str] | None = None,
    method: str | None = None,
) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def pem_from_der(der: bytes) -> str:
    body = base64.b64encode(der).decode("ascii")
    lines = "\n".join(body[i : i + 64] for i in range(0, len(body), 64))
    return f"-----BEGIN CERTIFICATE-----\n{lines}\n-----END CERTIFICATE-----\n"


def cert_field(pem_or_der: Path, inform: str, flag: str) -> str:
    result = subprocess.run(
        [
            "openssl",
            "x509",
            "-inform",
            inform,
            "-in",
            str(pem_or_der),
            "-noout",
            "-nameopt",
            "RFC2253",
            flag,
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        fail("Certifikát se nepodařilo přečíst. Tělo se nevypisuje.")
    return result.stdout.strip()


def der_from_pem(pem_path: Path) -> bytes:
    result = subprocess.run(
        ["openssl", "x509", "-in", str(pem_path), "-outform", "DER"],
        capture_output=True,
    )
    if result.returncode:
        fail("Certifikát se nepodařilo převést. Tělo se nevypisuje.")
    return result.stdout


def verify_issued_by(leaf: Path, ca: Path) -> None:
    verified = subprocess.run(
        ["openssl", "verify", "-partial_chain", "-CAfile", str(ca), str(leaf)],
        capture_output=True,
        text=True,
    )
    if verified.returncode:
        fail("Listový certifikát neověřuje očekávaná CA. Tělo se nevypisuje.")


def cn_of(subject_or_issuer: str) -> str:
    marker = "CN="
    if marker not in subject_or_issuer:
        fail("Certifikát nemá CN. Tělo se nevypisuje.")
    return subject_or_issuer.split(marker, 1)[1].split(",", 1)[0].strip()


def restore_and_issue(stage04, pki_dir: Path) -> None:
    stage04.restore_pki(pki_dir)
    env = os.environ.copy()
    env["PKI_DIR"] = str(pki_dir)
    generated = subprocess.run(
        ["bash", str(Path(__file__).resolve().parent / "pki-generate.sh")],
        capture_output=True,
        text=True,
        env=env,
    )
    if generated.returncode:
        fail("Doplnění chybějících certifikátů PKI selhalo. Tajné hodnoty se nevypisují.")
    leaf = pki_dir / "public" / "wallet-status.crt"
    ca = pki_dir / "public" / "wallet-status-ca.crt"
    key = pki_dir / "private" / "wallet-status.key"
    if not leaf.is_file() or not ca.is_file() or not key.is_file():
        fail("Wallet Status list se nepodařilo vydat. Tajné hodnoty se nevypisují.")
    if cn_of(cert_field(leaf, "PEM", "-subject")) != WALLET_STATUS_CN:
        fail("Wallet Status list nemá očekávaný subjekt.")
    if cn_of(cert_field(leaf, "PEM", "-issuer")) != WALLET_STATUS_CA_CN:
        fail("Wallet Status list nevydala Wallet Status CA.")
    verify_issued_by(leaf, ca)
    print("Wallet Status list je vydaný Wallet Status CA. Tajné hodnoty se nevypisují.")
    # Země RC podepisuje stav WRPRC listem pod WRPRC Status CA,
    # kterou nese revokační služba LoTE WRPRCProviders.
    rc_leaf = pki_dir / "public" / "wrprc-status.crt"
    rc_ca = pki_dir / "public" / "wrprc-status-ca.crt"
    rc_key = pki_dir / "private" / "wrprc-status.key"
    if not rc_leaf.is_file() or not rc_ca.is_file() or not rc_key.is_file():
        fail("WRPRC Status list se nepodařilo vydat. Tajné hodnoty se nevypisují.")
    if cn_of(cert_field(rc_leaf, "PEM", "-subject")) != WRPRC_STATUS_CN:
        fail("WRPRC Status list nemá očekávaný subjekt.")
    if cn_of(cert_field(rc_leaf, "PEM", "-issuer")) != WRPRC_STATUS_CA_CN:
        fail("WRPRC Status list nevydala WRPRC Status CA.")
    verify_issued_by(rc_leaf, rc_ca)
    print("WRPRC Status list je vydaný WRPRC Status CA. Tajné hodnoty se nevypisují.")


def update_sandbox_pki(stage04, pki_dir: Path) -> None:
    files: dict[str, Path] = {}
    private = pki_dir / "private"
    public = pki_dir / "public"
    for path in sorted(private.glob("*.key")):
        files[path.name] = path
    for path in sorted(public.glob("*.crt")):
        files[path.name] = path
    for path in sorted(public.glob("*.pem")):
        files[path.name] = path
    if "wallet-status.crt" not in files or "wallet-status.key" not in files:
        fail("Doplněná PKI nemá Wallet Status list. Tajné hodnoty se nevypisují.")
    if "wrprc-status.crt" not in files or "wrprc-status.key" not in files:
        fail("Doplněná PKI nemá WRPRC Status list. Tajné hodnoty se nevypisují.")
    stage04.apply_secret("sandbox-pki", files=files)
    print("Secret sandbox-pki obsahuje Wallet Status i WRPRC Status list. Obsah se nevypisuje.")


def prepare_pki() -> Path:
    stage04 = load_stage04()
    work = Path(os.environ.get("RUNNER_TEMP") or tempfile.mkdtemp(prefix="wallet-status-"))
    pki_dir = work / "pki"
    restore_and_issue(stage04, pki_dir)
    update_sandbox_pki(stage04, pki_dir)
    return pki_dir


def prepare_status_list() -> None:
    stage04 = load_stage04()
    work = Path(os.environ.get("RUNNER_TEMP") or tempfile.mkdtemp(prefix="wallet-status-keys-"))
    pki_dir = work / "pki"
    restore_and_issue(stage04, pki_dir)
    update_sandbox_pki(stage04, pki_dir)
    if not stage04.secret_exists("status-list-keys") or not stage04.secret_exists("status-list-config"):
        fail("Chybí Secret status-list-keys nebo status-list-config. Nejprve spusťte workflow etapy 04.")
    stage04.write_status_list_keys(pki_dir, work)
    stage04.ensure_status_config()
    print("Status List má podpis CZ z pid-status, podpis WS z Wallet Status listu a podpis RC z WRPRC Status listu. Tajné hodnoty se nevypisují.")


def truststore_aliases(jks: Path, password: str) -> str:
    listed = subprocess.run(
        ["keytool", "-list", "-keystore", str(jks), "-storetype", "JKS", "-storepass", password],
        capture_output=True,
        text=True,
    )
    if listed.returncode:
        fail("Truststore Trust Validatoru se nepodařilo vypsat. Heslo se nevypisuje.")
    return listed.stdout


def import_trust_alias(jks: Path, password: str, alias: str, cert: Path) -> None:
    imported = subprocess.run(
        [
            "keytool",
            "-importcert",
            "-noprompt",
            "-alias",
            alias,
            "-file",
            str(cert),
            "-keystore",
            str(jks),
            "-storetype",
            "JKS",
            "-storepass",
            password,
        ],
        capture_output=True,
        text=True,
    )
    if imported.returncode:
        fail(f"Alias {alias} se do truststore nepodařilo vložit. Heslo se nevypisuje.")


def prepare_truststore() -> bool:
    stage04 = load_stage04()
    work = Path(os.environ.get("RUNNER_TEMP") or tempfile.mkdtemp(prefix="wallet-status-trust-"))
    pki_dir = work / "pki"
    restore_and_issue(stage04, pki_dir)
    update_sandbox_pki(stage04, pki_dir)
    ca = pki_dir / "public" / "wallet-status-ca.crt"
    wallet_ca = pki_dir / "public" / "wallet-ca.crt"
    jks = work / "truststore.jks"
    changed = False
    if not stage04.secret_exists("trust-validator-truststore"):
        password = subprocess.check_output(["openssl", "rand", "-hex", "16"], text=True).strip()
        import_trust_alias(jks, password, "wallet-ca", wallet_ca)
        import_trust_alias(jks, password, "wallet-status-ca", ca)
        stage04.apply_secret(
            "trust-validator-truststore",
            literals={"password": password},
            files={"truststore.jks": jks},
        )
        changed = True
        print("Truststore Trust Validatoru má Wallet Provider CA i Wallet Status CA. Heslo se nevypisuje.")
        return changed
    data = stage04.secret_bytes("trust-validator-truststore")
    password = data.get("password", b"").decode("utf-8")
    blob = data.get("truststore.jks")
    if not password or not blob:
        fail("Secret trust-validator-truststore nemá truststore nebo heslo. Hodnoty se nevypisují.")
    jks.write_bytes(blob)
    os.chmod(jks, 0o600)
    aliases = truststore_aliases(jks, password)
    if "wallet-status-ca" not in aliases:
        import_trust_alias(jks, password, "wallet-status-ca", ca)
        stage04.apply_secret(
            "trust-validator-truststore",
            literals={"password": password},
            files={"truststore.jks": jks},
        )
        changed = True
        print("Do truststore Trust Validatoru se doplnila Wallet Status CA. Heslo se nevypisuje.")
    else:
        print("Truststore Trust Validatoru už má Wallet Status CA. Heslo se nevypisuje.")
    aliases = truststore_aliases(jks, password)
    if "wallet-status-ca" not in aliases:
        fail("Truststore Trust Validatoru po úpravě nemá Wallet Status CA.")
    jks.unlink(missing_ok=True)
    return changed


def with_port_forward(service: str, local_port: str, remote_port: str, health_url: str | None, check) -> None:
    process = subprocess.Popen(
        ["kubectl", "-n", NAMESPACE, "port-forward", f"svc/{service}", f"{local_port}:{remote_port}"],
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )
    try:
        ready = False
        probe = health_url or f"http://127.0.0.1:{local_port}/"
        for _ in range(30):
            if process.poll() is not None:
                fail(f"Port-forward na {service} skončil. Služba se nerestartovala.")
            try:
                urllib.request.urlopen(probe, timeout=2)
                ready = True
                break
            except urllib.error.HTTPError:
                ready = True
                break
            except Exception:
                time.sleep(1)
        if not ready:
            fail(f"{service} přes port-forward neodpověděl.")
        check(f"http://127.0.0.1:{local_port}")
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()


def take_status_uri(base_url: str, api_key: str, country: str, doctype: str) -> str:
    expiry = (datetime.now(timezone.utc) + timedelta(days=30)).strftime("%Y-%m-%d")
    body = urllib.parse.urlencode(
        {"country": country, "doctype": doctype, "expiry_date": expiry}
    ).encode()
    status, payload = http(
        f"{base_url}/token_status_list/take",
        data=body,
        headers={
            "Content-Type": "application/x-www-form-urlencoded",
            "X-Api-Key": api_key,
            "Accept": "application/json",
        },
        method="POST",
    )
    if status != 200:
        detail = ""
        try:
            parsed_error = json.loads(payload.decode())
            if isinstance(parsed_error, dict):
                detail = str(parsed_error.get("error")
                             or parsed_error.get("message") or "")[:120]
        except (json.JSONDecodeError, UnicodeDecodeError):
            pass
        fail(f"Take stavového seznamu země {country} vrátil HTTP {status}"
             + (f": {detail}" if detail else ". Tělo se nevypisuje."))
    try:
        parsed = json.loads(payload.decode())
        uri = parsed["status_list"]["uri"]
    except (json.JSONDecodeError, KeyError, TypeError):
        fail("Take stavového seznamu nevrátil URI. Tělo se nevypisuje.")
    if not isinstance(uri, str) or f"/token_status_list/{country}/" not in uri:
        fail(f"Take stavového seznamu země {country} nevrátil očekávanou URI.")
    return uri


def fetch_status_jwt(uri: str) -> str:
    public_uri = uri
    if uri.startswith("http://status-list"):
        public_uri = STATUS_PUBLIC + uri[uri.find("/token_status_list") :]
    status, payload = http(public_uri, headers={"Accept": "application/statuslist+jwt"})
    if status != 200 or not payload:
        fail(f"Veřejný stavový JWT vrátil HTTP {status}. Tělo se nevypisuje.")
    token = payload.decode("utf-8", "replace").strip()
    if token.count(".") != 2:
        fail("Veřejný stavový seznam není JWT. Tělo se nevypisuje.")
    return token


def jwt_x5c_ders(token: str) -> list[bytes]:
    header_b64 = token.split(".", 1)[0]
    header_b64 += "=" * (-len(header_b64) % 4)
    try:
        header = json.loads(base64.urlsafe_b64decode(header_b64.encode()))
    except (json.JSONDecodeError, ValueError):
        fail("Hlavička stavového JWT se nepodařila přečíst. Tělo se nevypisuje.")
    x5c = header.get("x5c")
    if not isinstance(x5c, list) or not x5c:
        fail("Stavový JWT nemá x5c.")
    ders: list[bytes] = []
    for item in x5c:
        if not isinstance(item, str):
            fail("Stavový JWT má neplatné x5c.")
        ders.append(base64.b64decode(item))
    return ders


def live_status_api_key(stage04) -> str:
    text = stage04.secret_data("status-list-config")["config_statuslist.yaml"]
    return stage04.api_key_from_status_config(text)


def check_jwt_signer(token: str, expected_leaf: Path, expected_ca: Path, leaf_cn: str, ca_cn: str) -> bytes:
    ders = jwt_x5c_ders(token)
    if len(ders) != 1:
        fail(f"Stavový JWT má x5c délky {len(ders)}, očekává se 1.")
    leaf_der = ders[0]
    expected_der = der_from_pem(expected_leaf)
    if leaf_der != expected_der:
        fail("Stavový JWT není podepsaný očekávaným listovým certifikátem.")
    with tempfile.TemporaryDirectory() as tmp:
        leaf = Path(tmp) / "leaf.pem"
        leaf.write_text(pem_from_der(leaf_der))
        if cn_of(cert_field(leaf, "PEM", "-subject")) != leaf_cn:
            fail("Stavový JWT nemá očekávaný listový subjekt.")
        if cn_of(cert_field(leaf, "PEM", "-issuer")) != ca_cn:
            fail("Stavový JWT nemá očekávaného vydavatele listu.")
        verify_issued_by(leaf, expected_ca)
    return leaf_der


def verify_status_jwts() -> dict[str, bytes]:
    stage04 = load_stage04()
    work = Path(os.environ.get("RUNNER_TEMP") or tempfile.mkdtemp(prefix="wallet-status-verify-"))
    pki_dir = work / "pki"
    stage04.restore_pki(pki_dir)
    api_key = live_status_api_key(stage04)
    captured: dict[str, bytes] = {}

    def _check(base_url: str) -> None:
        wallet_uri = take_status_uri(base_url, api_key, WALLET_COUNTRY, WALLET_DOCTYPE)
        pid_uri = take_status_uri(base_url, api_key, PID_COUNTRY, PID_DOCTYPE)
        wrprc_uri = take_status_uri(base_url, api_key, WRPRC_COUNTRY, WRPRC_DOCTYPE)
        wallet_jwt = fetch_status_jwt(wallet_uri)
        pid_jwt = fetch_status_jwt(pid_uri)
        wrprc_jwt = fetch_status_jwt(wrprc_uri)
        captured["wallet"] = check_jwt_signer(
            wallet_jwt,
            pki_dir / "public" / "wallet-status.crt",
            pki_dir / "public" / "wallet-status-ca.crt",
            WALLET_STATUS_CN,
            WALLET_STATUS_CA_CN,
        )
        check_jwt_signer(
            pid_jwt,
            pki_dir / "public" / "pid-status.crt",
            pki_dir / "public" / "pid-status-ca.crt",
            PID_STATUS_CN,
            PID_STATUS_CA_CN,
        )
        check_jwt_signer(
            wrprc_jwt,
            pki_dir / "public" / "wrprc-status.crt",
            pki_dir / "public" / "wrprc-status-ca.crt",
            WRPRC_STATUS_CN,
            WRPRC_STATUS_CA_CN,
        )
        print(
            "Živý stavový JWT země WS je podepsaný Wallet Status listem. "
            "Živý stavový JWT země CZ zůstává podepsaný PID Status. "
            "Živý stavový JWT země RC je podepsaný WRPRC Status listem "
            "pod WRPRC Status CA. JWT ani certifikáty se nevypisují."
        )

    with_port_forward("status-list", "18082", "5000", "http://127.0.0.1:18082/", _check)
    if "wallet" not in captured:
        fail("Živý stavový JWT Wallet Status se nepodařilo ověřit.")
    return captured


def post_trust(leaf_der: bytes) -> None:
    def _check(base_url: str) -> None:
        body = json.dumps(
            {
                "chain": [base64.b64encode(leaf_der).decode("ascii")],
                "verificationContext": "WalletOrKeyStorageStatus",
            }
        ).encode()
        status, payload = http(
            f"{base_url}/trust",
            data=body,
            headers={"Content-Type": "application/json", "Accept": "application/json"},
            method="POST",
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
                "ABCA dotaz WalletOrKeyStorageStatus s listem Wallet Status "
                f"vrátil HTTP {status}. Tělo odpovědi se nevypisuje."
            )
        trusted = bool(parsed.get("trusted"))
        print(
            "ABCA dotaz WalletOrKeyStorageStatus s listovým certifikátem Wallet Status "
            f"vrátil HTTP 200, trusted={trusted}."
        )
        if not trusted:
            fail("Trust Validator nepřijal Wallet Status list pro WalletOrKeyStorageStatus.")

    with_port_forward(
        "trust-validator",
        "18083",
        "8080",
        "http://127.0.0.1:18083/actuator/health",
        _check,
    )


def verify_trust() -> None:
    captured = verify_status_jwts()
    post_trust(captured["wallet"])
    print(
        "Trust Validator přijímá řetězec Wallet Status pro WalletOrKeyStorageStatus. "
        "Certifikáty ani tajné hodnoty se nevypisují."
    )


def verify_wallet_provider_country() -> None:
    result = kubectl(
        [
            "-n",
            NAMESPACE,
            "get",
            "deployment",
            "wallet-provider",
            "-o",
            "jsonpath={.spec.template.spec.containers[0].env[?(@.name=='TOKENSTATUSLISTSERVICE_COUNTRY')].value}",
        ]
    )
    country = result.stdout.strip()
    if country != WALLET_COUNTRY:
        fail(f"Wallet Provider má TOKENSTATUSLISTSERVICE_COUNTRY={country or 'prázdné'}, očekává se {WALLET_COUNTRY}.")
    print("Wallet Provider bere stavové seznamy země WS.")


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    if command == "prepare-pki":
        prepare_pki()
        return 0
    if command == "prepare-status-list":
        prepare_status_list()
        return 0
    if command == "prepare-truststore":
        prepare_truststore()
        return 0
    if command == "verify-status":
        verify_status_jwts()
        return 0
    if command == "verify-trust":
        verify_trust()
        return 0
    if command == "verify-wallet-country":
        verify_wallet_provider_country()
        return 0
    fail(
        "Použití: ci-wallet-status.py prepare-pki|prepare-status-list|prepare-truststore|"
        "verify-status|verify-trust|verify-wallet-country"
    )
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
