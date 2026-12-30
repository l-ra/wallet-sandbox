#!/usr/bin/env python3
"""Připraví Secrets a schéma etapy 05. Tajné hodnoty nevypisuje."""
from __future__ import annotations

import base64
import importlib.util
import json
import os
import secrets
import string
import subprocess
import sys
import tempfile
import time
from pathlib import Path

NAMESPACE = "edw-sbx"
VERIFIER_INTENDED_USE_ID = "rp-verifier-1"
VERIFIER_DNS = "rp-verifier.sandbox.walletmap.eu"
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


def load_stage04():
    spec = importlib.util.spec_from_file_location("ci_stage04", Path(__file__).with_name("ci-stage04.py"))
    if spec is None or spec.loader is None:
        fail("Nelze načíst podpis bootstrap WRPRC.")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sign_verifier_wrprc(pki_dir: Path) -> str:
    stage04 = load_stage04()
    key = pki_dir / "private" / "wrprc-signer.key"
    leaf = pki_dir / "public" / "wrprc-signer.crt"
    if not key.is_file() or not leaf.is_file():
        fail("V sandbox-pki chybí materiály pro bootstrap WRPRC verifieru.")
    header = {
        "alg": "ES256",
        "typ": "rc-wrp+jwt",
        "x5c": [stage04.pem_cert_b64(leaf)],
    }
    now = int(time.time())
    payload = {
        "name": "Wallet Sandbox RP Verifier",
        "sub_ln": "Wallet Sandbox",
        "sub": "urn:wallet-sandbox:rp-verifier",
        "country": "CZ",
        "registry_uri": "https://rp-registry.sandbox.walletmap.eu",
        "srv_description": [
            {
                "lang": "en",
                "value": "Sandbox verifier for EUDI Wallet relying-party login.",
            }
        ],
        "entitlements": ["https://uri.etsi.org/19475/Entitlement/Service_Provider"],
        "privacy_policy": "https://rp-verifier.sandbox.walletmap.eu",
        "info_uri": "https://rp-verifier.sandbox.walletmap.eu",
        "support_uri": "https://rp-verifier.sandbox.walletmap.eu",
        "supervisory_authority": {
            "email": "sandbox@walletmap.eu",
            "uri": "https://sandbox.walletmap.eu",
        },
        "policy_id": ["0.4.0.19475.3.1"],
        "purpose": [{"lang": "en", "value": "Person identification"}],
        "iat": now,
        "credentials": [
            {
                "format": "mso_mdoc",
                "meta": {"doctype_value": "eu.europa.ec.eudi.pid.1"},
                "claim": [
                    {"path": ["eu.europa.ec.eudi.pid.1", "family_name"]},
                    {"path": ["eu.europa.ec.eudi.pid.1", "given_name"]},
                    {"path": ["eu.europa.ec.eudi.pid.1", "birth_date"]},
                    {"path": ["eu.europa.ec.eudi.pid.1", "issuing_authority"]},
                    {"path": ["eu.europa.ec.eudi.pid.1", "issuing_country"]},
                ],
            },
            {
                "format": "dc+sd-jwt",
                "meta": {"vct_values": ["urn:eudi:pid:1"]},
                "claim": [
                    {"path": ["family_name"]},
                    {"path": ["given_name"]},
                    {"path": ["birth_date"]},
                    {"path": ["issuing_authority"]},
                    {"path": ["issuing_country"]},
                ],
            },
        ],
    }
    signing_input = (
        f"{stage04.b64url(json.dumps(header, separators=(',', ':')).encode())}."
        f"{stage04.b64url(json.dumps(payload, separators=(',', ':')).encode())}"
    )
    with tempfile.NamedTemporaryFile() as datafile, tempfile.NamedTemporaryFile() as sigfile:
        datafile.write(signing_input.encode())
        datafile.flush()
        result = subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", str(key), "-out", sigfile.name, datafile.name],
            capture_output=True,
            text=True,
        )
        if result.returncode:
            fail("Podpis bootstrap WRPRC verifieru selhal. Tajné hodnoty se nevypisují.")
        signature = Path(sigfile.name).read_bytes()
    return f"{signing_input}.{stage04.b64url(stage04.der_ecdsa_to_raw(signature))}"


def ensure_verifier_intended_use(pki_dir: Path) -> None:
    if not secret_exists("rp-verifier-env"):
        fail("Chybí Kubernetes Secret rp-verifier-env.")
    data = secret_data("rp-verifier-env")
    data["VERIFIER_INTENDEDUSES_0_ID"] = VERIFIER_INTENDED_USE_ID
    data["VERIFIER_INTENDEDUSES_0_DESCRIPTION"] = "Person identification"
    data["VERIFIER_INTENDEDUSES_0_REGISTRATIONCERTIFICATE"] = sign_verifier_wrprc(pki_dir)
    apply_secret("rp-verifier-env", literals=data)
    print("Bootstrap WRPRC verifieru je v Secretu rp-verifier-env. Hodnota se nevypisuje.")


