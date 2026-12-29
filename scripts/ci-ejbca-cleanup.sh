#!/usr/bin/env bash
# Úklid testovacího certifikátu CN=Diagnostika WRPAC v EJBCA.
# Běží v Actions, práci dělá python v podu registrátoru přes EJBCA REST
# s jeho klientským certifikátem. Revokuje jen certifikáty s přesným
# CN=Diagnostika WRPAC, end entity rp-registrar se nemaže ani nemění,
# protože ji sdílí reálné vydávání přístupových certifikátů.
# Loguje jen subject, sériové číslo a stav; tajné hodnoty nevypisuje.
set -euo pipefail

namespace="${NAMESPACE:-edw-sbx}"
[[ $namespace == edw-sbx ]] || { printf 'Namespace musí zůstat edw-sbx.\n' >&2; exit 1; }

pod=""
while IFS= read -r candidate; do
  [[ -n $candidate ]] || continue
  ready=$(kubectl -n "$namespace" get pod "$candidate" -o jsonpath='{.status.conditions[?(@.type=="Ready")].status}' || true)
  if [[ $ready == True ]]; then
    pod=$candidate
    break
  fi
done < <(kubectl -n "$namespace" get pods -l app.kubernetes.io/name=rp-registrar -o jsonpath='{range .items[*]}{.metadata.name}{"\n"}{end}')
[[ -n $pod ]] || { printf 'V namespace edw-sbx není Ready pod registrátoru.\n' >&2; exit 1; }
printf 'Pod registrátoru: %s\n' "$pod"

kubectl -n "$namespace" exec -i "$pod" -- python3 - <<'PY'
import base64, json, os, re, ssl, subprocess, sys, tempfile, urllib.error, urllib.parse, urllib.request
from pathlib import Path

TARGET_CN = "Diagnostika WRPAC"
TARGET_DN = "CN=Diagnostika WRPAC,O=Wallet Sandbox,C=CZ"
FALLBACK_ISSUER_DN = "CN=PID Issuer CA - CZ 02,O=Wallet Sandbox,C=CZ"
BASE = "https://ejbca:8443/ejbca/ejbca-rest-api"

p12 = Path("/etc/registrar/ejbca/client.p12")
if not p12.exists():
    print("Chybí klientský certifikát registrátoru, úklid nelze provést.")
    sys.exit(1)
pw = os.environ.get("CLIENTP12_ARCHIVE_PASSWORD", "")

