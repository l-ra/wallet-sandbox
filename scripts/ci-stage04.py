#!/usr/bin/env python3
"""Připraví Secrets, schéma a syntetické osoby etapy 04. Tajné hodnoty nevypisuje."""
from __future__ import annotations

import base64
import json
import os
import secrets
import string
import subprocess
import sys
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

NAMESPACE = os.environ.get("NAMESPACE", "edw-sbx")
PASSWORD_ALPHABET = string.ascii_letters + string.digits
API_KEY_ALPHABET = string.ascii_letters + string.digits


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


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


def secret_exists(name: str) -> bool:
    result = kubectl(["-n", NAMESPACE, "get", "secret", name, "-o", "name"], check=False)
    return result.returncode == 0 and bool(result.stdout.strip())


def secret_data(name: str) -> dict[str, str]:
    result = kubectl(["-n", NAMESPACE, "get", "secret", name, "-o", "json"])
    payload = json.loads(result.stdout)
    decoded: dict[str, str] = {}
    for key, value in (payload.get("data") or {}).items():
        decoded[key] = base64.b64decode(value).decode("utf-8", "surrogateescape")
    return decoded


def secret_bytes(name: str) -> dict[str, bytes]:
    result = kubectl(["-n", NAMESPACE, "get", "secret", name, "-o", "json"])
    payload = json.loads(result.stdout)
    return {key: base64.b64decode(value) for key, value in (payload.get("data") or {}).items()}


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def pem_cert_b64(path: Path) -> str:
    lines = [line.strip() for line in path.read_text().splitlines() if line and not line.startswith("-----")]
    if not lines:
        fail("Certifikát WRPRC podepisovatele chybí.")
    return "".join(lines)


def der_ecdsa_to_raw(der: bytes, size: int = 32) -> bytes:
    if len(der) < 8 or der[0] != 0x30:
        fail("Podpis WRPRC nemá očekávaný formát.")
    idx = 2
    if der[1] & 0x80:
        idx = 2 + (der[1] & 0x7F)

    def read_int(offset: int) -> tuple[int, int]:
        if offset >= len(der) or der[offset] != 0x02:
            fail("Podpis WRPRC nemá očekávaný formát.")
        length = der[offset + 1]
        start = offset + 2
        end = start + length
        if end > len(der):
            fail("Podpis WRPRC nemá očekávaný formát.")
        return int.from_bytes(der[start:end], "big"), end

    r, idx = read_int(idx)
    s, _ = read_int(idx)
    return r.to_bytes(size, "big") + s.to_bytes(size, "big")


def sign_sandbox_wrprc(pki_dir: Path) -> str:
    key = pki_dir / "private" / "wrprc-signer.key"
    leaf = pki_dir / "public" / "wrprc-signer.crt"
    issuer = pki_dir / "public" / "wrprc-ca.crt"
    if not key.is_file() or not leaf.is_file() or not issuer.is_file():
        fail("V sandbox-pki chybí materiály pro bootstrap WRPRC.")
    header = {
        "alg": "ES256",
        "typ": "rc-wrp+jwt",
        "x5c": [pem_cert_b64(leaf), pem_cert_b64(issuer)],
    }
    now = int(time.time())
    payload = {
        "name": "Wallet Sandbox PID Issuer",
        "sub_ln": "Wallet Sandbox",
        "sub": "urn:wallet-sandbox:pid-issuer",
        "country": "CZ",
        "registry_uri": "https://rp-registry.sandbox.walletmap.eu",
        "srv_description": [
            {
                "lang": "en",
                "value": "Sandbox PID Issuer for EUDI Wallet testing.",
            }
        ],
        "entitlements": ["https://uri.etsi.org/19475/Entitlement/PID_Provider"],
        "privacy_policy": "https://pid.sandbox.walletmap.eu",
        "info_uri": "https://pid.sandbox.walletmap.eu",
        "support_uri": "https://pid.sandbox.walletmap.eu",
        "supervisory_authority": {
            "email": "sandbox@walletmap.eu",
            "uri": "https://sandbox.walletmap.eu",
        },
        "policy_id": ["0.4.0.19475.3.1"],
        "iat": now,
        "provides_attestations": [
            {"format": "mso_mdoc", "meta": {"doctype_value": "eu.europa.ec.eudi.pid.1"}},
            {"format": "dc+sd-jwt", "meta": {"vct_values": ["urn:eudi:pid:1"]}},
        ],
    }
    signing_input = f"{b64url(json.dumps(header, separators=(',', ':')).encode())}.{b64url(json.dumps(payload, separators=(',', ':')).encode())}"
    with tempfile.NamedTemporaryFile() as datafile, tempfile.NamedTemporaryFile() as sigfile:
        datafile.write(signing_input.encode())
        datafile.flush()
        result = subprocess.run(
            ["openssl", "dgst", "-sha256", "-sign", str(key), "-out", sigfile.name, datafile.name],
            capture_output=True,
            text=True,
        )
        if result.returncode:
            fail("Podpis bootstrap WRPRC selhal. Tajné hodnoty se nevypisují.")
        signature = Path(sigfile.name).read_bytes()
    return f"{signing_input}.{b64url(der_ecdsa_to_raw(signature))}"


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