def build_keystore(leaf: Path, key: Path, password: str, work: Path) -> Path:
    """JKS jen s listovým certifikátem pod aliasem rp-verifier-access."""
    jks = work / "verifier.jks"
    p12 = work / "verifier-leaf.p12"
    for path in (jks, p12):
        path.unlink(missing_ok=True)
    # Jen listový certifikát bez CA v řetězu, stejně jako u PID metadat a
    # Wallet Provider attestation; CA je trust anchor v LoTE WRPACProviders.
    run(
        [
            "openssl", "pkcs12", "-export",
            "-inkey", str(key), "-in", str(leaf),
            "-name", "rp-verifier-access",
            "-out", str(p12), "-passout", f"pass:{password}",
        ]
    )
    run(
        [
            "keytool", "-importkeystore",
            "-srckeystore", str(p12), "-srcstoretype", "PKCS12",
            "-srcstorepass", password,
            "-destkeystore", str(jks), "-deststoretype", "JKS",
            "-deststorepass", password,
            "-alias", "rp-verifier-access", "-noprompt",
        ]
    )
    return jks


def extract_leaf_and_key(p12_bytes: bytes, password: str, work: Path) -> tuple[Path, Path]:
    """Z P12 od registrátoru vytáhne jen listový certifikát a klíč.

    P12 může nést i řetěz CA; -clcerts bere jen listový certifikát.
    """
    source = work / "registered-access.p12"
    leaf = work / "registered-leaf.pem"
    key = work / "registered-key.pem"
    source.write_bytes(p12_bytes)
    os.chmod(source, 0o600)
    for extra in ([], ["-legacy"]):
        leaf_result = subprocess.run(
            ["openssl", "pkcs12", "-in", str(source), "-clcerts", "-nokeys",
             "-out", str(leaf), "-passin", f"pass:{password}", *extra],
            capture_output=True, text=True,
        )
        key_result = subprocess.run(
            ["openssl", "pkcs12", "-in", str(source), "-nocerts", "-nodes",
             "-out", str(key), "-passin", f"pass:{password}", *extra],
            capture_output=True, text=True,
        )
        if leaf_result.returncode == 0 and key_result.returncode == 0 \
                and "BEGIN CERTIFICATE" in leaf.read_text(errors="replace") \
                and "PRIVATE KEY" in key.read_text(errors="replace"):
            os.chmod(key, 0o600)
            return leaf, key
    fail("Z Secretu rp-verifier-registration nejde přečíst přístupový certifikát. Hodnoty se nevypisují.")


def check_verifier_san(leaf: Path) -> None:
    """client_id verifieru je x509_san_dns:<host>; bez DNS SAN by peněženka
    request odmítla, takže se na takový certifikát nepřepíná."""
    result = subprocess.run(
        ["openssl", "x509", "-in", str(leaf), "-noout",
         "-ext", "subjectAltName"],
        capture_output=True, text=True,
    )
    san = " ".join(result.stdout.split())
    print(f"SAN registrovaného certifikátu verifieru: {san or '(žádný)'}")
    if f"DNS:{VERIFIER_DNS}" not in result.stdout:
        fail(
            "Registrovaný přístupový certifikát verifieru nemá SAN DNS "
            f"{VERIFIER_DNS}; verifier se nepřepíná a zůstává na bootstrap "
            "certifikátech. Zkontrolujte supportURI registrace a vydání přes access-ca."
        )


def registered_verifier_material() -> dict[str, bytes] | None:
    if not secret_exists("rp-verifier-registration"):
        return None
    data = secret_bytes("rp-verifier-registration")
    print("Klíče Secretu rp-verifier-registration:", ", ".join(sorted(data)) or "(žádné)")
    if secret_exists("eudiplo-rp-registration"):
        other = secret_bytes("eudiplo-rp-registration")
        print("Klíče Secretu eudiplo-rp-registration:", ", ".join(sorted(other)) or "(žádné)")
    if data.get("access.p12") and data.get("registration.jwt"):
        return data
    # UI mohlo zapsat do výchozího Secretu eudiplo-rp-registration.
    # Když tamní certifikát nese SAN verifieru, patří verifieru.
    if secret_exists("eudiplo-rp-registration"):
        other = secret_bytes("eudiplo-rp-registration")
        if other.get("access.p12") and other.get("registration.jwt"):
            print("Použije se registrace verifieru ze Secretu eudiplo-rp-registration; SAN ověří další kontrola.")
            return other
    print("Secret rp-verifier-registration není úplný; použijí se bootstrap certifikáty verifieru.")
    return None



def warn_old_wrprc_status_country(jwt: str) -> None:
    """Upozorní na WRPRC se status listem země CZ (podepsaným PID Status CA).

    Peněženka takový stav neověří proti revokační službě LoTE
    WRPRCProviders (WRPRC Status CA) a ukáže warning
    REVOCATION_STATUS_UNKNOWN; náprava je přeregistrace verifieru,
    nové WRPRC bere status ze země RC.
    """
    import base64 as _b64
    try:
        payload = jwt.strip().split(".")[1]
        claims = json.loads(_b64.urlsafe_b64decode(payload + "=" * (-len(payload) % 4)))
        uri = claims.get("status", {}).get("status_list", {}).get("uri", "")
    except Exception:
        return
    if "/token_status_list/CZ/" in uri:
        print("VAROVÁNÍ: WRPRC verifieru odkazuje na status list země CZ "
              "podepsaný PID Status CA; peněženka ho neověří. "
              "Přeregistrujte verifier šablonou RP Verifier, nové WRPRC "
              "dostane status ze země RC.")