with tempfile.TemporaryDirectory() as td:
    pem = Path(td) / "client.pem"
    env = dict(os.environ, P12PW=pw)
    r = subprocess.run(
        ["openssl", "pkcs12", "-in", str(p12), "-out", str(pem),
         "-nodes", "-passin", "env:P12PW"],
        capture_output=True, text=True, env=env)
    if r.returncode != 0:
        print("Klientský P12 se nepodařilo otevřít. Heslo se nevypisuje.")
        sys.exit(1)
    ctx = ssl._create_unverified_context()
    ctx.load_cert_chain(str(pem))

    def call(method, path, body=None):
        data = json.dumps(body).encode() if body is not None else None
        req = urllib.request.Request(
            BASE + path, data=data, method=method,
            headers={"Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, context=ctx, timeout=30) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            raw = e.read()
            try:
                return e.code, json.loads(raw) if raw else {}
            except Exception:
                return e.code, {"error_message": raw[:200].decode(errors="replace")}

    def field(item, *names):
        for name in names:
            if item.get(name) not in (None, ""):
                return item[name]
        return None

    def cn_of(dn):
        for part in str(dn or "").split(","):
            part = part.strip().replace(" = ", "=")
            if part.upper().startswith("CN="):
                return part[3:].strip()
        return None

    def normalize_dn(dn):
        return ",".join(part.strip().replace(" = ", "=")
                        for part in str(dn or "").split(","))

    def subject_issuer_from_cert(item):
        # Odpověď hledání nese jen sériové číslo a certifikát, subject
        # a issuer se proto čtou z certifikátu přes openssl.
        raw = field(item, "certificate", "cert", "certificate_data",
                        "base64_cert", "base64Cert", "encoded", "pem")
        if not raw:
            return None, None
        text = str(raw).strip()
        if "BEGIN CERTIFICATE" not in text:
            compact = re.sub(r"\s+", "", text)
            der = None
            # EJBCA vrací certifikát dvojitě base64-kódovaný, dekóduje se
            # proto opakovaně, dokud nevznikne DER (začíná 0x30).
            for _ in range(3):
                candidate = None
                for altchars in (None, b"-_"):
                    try:
                        padded = compact + "=" * (-len(compact) % 4)
                        decoded = base64.b64decode(
                            padded, altchars=altchars,
                            validate=altchars is None)
                    except Exception:
                        continue
                    if decoded[:1] == b"\x30" or all(
                            32 <= byte < 127 for byte in decoded[:64]):
                        candidate = decoded
                        break
                if candidate is None:
                    break
                if candidate[:1] == b"\x30":
                    der = candidate
                    break
                compact = re.sub(r"\s+", "", candidate.decode("ascii"))
            if der is None and re.fullmatch(r"[0-9a-fA-F]+", compact) \
                    and len(compact) % 2 == 0:
                der = bytes.fromhex(compact)
            if der is not None:
                compact = base64.b64encode(der).decode()
            lines = [compact[i:i + 64] for i in range(0, len(compact), 64)]
            text = ("-----BEGIN CERTIFICATE-----\n" + "\n".join(lines)
                    + "\n-----END CERTIFICATE-----\n")
        cert_file = Path(td) / "found.pem"
        cert_file.write_text(text)
        out = subprocess.run(
            ["openssl", "x509", "-in", str(cert_file), "-noout",
             "-subject", "-issuer"],
            capture_output=True, text=True)
        if out.returncode != 0:
            print("openssl x509 selhalo: format={} délka={} prefix={} znaky={} chyba={}".format(
                item.get("response_format"), len(str(raw)), str(raw)[:16],
                "".join(sorted(set(str(raw)) - set(
                    "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"))),
                out.stderr.strip()[:200]))
            return None, None
        subject = issuer = None
        for line in out.stdout.splitlines():
            if line.startswith("subject="):
                subject = normalize_dn(line[len("subject="):])
            elif line.startswith("issuer="):
                issuer = normalize_dn(line[len("issuer="):])
        return subject, issuer

    # Hledání: nejdřív přesný subject, pak LIKE a nakonec certifikáty
    # end entity rp-registrar; výsledek se vždy filtruje na přesné CN.
    searches = [
        ("subject-equal", [{"property": "SUBJECT_DN", "value": TARGET_DN,
                            "operation": "EQUAL"}]),
        ("subject-equal-reversed",
         [{"property": "SUBJECT_DN",
           "value": "C=CZ,O=Wallet Sandbox,CN=Diagnostika WRPAC",
           "operation": "EQUAL"}]),
        ("subject-like", [{"property": "SUBJECT_DN", "value": TARGET_CN,
                           "operation": "LIKE"}]),
        ("subject-like-wildcard", [{"property": "SUBJECT_DN",
                                    "value": "%" + TARGET_CN + "%",
                                    "operation": "LIKE"}]),
        ("username", [{"property": "USERNAME", "value": "rp-registrar",
                       "operation": "EQUAL"}]),
    ]
    found = {}
    search_ok = False
    for label, criteria in searches:
        status, data = call("POST", "/v1/certificate/search", {
            "max_number_of_results": 200,
            "criteria": criteria,
        })
        print(f"Hledání {label}: HTTP {status}")
        if status != 200 or not isinstance(data, dict):
            msg = data.get("error_message") or data.get("errorMessage") or ""
            if msg:
                print(f"Hledání {label}: {str(msg)[:200]}")
            continue
        search_ok = True
        items = data.get("certificates") or []
        print(f"Hledání {label}: nalezeno {len(items)} certifikátů, "
              f"klíče odpovědi {sorted(data.keys())}")
        if items:
            print(f"Hledání {label}: klíče položky "
                  f"{ {k: type(v).__name__ for k, v in items[0].items()} }")
        for item in items:
            subject = field(item, "subject_dn", "subjectDn", "subjectDN", "subject")
            cert_issuer = None
            if not subject:
                subject, cert_issuer = subject_issuer_from_cert(item)
            if label == "username":
                print("Certifikát end entity: subject={} serial={} status={}".format(
                    subject,
                    field(item, "serial_number", "serialNumber", "serial"),
                    field(item, "status", "certificate_status")))
            if cn_of(subject) != TARGET_CN:
                continue
            serial = field(item, "serial_number", "serialNumber", "serial")
            issuer = field(item, "issuer_dn", "issuerDn", "issuerDN", "issuer") \
                or cert_issuer or FALLBACK_ISSUER_DN
            if not serial:
                print(f"Nalezen certifikát bez sériového čísla: subject={subject}")
                continue
            found[(str(issuer), str(serial))] = {
                "subject": subject,
                "serial": str(serial),
                "issuer": str(issuer),
                "status": field(item, "status", "certificate_status"),
                "username": field(item, "username", "end_entity_name"),
            }
        if found:
            break

    if not search_ok:
        print("Vyhledání certifikátů přes EJBCA REST selhalo, nic se nerevokovalo.")
        sys.exit(1)
    if not found:
        print(f"Žádný certifikát CN={TARGET_CN} v EJBCA není, úklid je hotový.")
        sys.exit(0)

    failures = 0
    for cert in found.values():
        print("Nalezen: subject={subject} serial={serial} status={status} "
              "username={username}".format(**cert))
        issuer_q = urllib.parse.quote(cert["issuer"], safe="")
        serial_q = urllib.parse.quote(cert["serial"], safe="")

        status, data = call(
            "GET", f"/v1/certificate/{issuer_q}/{serial_q}/revocationstatus")
        revoked = data.get("revoked") if isinstance(data, dict) else None
        print(f"Stav před revokací: HTTP {status} revoked={revoked} "
              f"reason={data.get('revocation_reason') if isinstance(data, dict) else None}")
        if revoked is not True:
            status, data = call(
                "PUT",
                f"/v1/certificate/{issuer_q}/{serial_q}/revoke"
                "?reason=CESSATION_OF_OPERATION")
            msg = ""
            if isinstance(data, dict):
                msg = str(data.get("error_message") or data.get("errorMessage") or "")
            print(f"Revokace serial={cert['serial']}: HTTP {status} {msg[:200]}")
            if status not in (200, 201, 204) and "already" not in msg.lower() \
                    and "revoked" not in msg.lower():
                failures += 1
                continue
        status, data = call(
            "GET", f"/v1/certificate/{issuer_q}/{serial_q}/revocationstatus")
        revoked = data.get("revoked") if isinstance(data, dict) else None
        reason = data.get("revocation_reason") if isinstance(data, dict) else None
        print(f"Ověření serial={cert['serial']}: HTTP {status} "
              f"revoked={revoked} reason={reason}")
        if revoked is not True:
            failures += 1

    # Nové CRL, aby revokace byla vidět i mimo EJBCA databázi. Selhání
    # CRL revokaci neruší, jen se zaloguje.
    for issuer in sorted({c["issuer"] for c in found.values()}):
        status, _ = call(
            "POST", f"/v1/ca/{urllib.parse.quote(issuer, safe='')}/createcrl")
        print(f"Vytvoření CRL pro {issuer}: HTTP {status}")

    if failures:
        print(f"Úklid nedokončen: {failures} certifikátů se nepodařilo revokovat "
              "nebo ověřit.")
        sys.exit(1)
    print(f"Úklid hotový: {len(found)} certifikátů CN={TARGET_CN} je revokovaných. "
          "End entity rp-registrar se neměnila.")
PY