def rand(length: int, alphabet: str = PASSWORD_ALPHABET) -> str:
    return "".join(secrets.choice(alphabet) for _ in range(length))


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
        target_dir = private if key.endswith(".key") else public
        path = target_dir / key
        path.write_bytes(value)
        os.chmod(path, 0o600 if key.endswith(".key") else 0o644)


def run(args: list[str], env: dict[str, str] | None = None) -> None:
    result = subprocess.run(args, capture_output=True, text=True, env=env)
    if result.returncode:
        fail("Příprava klíčů selhala. Tajné hodnoty se nevypisují.")


def pkcs12_to_jks(p12: Path, jks: Path, alias: str, password: str) -> None:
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
            alias,
            "-noprompt",
        ]
    )


def import_alias(
    jks: Path,
    password: str,
    alias: str,
    key: Path,
    cert: Path,
    work: Path,
    chain: Path | None = None,
) -> None:
    p12 = work / f"{alias}.p12"
    command = [
        "openssl",
        "pkcs12",
        "-export",
        "-inkey",
        str(key),
        "-in",
        str(cert),
        "-name",
        alias,
        "-out",
        str(p12),
        "-passout",
        f"pass:{password}",
    ]
    if chain is not None:
        command.extend(["-certfile", str(chain)])
    run(command)
    pkcs12_to_jks(p12, jks, alias, password)
    p12.unlink(missing_ok=True)


def gen_ec_alias(jks: Path, password: str, alias: str, key_usage: str | None = None) -> None:
    command = [
        "keytool",
        "-genkeypair",
        "-alias",
        alias,
        "-keyalg",
        "EC",
        "-groupname",
        "secp256r1",
        "-keystore",
        str(jks),
        "-storetype",
        "JKS",
        "-storepass",
        password,
        "-keypass",
        password,
        "-dname",
        f"CN={alias}",
        "-validity",
        "825",
    ]
    if key_usage:
        command.extend(["-ext", f"ku={key_usage}"])
    run(command)