def ensure_verifier_keystore(pki_dir: Path, work: Path) -> None:
    existing = secret_data("rp-verifier-env") if secret_exists("rp-verifier-env") else {}
    registered = registered_verifier_material()
    if registered is not None:
        password = registered.get("access.p12.password", b"").decode(
            "utf-8", "surrogateescape")
        if not password:
            fail("V Secretu rp-verifier-registration chybí access.p12.password.")
        leaf, key = extract_leaf_and_key(registered["access.p12"], password, work)
        check_verifier_san(leaf)
        jks = build_keystore(leaf, key, password, work)
        apply_secret("rp-verifier-keys", files={"verifier.jks": jks})
        data = dict(existing)
        data["VERIFIER_ACCESS_CERTIFICATE_KEYSTORE_PASSWORD"] = password
        data["VERIFIER_ACCESS_CERTIFICATE_PASSWORD"] = password
        data["VERIFIER_INTENDEDUSES_0_ID"] = registered.get(
            "intended-use-id", b"").decode(
                "utf-8", "surrogateescape").strip() or VERIFIER_INTENDED_USE_ID
        data["VERIFIER_INTENDEDUSES_0_DESCRIPTION"] = "Person identification"
        data["VERIFIER_INTENDEDUSES_0_REGISTRATIONCERTIFICATE"] = registered[
            "registration.jwt"].decode("utf-8", "surrogateescape").strip()
        apply_secret("rp-verifier-env", literals=data)
        print("Verifier používá registrované certifikáty ze Secretu rp-verifier-registration. Hodnoty se nevypisují.")
        warn_old_wrprc_status_country(data["VERIFIER_INTENDEDUSES_0_REGISTRATIONCERTIFICATE"])
        return
    password = existing.get("VERIFIER_ACCESS_CERTIFICATE_PASSWORD") or rand(32)
    jks = build_keystore(
        pki_dir / "public" / "rp-verifier-access.crt",
        pki_dir / "private" / "rp-verifier-access.key",
        password, work,
    )
    apply_secret("rp-verifier-keys", files={"verifier.jks": jks})
    data = dict(existing)
    data["VERIFIER_ACCESS_CERTIFICATE_KEYSTORE_PASSWORD"] = password
    data["VERIFIER_ACCESS_CERTIFICATE_PASSWORD"] = password
    apply_secret("rp-verifier-env", literals=data)
    ensure_verifier_intended_use(pki_dir)
    print("Verifier používá bootstrap certifikáty; keystore je jen s listovým certifikátem. Hodnoty se nevypisují.")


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
    # Registrátor načítá jen soubory .pem; přípona .crt by důvěryhodné CA
    # nechala prázdné a přihlášení PID by selhalo na ověření certifikátu.
    apply_secret(
        "rp-registrar-trusted-cas",
        files={"pid-ca.pem": pki_dir / "public" / "pid-ca.crt"},
    )
    # WRPRC potřebuje záznam ve stavovém seznamu; upstream posílá testovací
    # API klíč a zemi FC, kterou sandbox Status List nezná.
    if secret_exists("status-list-config"):
        config = secret_data("status-list-config").get("config_statuslist.yaml", "")
        api_key = ""
        for line in config.splitlines():
            if line.startswith("api_key:"):
                api_key = line.split(":", 1)[1].strip()
        if api_key:
            apply_secret("rp-registrar-status-list", literals={"api-key": api_key})
    # RBAC UI registrátoru smí get/update/patch jen jmenované Secrety;
    # create s resourceNames Kubernetes nepovolí. Prázdné cílové Secrety
    # proto zakládá etapa 05, UI do nich pak jen zapisuje klíče.
    for target in ("rp-verifier-registration", "eudiplo-rp-registration",
                   "pid-issuer-registration"):
        if not secret_exists(target):
            apply_secret(target, literals={})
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
        print("Secrets etapy 05 jsou připravené. Tajné hodnoty se nevypisují.")
        return 0
    if command == "schema":
        require_env()
        apply_schema()
        return 0
    if command == "registrar-ready":
        # Přístupové certifikáty vydává access-ca (issue #162); registrátor
        # potřebuje jen její bearer token ze Secretu access-ca-auth.
        if secret_exists("access-ca-auth") and secret_bytes(
                "access-ca-auth").get("token"):
            print("Token access-ca pro registrátor je v clusteru.")
            return 0
        print("Chybí Secret access-ca-auth s tokenem. Registrátor se nenasadí, dokud neběží access-ca (helm-install.yaml s chartem access-ca).")
        return 2
    fail("Použití: ci-stage05.py prepare-secrets|schema|registrar-ready")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