def alias_has_key_agreement(jks: Path, password: str, alias: str) -> bool:
    cert = jks.with_name(f"{alias}.crt")
    result = subprocess.run(
        [
            "keytool",
            "-exportcert",
            "-alias",
            alias,
            "-keystore",
            str(jks),
            "-storetype",
            "JKS",
            "-storepass",
            password,
            "-file",
            str(cert),
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        return False
    usage = subprocess.run(
        ["openssl", "x509", "-inform", "DER", "-in", str(cert), "-noout", "-ext", "keyUsage"],
        capture_output=True,
        text=True,
    )
    cert.unlink(missing_ok=True)
    return usage.returncode == 0 and "Key Agreement" in usage.stdout


def load_pid_keystore(password: str, work: Path) -> Path | None:
    if not password or not secret_exists("pid-issuer-keys"):
        return None
    jks = work / "issuer-keys-check.jks"
    jks.write_bytes(secret_bytes("pid-issuer-keys")["issuer-keys.jks"])
    os.chmod(jks, 0o600)
    return jks


def pid_encryption_aliases_ok(password: str, work: Path) -> bool:
    jks = load_pid_keystore(password, work)
    if jks is None:
        return False
    ok = alias_has_key_agreement(jks, password, "request-encryption") and alias_has_key_agreement(
        jks, password, "nonce-encryption"
    )
    jks.unlink(missing_ok=True)
    return ok


def alias_certificate_count(jks: Path, password: str, alias: str) -> int:
    result = subprocess.run(
        [
            "keytool",
            "-list",
            "-rfc",
            "-alias",
            alias,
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
    if result.returncode:
        return 0
    return result.stdout.count("BEGIN CERTIFICATE")


def pid_signing_aliases_leaf_only(password: str, work: Path) -> bool:
    jks = load_pid_keystore(password, work)
    if jks is None:
        return False
    ok = alias_certificate_count(jks, password, "issuance") == 1 and alias_certificate_count(
        jks, password, "access-certificate"
    ) == 1
    jks.unlink(missing_ok=True)
    return ok


def load_wallet_keystore(password: str, work: Path) -> Path | None:
    if not password or not secret_exists("wallet-provider-keys"):
        return None
    data = secret_bytes("wallet-provider-keys")
    raw = data.get("wallet-provider.jks")
    if not raw:
        return None
    jks = work / "wallet-provider-check.jks"
    jks.write_bytes(raw)
    os.chmod(jks, 0o600)
    return jks


def wallet_signing_alias_leaf_only(password: str, work: Path) -> bool:
    jks = load_wallet_keystore(password, work)
    if jks is None:
        return False
    ok = alias_certificate_count(jks, password, "wallet-provider") == 1
    jks.unlink(missing_ok=True)
    return ok


PID_DNS = "pid.sandbox.walletmap.eu"


def registered_pid_material() -> dict[str, bytes] | None:
    """Registrace PID Issueru z UI registrátoru, pokud je úplná."""
    if not secret_exists("pid-issuer-registration"):
        return None
    data = secret_bytes("pid-issuer-registration")
    print("Klíče Secretu pid-issuer-registration:",
          ", ".join(sorted(data)) or "(žádné)")
    if data.get("access.p12") and (data.get("registration.jwt")
                                   or data.get("registration-issuer.jwt")):
        return data
    print("Secret pid-issuer-registration není úplný; PID Issuer zůstává "
          "na bootstrap certifikátech.")
    return None


def extract_registered_leaf_key(data: dict[str, bytes], work: Path):
    """Leaf + klíč z registrovaného P12; None při špatném SAN/hesle."""
    password = data.get("access.p12.password", b"").decode(
        "utf-8", "surrogateescape")
    if not password:
        print("V Secretu pid-issuer-registration chybí access.p12.password; "
              "PID Issuer zůstává na bootstrap certifikátech.")
        return None
    source = work / "pid-registered-access.p12"
    leaf = work / "pid-registered-leaf.pem"
    key = work / "pid-registered-key.pem"
    source.write_bytes(data["access.p12"])
    os.chmod(source, 0o600)
    for extra in ([], ["-legacy"]):
        leaf_r = subprocess.run(
            ["openssl", "pkcs12", "-in", str(source), "-clcerts", "-nokeys",
             "-out", str(leaf), "-passin", f"pass:{password}", *extra],
            capture_output=True, text=True)
        key_r = subprocess.run(
            ["openssl", "pkcs12", "-in", str(source), "-nocerts", "-nodes",
             "-out", str(key), "-passin", f"pass:{password}", *extra],
            capture_output=True, text=True)
        if leaf_r.returncode == 0 and key_r.returncode == 0 \
                and "BEGIN CERTIFICATE" in leaf.read_text(errors="replace") \
                and "PRIVATE KEY" in key.read_text(errors="replace"):
            os.chmod(key, 0o600)
            break
    else:
        print("Z Secretu pid-issuer-registration nejde přečíst přístupový "
              "certifikát; PID Issuer zůstává na bootstrap certifikátech.")
        return None
    san = subprocess.run(
        ["openssl", "x509", "-in", str(leaf), "-noout",
         "-ext", "subjectAltName"], capture_output=True, text=True)
    print("SAN registrovaného certifikátu PID Issueru:",
          " ".join(san.stdout.split()) or "(žádný)")
    if f"DNS:{PID_DNS}" not in san.stdout:
        print(f"Registrovaný certifikát nemá SAN DNS {PID_DNS}; PID Issuer "
              "se nepřepíná a zůstává na bootstrap certifikátech. "
              "Zkontrolujte supportURI registrace.")
        return None
    return leaf, key


def cert_fingerprint(cert: Path) -> str:
    result = subprocess.run(
        ["openssl", "x509", "-in", str(cert), "-noout",
         "-fingerprint", "-sha256"], capture_output=True, text=True)
    return result.stdout.strip()


def keystore_access_fingerprint(password: str, work: Path) -> str:
    jks = load_pid_keystore(password, work)
    if jks is None:
        return ""
    cert = work / "pid-access-current.der"
    result = subprocess.run(
        ["keytool", "-exportcert", "-alias", "access-certificate",
         "-keystore", str(jks), "-storetype", "JKS",
         "-storepass", password, "-file", str(cert)],
        capture_output=True, text=True)
    jks.unlink(missing_ok=True)
    if result.returncode:
        return ""
    pem = work / "pid-access-current.pem"
    subprocess.run(["openssl", "x509", "-inform", "DER", "-in", str(cert),
                    "-out", str(pem)], capture_output=True, text=True)
    return cert_fingerprint(pem) if pem.exists() else ""

def write_pid_keystore(pki_dir: Path, work: Path, pid_pass: str,
                       access: tuple[Path, Path] | None = None) -> None:
    pid_jks = work / "issuer-keys.jks"
    pid_jks.unlink(missing_ok=True)
    import_alias(
        pid_jks,
        pid_pass,
        "issuance",
        pki_dir / "private" / "pid-issuer.key",
        pki_dir / "public" / "pid-issuer.crt",
        work,
    )
    access_key, access_cert = access or (
        pki_dir / "private" / "pid-access.key",
        pki_dir / "public" / "pid-access.crt")
    import_alias(
        pid_jks,
        pid_pass,
        "access-certificate",
        access_key,
        access_cert,
        work,
    )
    gen_ec_alias(pid_jks, pid_pass, "request-encryption", "keyAgreement")
    gen_ec_alias(pid_jks, pid_pass, "nonce-encryption", "keyAgreement")
    apply_secret("pid-issuer-keys", files={"issuer-keys.jks": pid_jks})
    apply_secret("pid-issuer-keystore", literals={"password": pid_pass})


def write_wallet_keystore(pki_dir: Path, work: Path, wallet_pass: str) -> None:
    wallet_jks = work / "wallet-provider.jks"
    wallet_jks.unlink(missing_ok=True)
    import_alias(
        wallet_jks,
        wallet_pass,
        "wallet-provider",
        pki_dir / "private" / "wallet-provider.key",
        pki_dir / "public" / "wallet-provider.crt",
        work,
    )
    apply_secret("wallet-provider-keys", files={"wallet-provider.jks": wallet_jks})
    apply_secret("wallet-provider-keystore", literals={"password": wallet_pass})


def stored_keystore_password(env_secret: str, env_key: str, password_secret: str) -> str:
    if secret_exists(env_secret):
        value = secret_data(env_secret).get(env_key, "")
        if value:
            return value
    if secret_exists(password_secret):
        return secret_data(password_secret).get("password", "")
    return ""


def ensure_keystores(pki_dir: Path, work: Path) -> dict[str, str]:
    passwords: dict[str, str] = {}
    keys_exist = (
        secret_exists("pid-issuer-keys")
        and secret_exists("wallet-provider-keys")
        and secret_exists("status-list-keys")
    )
    registered = registered_pid_material()
    registered_access = (extract_registered_leaf_key(registered, work)
                         if registered else None)
    if keys_exist:
        passwords["pid"] = stored_keystore_password(
            "pid-issuer-env", "ISSUER_KEYSTORE_PASSWORD", "pid-issuer-keystore"
        )
        passwords["wallet"] = stored_keystore_password(
            "wallet-provider-env", "SIGNINGKEY_KEYSTOREPASSWORD", "wallet-provider-keystore"
        )
        encryption_ok = bool(passwords["pid"] and passwords["wallet"] and pid_encryption_aliases_ok(passwords["pid"], work))
        pid_leaf_only = bool(passwords["pid"] and pid_signing_aliases_leaf_only(passwords["pid"], work))
        wallet_leaf_only = bool(passwords["wallet"] and wallet_signing_alias_leaf_only(passwords["wallet"], work))
        if encryption_ok and pid_leaf_only and wallet_leaf_only:
            if registered_access and passwords["pid"] and \
                    keystore_access_fingerprint(passwords["pid"], work) != \
                    cert_fingerprint(registered_access[0]):
                print("PID Issuer se přepíná na registrovaný přístupový "
                      "certifikát; keystore se založí znovu. Hodnoty se "
                      "nevypisují.")
                write_pid_keystore(pki_dir, work, passwords["pid"],
                                   access=(registered_access[1],
                                           registered_access[0]))
            else:
                print("Keystore Secrets etapy 04 už existují; klíče se znovu použijí.")
            write_status_list_keys(pki_dir, work)
            return passwords
        if encryption_ok and passwords["pid"] and passwords["wallet"]:
            if not pid_leaf_only:
                print(
                    "Keystore PID Issueru má v řetězci vydávající CA; aliasy access-certificate a issuance se založí znovu jen s listovým certifikátem. Hodnota se nevypisuje."
                )
                write_pid_keystore(
                    pki_dir, work, passwords["pid"],
                    access=(registered_access[1], registered_access[0])
                    if registered_access else None)
            if not wallet_leaf_only:
                print(
                    "Keystore Wallet Provideru má v řetězci vydávající CA; alias wallet-provider se založí znovu jen s listovým certifikátem. Hodnota se nevypisuje."
                )
                write_wallet_keystore(pki_dir, work, passwords["wallet"])
            write_status_list_keys(pki_dir, work)
            return passwords
        if passwords["pid"] and passwords["wallet"]:
            print("Šifrovací klíče PID Issueru nemají KeyUsage keyAgreement; keystore se založí znovu. Hodnota se nevypisuje.")
        else:
            print("Heslo keystore v clusteru chybí; keystore se založí znovu. Hodnota se nevypisuje.")

    pid_pass = passwords.get("pid") or rand(32)
    wallet_pass = passwords.get("wallet") or rand(32)
    passwords["pid"] = pid_pass
    passwords["wallet"] = wallet_pass
    write_pid_keystore(
        pki_dir, work, pid_pass,
        access=(registered_access[1], registered_access[0])
        if registered_access else None)
    write_wallet_keystore(pki_dir, work, wallet_pass)
    write_status_list_keys(pki_dir, work)
    return passwords


def write_country_signer(pki_dir: Path, work: Path, country: str, key_name: str, cert_name: str) -> tuple[Path, Path]:
    pem = work / f"{country}.pem"
    der = work / f"{country}.der"
    key_path = pki_dir / "private" / f"{key_name}.key"
    cert_path = pki_dir / "public" / f"{cert_name}.crt"
    if not key_path.is_file() or not cert_path.is_file():
        fail(f"V sandbox-pki chybí {key_name}. Tajné hodnoty se nevypisují.")
    pem.write_bytes(key_path.read_bytes())
    os.chmod(pem, 0o600)
    run(
        [
            "openssl",
            "x509",
            "-in",
            str(cert_path),
            "-outform",
            "DER",
            "-out",
            str(der),
        ]
    )
    return pem, der


def ensure_wrprc_status_leaf(pki_dir: Path) -> None:
    """Doplní list wrprc-status pod WRPRC Status CA, pokud v PKI chybí.

    Stav WRPRC bere registrátor ze země RC; revokační služba LoTE
    WRPRCProviders nese WRPRC Status CA, takže list podepisující
    zemi RC musí vydat právě ona. Existující Secret sandbox-pki
    list zatím nemá, jen CA. Volá se před zápisem sandbox-pki,
    aby se nový klíč uložil a příští běh vygeneroval tentýž list.
    """
    key = pki_dir / "private" / "wrprc-status.key"
    cert = pki_dir / "public" / "wrprc-status.crt"
    if key.is_file() and cert.is_file():
        return
    ca_key = pki_dir / "private" / "wrprc-status-ca.key"
    ca_cert = pki_dir / "public" / "wrprc-status-ca.crt"
    if not ca_key.is_file() or not ca_cert.is_file():
        fail("V sandbox-pki chybí WRPRC Status CA. Tajné hodnoty se nevypisují.")
    key.parent.mkdir(parents=True, exist_ok=True)
    cert.parent.mkdir(parents=True, exist_ok=True)
    if not key.is_file():
        run(["openssl", "ecparam", "-name", "prime256v1", "-genkey",
             "-noout", "-out", str(key)])
        os.chmod(key, 0o600)
    with tempfile.TemporaryDirectory(prefix="wrprc-status-") as tmp:
        csr = Path(tmp) / "wrprc-status.csr"
        ext = Path(tmp) / "wrprc-status.ext"
        ext.write_text(
            "[ v3_issued ]\n"
            "basicConstraints = critical, CA:FALSE\n"
            "keyUsage = critical, digitalSignature\n"
            "subjectKeyIdentifier = hash\n"
            "authorityKeyIdentifier = keyid:always,issuer\n"
        )
        run(["openssl", "req", "-new", "-key", str(key), "-sha256",
             "-subj", "/C=CZ/O=Wallet Sandbox/CN=Wallet Sandbox WRPRC Status",
             "-out", str(csr)])
        run(["openssl", "x509", "-req", "-in", str(csr), "-sha256",
             "-days", "825", "-CA", str(ca_cert), "-CAkey", str(ca_key),
             "-CAcreateserial", "-extfile", str(ext),
             "-extensions", "v3_issued", "-out", str(cert)])
    print("List wrprc-status je vydaný WRPRC Status CA pro zemi RC. "
          "Tajné hodnoty se nevypisují.")


def write_status_list_keys(pki_dir: Path, work: Path) -> None:
    ensure_wrprc_status_leaf(pki_dir)
    cz_pem, cz_der = write_country_signer(pki_dir, work, "CZ", "pid-status", "pid-status")
    ws_pem, ws_der = write_country_signer(pki_dir, work, "WS", "wallet-status", "wallet-status")
    rc_pem, rc_der = write_country_signer(pki_dir, work, "RC", "wrprc-status", "wrprc-status")
    apply_secret(
        "status-list-keys",
        files={"CZ.pem": cz_pem, "CZ.der": cz_der, "WS.pem": ws_pem,
               "WS.der": ws_der, "RC.pem": rc_pem, "RC.der": rc_der},
    )
    for path in (cz_pem, cz_der, ws_pem, ws_der, rc_pem, rc_der):
        path.unlink(missing_ok=True)


def ensure_admin() -> dict[str, str]:
    if secret_exists("keycloak-admin"):
        print("Secret keycloak-admin už existuje; správcovské heslo se nemění.")
        return secret_data("keycloak-admin")
    data = {"username": "sandbox-admin", "password": rand(32)}
    apply_secret("keycloak-admin", literals=data)
    return data


def status_config_text(api_key: str) -> str:
    return f"""service_url: https://status.sandbox.walletmap.eu/
api_key: {api_key}
debug: false
status_list_dir: /var/opt/status_lists
backup_dir: /var/opt/status_list_backup
logging:
  path: /var/log/status_lists/status_lists.log
  log_level: INFO
countries:
  CZ:
    private_key_path: /etc/statuslist_keys/CZ.pem
    certificate_path: /etc/statuslist_keys/CZ.der
  WS:
    private_key_path: /etc/statuslist_keys/WS.pem
    certificate_path: /etc/statuslist_keys/WS.der
  RC:
    private_key_path: /etc/statuslist_keys/RC.pem
    certificate_path: /etc/statuslist_keys/RC.der
"""


def api_key_from_status_config(text: str) -> str:
    for line in text.splitlines():
        if line.startswith("api_key:"):
            return line.split(":", 1)[1].strip()
    fail("Secret status-list-config neobsahuje api_key.")
    return ""


def status_config_has_wallet_country(text: str) -> bool:
    return "\n  WS:\n" in text or text.startswith("  WS:\n") or "WS.pem" in text


def status_config_has_wrprc_country(text: str) -> bool:
    return "\n  RC:\n" in text or text.startswith("  RC:\n") or "RC.pem" in text


def write_status_config(api_key: str) -> None:
    path = Path(tempfile.mkdtemp(prefix="status-list-config-")) / "config_statuslist.yaml"
    path.write_text(status_config_text(api_key))
    os.chmod(path, 0o600)
    apply_secret("status-list-config", files={"config_statuslist.yaml": path})
    path.unlink(missing_ok=True)


def ensure_status_config() -> str:
    if secret_exists("status-list-config"):
        print("Secret status-list-config už existuje; API klíč se nemění.")
        text = secret_data("status-list-config")["config_statuslist.yaml"]
        api_key = api_key_from_status_config(text)
        if not status_config_has_wallet_country(text) \
                or not status_config_has_wrprc_country(text):
            print("Do status-list-config se doplní země WS pro podpis "
                  "Wallet Status a země RC pro podpis WRPRC Status. "
                  "API klíč se nemění.")
            write_status_config(api_key)
        return api_key
    api_key = rand(48, API_KEY_ALPHABET)
    write_status_config(api_key)
    return api_key


def ensure_env_secrets(passwords: dict[str, str], api_key: str, admin: dict[str, str], client_secret: str) -> None:
    pid_pass = passwords.get("pid") or ""
    wallet_pass = passwords.get("wallet") or ""
    if not secret_exists("pid-issuer-env"):
        if not pid_pass:
            fail("Chybí heslo keystore PID Issueru.")
        apply_secret(
            "pid-issuer-env",
            literals={
                "ISSUER_KEYSTORE_PASSWORD": pid_pass,
                "ISSUER_CREDENTIALREQUESTENCRYPTION_JWKS_PASSWORD": pid_pass,
                "ISSUER_NONCE_ENCRYPTIONKEY_PASSWORD": pid_pass,
                "ISSUER_PID_MSO_MDOC_SIGNING_KEY_PASSWORD": pid_pass,
                "ISSUER_PID_SD_JWT_VC_SIGNING_KEY_PASSWORD": pid_pass,
                "ISSUER_MDL_SIGNING_KEY_PASSWORD": pid_pass,
                "ISSUER_LEARNINGCREDENTIAL_SIGNING_KEY_PASSWORD": pid_pass,
                "ISSUER_ACCESSCERTIFICATE_PASSWORD": pid_pass,
                "SPRING_SECURITY_OAUTH2_RESOURCESERVER_OPAQUETOKEN_CLIENTID": "pid-issuer-srv",
                "SPRING_SECURITY_OAUTH2_RESOURCESERVER_OPAQUETOKEN_CLIENTSECRET": client_secret,
                "ISSUER_KEYCLOAK_USERNAME": admin["username"],
                "ISSUER_KEYCLOAK_PASSWORD": admin["password"],
                "ISSUER_STATUSLIST_SERVICE_APIKEY": api_key,
            },
        )
    if not secret_exists("wallet-provider-env"):
        if not wallet_pass:
            fail("Chybí heslo keystore Wallet Provideru.")
        apply_secret(
            "wallet-provider-env",
            literals={
                "SIGNINGKEY_KEYSTOREPASSWORD": wallet_pass,
                "SIGNINGKEY_KEYPASSWORD": wallet_pass,
                "TOKENSTATUSLISTSERVICE_APIKEY": api_key,
            },
        )


def ensure_issuer_wrprc(pki_dir: Path) -> None:
    if not secret_exists("pid-issuer-env"):
        fail("Chybí Kubernetes Secret pid-issuer-env.")
    data = secret_data("pid-issuer-env")
    registered = registered_pid_material()
    if registered:
        jwt = (registered.get("registration.jwt")
               or registered.get("registration-issuer.jwt") or b"")
        jwt_text = jwt.decode("utf-8", "surrogateescape").strip()
        if jwt_text and jwt_text != data.get("ISSUER_WRPRC", "").strip():
            data["ISSUER_WRPRC"] = jwt_text
            apply_secret("pid-issuer-env", literals=data)
            print("ISSUER_WRPRC je registrovaný certifikát ze Secretu "
                  "pid-issuer-registration. Hodnota se nevypisuje.")
        else:
            print("ISSUER_WRPRC už je registrovaný certifikát; znovu se použije.")
        return
    if data.get("ISSUER_WRPRC"):
        print("ISSUER_WRPRC už v clusteru je; registrační certifikát se znovu použije.")
        return
    data["ISSUER_WRPRC"] = sign_sandbox_wrprc(pki_dir)
    apply_secret("pid-issuer-env", literals=data)
    print("Bootstrap ISSUER_WRPRC je v Secretu pid-issuer-env. Hodnota se nevypisuje.")


def resolve_postgres_pod() -> str:
    script = Path(__file__).with_name("resolve-statefulset-pod.py")
    result = subprocess.run(
        [
            sys.executable,
            str(script),
            "--namespace",
            os.environ["POSTGRES_NAMESPACE"],
            "--statefulset",
            os.environ["POSTGRES_STATEFULSET"],
            "--kubeconfig",
            os.environ["KUBECONFIG"],
        ],
        capture_output=True,
        text=True,
    )
    if result.returncode:
        fail("Ready pod PostgreSQL StatefulSetu není dostupný.")
    return result.stdout.strip()


def apply_schema(database: str, secret: str, sql_path: Path) -> None:
    creds = secret_data(secret)
    pod = resolve_postgres_pod()
    container = os.environ["POSTGRES_CONTAINER"]
    sql = sql_path.read_text()
    env_prefix = f"PGPASSWORD={creds['password']}"
    result = subprocess.run(
        [
            "kubectl",
            "-n",
            os.environ["POSTGRES_NAMESPACE"],
            "exec",
            "-i",
            pod,
            "-c",
            container,
            "--",
            "env",
            env_prefix,
            "psql",
            "-v",
            "ON_ERROR_STOP=1",
            "-U",
            creds["username"],
            "-d",
            database,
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
            if any(token in lowered for token in ("password", "passwd", "secret", "pgpassword")):
                continue
            safe.append(line)
        if safe:
            print("Chyba SQL schématu bez tajných hodnot:", file=sys.stderr)
            for line in safe:
                print(line, file=sys.stderr)
        fail(f"Inicializace schématu {database} selhala. Tajné hodnoty se nevypisují.")
    print(f"Schéma databáze {database} je připravené.")


def http_json(url: str, data: bytes | None = None, headers: dict[str, str] | None = None, method: str | None = None) -> tuple[int, bytes]:
    request = urllib.request.Request(url, data=data, headers=headers or {}, method=method)
    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.status, response.read()
    except urllib.error.HTTPError as exc:
        return exc.code, exc.read()


def admin_token(admin: dict[str, str]) -> str:
    body = urllib.parse.urlencode(
        {
            "grant_type": "password",
            "client_id": "admin-cli",
            "username": admin["username"],
            "password": admin["password"],
        }
    ).encode()
    last_error = "Keycloak zatím nevydal správcovský token."
    for _ in range(18):
        status, payload = http_json(
            "https://idp.sandbox.walletmap.eu/realms/master/protocol/openid-connect/token",
            data=body,
            headers={"Content-Type": "application/x-www-form-urlencoded"},
        )
        if status == 200:
            token = json.loads(payload.decode()).get("access_token")
            if token:
                return token
        last_error = f"Správcovský token Keycloaku zatím není dostupný (HTTP {status})."
        time.sleep(10)
    fail(last_error)
    raise AssertionError


def ensure_client_secret(token: str) -> str:
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    status, payload = http_json(
        "https://idp.sandbox.walletmap.eu/admin/realms/pid-issuer-realm/clients?clientId=pid-issuer-srv",
        headers=headers,
    )
    if status != 200:
        fail("Klienta pid-issuer-srv se nepodařilo načíst.")
    clients = json.loads(payload.decode())
    if not clients:
        fail("Realm pid-issuer-realm neobsahuje klienta pid-issuer-srv.")
    client_id = clients[0]["id"]
    status, payload = http_json(
        f"https://idp.sandbox.walletmap.eu/admin/realms/pid-issuer-realm/clients/{client_id}/client-secret",
        headers=headers,
    )
    if status != 200:
        fail("Klientský secret pid-issuer-srv se nepodařilo načíst.")
    secret = json.loads(payload.decode()).get("value")
    if not secret:
        status, payload = http_json(
            f"https://idp.sandbox.walletmap.eu/admin/realms/pid-issuer-realm/clients/{client_id}/client-secret",
            headers=headers,
            data=b"{}",
            method="POST",
        )
        if status != 200:
            fail("Klientský secret pid-issuer-srv se nepodařilo vygenerovat.")
        secret = json.loads(payload.decode()).get("value")
    if not secret:
        fail("Klientský secret pid-issuer-srv chybí.")
    print("Klientský secret pid-issuer-srv je připravený. Hodnota se nevypisuje.")
    return secret


def ensure_persons(token: str) -> None:
    repo = Path(__file__).resolve().parents[1]
    persons = json.loads((repo / "keycloak" / "persons.json").read_text())["persons"]
    headers = {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}
    stored: dict[str, str] = {}
    if secret_exists("sandbox-persons"):
        stored = secret_data("sandbox-persons")
        print("Secret sandbox-persons už existuje; hesla osob se znovu použijí.")
    else:
        stored = {f"{person['username']}-password": rand(24) for person in persons}
        apply_secret("sandbox-persons", literals=stored)
    for person in persons:
        username = person["username"]
        status, payload = http_json(
            "https://idp.sandbox.walletmap.eu/admin/realms/pid-issuer-realm/users?username="
            + urllib.parse.quote(username)
            + "&exact=true",
            headers=headers,
        )
        if status != 200:
            fail(f"Účet {username} se nepodařilo ověřit.")
        existing = json.loads(payload.decode())
        body = {
            "username": username,
            "enabled": person["enabled"],
            "email": person["email"],
            "emailVerified": True,
            "firstName": person["firstName"],
            "lastName": person["lastName"],
            "attributes": person["attributes"],
        }
        if existing:
            user_id = existing[0]["id"]
            status, _ = http_json(
                f"https://idp.sandbox.walletmap.eu/admin/realms/pid-issuer-realm/users/{user_id}",
                data=json.dumps(body).encode(),
                headers=headers,
                method="PUT",
            )
            if status not in (204, 200):
                fail(f"Účet {username} se nepodařilo srovnat.")
        else:
            status, _ = http_json(
                "https://idp.sandbox.walletmap.eu/admin/realms/pid-issuer-realm/users",
                data=json.dumps(body).encode(),
                headers=headers,
                method="POST",
            )
            if status not in (201, 204):
                fail(f"Účet {username} se nepodařilo založit.")
            status, payload = http_json(
                "https://idp.sandbox.walletmap.eu/admin/realms/pid-issuer-realm/users?username="
                + urllib.parse.quote(username)
                + "&exact=true",
                headers=headers,
            )
            existing = json.loads(payload.decode())
            if not existing:
                fail(f"Účet {username} po založení chybí.")
            user_id = existing[0]["id"]
        password = stored[f"{username}-password"]
        status, _ = http_json(
            f"https://idp.sandbox.walletmap.eu/admin/realms/pid-issuer-realm/users/{user_id}/reset-password",
            data=json.dumps({"type": "password", "value": password, "temporary": False}).encode(),
            headers=headers,
            method="PUT",
        )
        if status not in (204, 200):
            fail(f"Heslo účtu {username} se nepodařilo nastavit.")
        print(f"Syntetický účet {username} je připravený.")


def require_kubeconfig() -> None:
    if not os.environ.get("KUBECONFIG"):
        fail("Chybí KUBECONFIG. Cíl se nemění.")


def require_env() -> None:
    needed = (
        "KUBECONFIG",
        "POSTGRES_NAMESPACE",
        "POSTGRES_STATEFULSET",
        "POSTGRES_CONTAINER",
        "POSTGRES_HOST",
        "POSTGRES_PORT",
    )
    missing = [name for name in needed if not os.environ.get(name)]
    if missing:
        fail("Chybí " + ", ".join(missing) + ". Cíl se nemění.")


def main() -> int:
    command = sys.argv[1] if len(sys.argv) > 1 else ""
    repo = Path(__file__).resolve().parents[1]
    if command == "rebuild-wallet-keystore":
        require_kubeconfig()
        work = Path(os.environ.get("RUNNER_TEMP") or tempfile.mkdtemp(prefix="wallet-leaf-"))
        pki_dir = work / "pki"
        restore_pki(pki_dir)
        password = stored_keystore_password(
            "wallet-provider-env", "SIGNINGKEY_KEYSTOREPASSWORD", "wallet-provider-keystore"
        )
        if not password:
            fail("Heslo keystore Wallet Provideru v clusteru chybí. Hodnota se nevypisuje.")
        if wallet_signing_alias_leaf_only(password, work):
            print("Alias wallet-provider už má jen listový certifikát. Heslo se nevypisuje.")
            return 0
        print(
            "Keystore Wallet Provideru má v řetězci vydávající CA; alias wallet-provider se založí znovu jen s listovým certifikátem. Hodnota se nevypisuje."
        )
        write_wallet_keystore(pki_dir, work, password)
        if not wallet_signing_alias_leaf_only(password, work):
            fail("Alias wallet-provider po obnově nemá jen listový certifikát.")
        print("Alias wallet-provider má jen listový certifikát. Heslo se nevypisuje.")
        return 0
    if command == "prepare-secrets":
        require_env()
        work = Path(os.environ.get("RUNNER_TEMP") or tempfile.mkdtemp(prefix="stage04-"))
        pki_dir = work / "pki"
        restore_pki(pki_dir)
        env = os.environ.copy()
        env["PKI_DIR"] = str(pki_dir)
        generated = subprocess.run(
            ["bash", str(repo / "scripts" / "pki-generate.sh")],
            capture_output=True,
            text=True,
            env=env,
        )
        if generated.returncode:
            fail("Doplnění Wallet Status listu do PKI selhalo. Tajné hodnoty se nevypisují.")
        if not (pki_dir / "public" / "wallet-status.crt").is_file():
            fail("V PKI chybí Wallet Status list. Tajné hodnoty se nevypisují.")
        ensure_wrprc_status_leaf(pki_dir)
        if not (pki_dir / "public" / "wrprc-status.crt").is_file():
            fail("V PKI chybí WRPRC Status list. Tajné hodnoty se nevypisují.")
        pki_files: dict[str, Path] = {}
        for path in sorted((pki_dir / "private").glob("*.key")):
            pki_files[path.name] = path
        for path in sorted((pki_dir / "public").glob("*.crt")):
            pki_files[path.name] = path
        for path in sorted((pki_dir / "public").glob("*.pem")):
            pki_files[path.name] = path
        apply_secret("sandbox-pki", files=pki_files)
        if not secret_exists("trust-validator-truststore"):
            fail("Chybí Secret trust-validator-truststore. Nejprve spusťte workflow etapy 03.")
        passwords = ensure_keystores(pki_dir, work)
        admin = ensure_admin()
        api_key = ensure_status_config()
        Path(work / "stage04-passwords.json").write_text(json.dumps({"passwords": passwords, "api_key": api_key, "admin": admin}))
        os.chmod(work / "stage04-passwords.json", 0o600)
        print("Secrets etapy 04 jsou připravené. Tajné hodnoty se nevypisují.")
        return 0
    if command == "schema":
        require_env()
        apply_schema("wallet_sandbox_pid_issuer", "pid-issuer-db", repo / "pid-issuer" / "schema" / "V1.sql")
        apply_schema("wallet_sandbox_wallet_provider", "wallet-provider-db", repo / "wallet-provider" / "schema" / "V1.sql")
        return 0
    if command == "realm":
        require_env()
        work = Path(os.environ.get("RUNNER_TEMP") or tempfile.mkdtemp(prefix="stage04-"))
        state = json.loads((work / "stage04-passwords.json").read_text())
        token = admin_token(state["admin"])
        client_secret = ensure_client_secret(token)
        ensure_env_secrets(state["passwords"], state["api_key"], state["admin"], client_secret)
        pki_dir = work / "pki"
        restore_pki(pki_dir)
        ensure_issuer_wrprc(pki_dir)
        ensure_persons(token)
        (work / "stage04-passwords.json").unlink(missing_ok=True)
        print("Realm, klienti a syntetické osoby jsou připravené. Tajné hodnoty se nevypisují.")
        return 0
    fail("Použití: ci-stage04.py prepare-secrets|schema|realm|rebuild-wallet-keystore")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
