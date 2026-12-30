#!/usr/bin/env python3
"""Vytvoří veřejný snímek PKI pro rozcestník z veřejných zdrojů sandboxu.

Čte podepsané LoTE seznamy, metadata PID Issueru a živý request verifieru
registrátoru. Zapisuje jen veřejné údaje certifikátů do
images/rozcestnik/html/pki.json. Privátní klíče ani tajné hodnoty se nečtou.
"""
import base64
import hashlib
import json
import re
import subprocess
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "images" / "rozcestnik" / "html" / "pki.json"
LISTS = ["PIDProviders", "WRPACProviders", "WRPRCProviders", "WalletProviders", "PubEAAProviders"]

DESCRIPTIONS = {
    "Wallet Sandbox Root CA": "Kořenová certifikační autorita sandboxové PKI. Vydává mezilehlé CA jednotlivých oblastí důvěry.",
    "Wallet Sandbox PID Issuer CA": "Mezilehlá CA vydavatele PID. Její certifikát je v LoTE PIDProviders jako kotva důvěry pro PID doklady.",
    "Wallet Sandbox PID Status CA": "Mezilehlá CA pro podepisování stavových seznamů PID (revokace). V LoTE PIDProviders je revokační službou.",
    "Wallet Sandbox PID Issuer": "Listový certifikát PID Issueru. Podepisuje vydané PID doklady a metadata issueru.",
    "Wallet Sandbox PID Status": "Listový certifikát pro podepisování stavových seznamů PID.",
    "Wallet Sandbox WRPAC CA": "Bootstrap mezilehlá CA z OpenSSL PKI pro přístupové certifikáty před registrací (PID Issuer, verifier). Kotva důvěry v LoTE WRPACProviders a nadřazená CA access-ca.",
    "Wallet Sandbox Access CA": "Podřízená CA pod bootstrap WRPAC CA (služba access-ca). Registrátor i hub shim přes ni vydávají přístupové certifikáty registrovaných relying parties včetně organizationIdentifier; veřejné CRL je na access-ca.sandbox.walletmap.eu. Samostatná entita v LoTE WRPACProviders.",
    "Wallet Sandbox WRPAC Status CA": "Mezilehlá CA pro stavové seznamy přístupových certifikátů. Revokační služba v LoTE WRPACProviders.",
    "Wallet Sandbox PID Issuer Access": "Bootstrap přístupový certifikát PID Issueru jako relying party (WRPAC z vlastní CA před registrací).",
    "Wallet Sandbox RP Verifier Access": "Přístupový certifikát verifieru registrátoru. Podepisuje OpenID4VP requesty při přihlášení PID.",
    "Wallet Sandbox WRPRC CA": "Mezilehlá CA pro registrační certifikáty (WRPRC). Kotva důvěry v LoTE WRPRCProviders.",
    "Wallet Sandbox WRPRC Status CA": "Mezilehlá CA pro stavové seznamy registračních certifikátů. Revokační služba v LoTE WRPRCProviders.",
    "Wallet Sandbox WRPRC Signer": "Listový certifikát podepisovatele registračních certifikátů (bootstrap WRPRC verifieru).",
    "Wallet Sandbox WRPRC Status": "Listový certifikát pro podepisování stavových seznamů registračních certifikátů (země RC Status Listu).",
    "Wallet Sandbox Wallet Provider CA": "Mezilehlá CA Wallet Provideru. Kotva důvěry v LoTE WalletProviders pro atestace instance peněženky.",
    "Wallet Sandbox Wallet Status CA": "Mezilehlá CA pro stavové seznamy peněženky. Revokační služba v LoTE WalletProviders.",
    "Wallet Sandbox Wallet Provider": "Listový certifikát Wallet Provideru. Podepisuje atestace instance peněženky (WIA/KA).",
    "Wallet Sandbox Wallet Status": "Listový certifikát pro podepisování stavových seznamů peněženky.",
    "Wallet Sandbox Pub-EAA CA": "Mezilehlá CA pro veřejné EAA (Pub-EAA). Kotva důvěry v LoTE PubEAAProviders.",
    "Wallet Sandbox Pub-EAA Status CA": "Mezilehlá CA pro stavové seznamy Pub-EAA. Revokační služba v LoTE PubEAAProviders.",
    "Wallet Sandbox LoTE Signer": "Podepisuje všechny LoTE seznamy důvěry. Jeho veřejný certifikát je vložený v sandboxovém APK peněženky.",
    "PID Issuer CA - CZ 02": "Samostatná self-signed CA v EJBCA, která dřív vydávala přístupové certifikáty registrovaných relying parties pro zemi CZ. V LoTE WRPACProviders zůstává, dokud Lu nepřeregistruje verifier a PID Issuer na certifikáty z access-ca.",
    "PID Issuer CA - EU 02": "Záložní samostatná self-signed CA v EJBCA. V LoTE WRPACProviders zůstává spolu s CZ CA, dokud Lu nepřeregistruje verifier a PID Issuer na certifikáty z access-ca.",
    "Wallet Sandbox TSA": "Certifikát interní časové autority (EKU timeStamping) pro RC signer registrátoru.",
    "ManagementCA": "Interní CA EJBCA kontejneru (quickstart). Vydává klientské certifikáty pro mTLS přístup k EJBCA REST a správě; není součástí sandboxové PKI ani LoTE.",
    "rp-registrar": "Klientský certifikát registrátoru RP pro mTLS volání EJBCA REST při vydávání přístupových certifikátů. Vydala ManagementCA, privátní klíč je v Secretu rp-registrar-ejbca.",
    "RP Verifier sandbox": "Registrovaný přístupový certifikát verifieru registrátoru, zatím vydaný EJBCA CA; po přeregistraci ho vydá access-ca. Podepisuje OpenID4VP requesty při přihlášení PID.",
    "PID Issuer sandbox": "Registrovaný přístupový certifikát PID Issueru, zatím vydaný EJBCA CA; po přeregistraci ho vydá access-ca. Nese metadata issueru a ověřuje ho peněženka při vydání PID.",
}

# Certifikáty, které nejsou veřejně stažitelné; v přehledu jsou jen s popisem.
PARENTS = {
    "Wallet Sandbox PID Issuer": "Wallet Sandbox PID Issuer CA",
    "Wallet Sandbox PID Status": "Wallet Sandbox PID Status CA",
    "Wallet Sandbox Wallet Provider": "Wallet Sandbox Wallet Provider CA",
    "Wallet Sandbox Wallet Status": "Wallet Sandbox Wallet Status CA",
    "Wallet Sandbox WRPRC Status": "Wallet Sandbox WRPRC Status CA",
    "Wallet Sandbox TSA": "Wallet Sandbox Root CA",
    # CA v EJBCA; jejich nadřazená autorita není veřejně známá.
    "PID Issuer CA - CZ 02": "",
    "PID Issuer CA - EU 02": "",
    "ManagementCA": "",
    "rp-registrar": "ManagementCA",
    "RP Verifier sandbox": "PID Issuer CA - CZ 02",
    "PID Issuer sandbox": "PID Issuer CA - CZ 02",
}

UNPUBLISHED = [
    "Wallet Sandbox Root CA",
    "Wallet Sandbox PID Issuer",
    "Wallet Sandbox PID Status",
    "Wallet Sandbox PID Issuer Access",
    "Wallet Sandbox Wallet Provider",
    "Wallet Sandbox Wallet Status",
    "Wallet Sandbox WRPRC Status",
    "PID Issuer CA - CZ 02",
    "PID Issuer CA - EU 02",
    "Wallet Sandbox TSA",
    "ManagementCA",
    "rp-registrar",
]


def get(url):
    # Veřejné zdroje občas vrátí neúplnou odpověď; pár pokusů stačí.
    last = None
    for _ in range(4):
        try:
            req = urllib.request.Request(url, headers={"Accept": "*/*", "User-Agent": "wallet-sandbox-snapshot"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode().strip()
        except Exception as exc:  # IncompleteRead, URLError, timeout
            last = exc
    raise last


def b64d(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def slug(cn):
    return re.sub(r"[^a-z0-9]+", "-", cn.lower()).strip("-")


def parse_cert(der_b64):
    der = base64.b64decode(der_b64)
    pem = "-----BEGIN CERTIFICATE-----\n" + "\n".join(
        der_b64[i:i + 64] for i in range(0, len(der_b64), 64)
    ) + "\n-----END CERTIFICATE-----\n"
    out = subprocess.run(
        ["openssl", "x509", "-noout", "-subject", "-issuer", "-serial",
         "-startdate", "-enddate", "-ext", "basicConstraints,subjectAltName,extendedKeyUsage"],
        input=pem, capture_output=True, text=True,
    ).stdout
    def field(name):
        m = re.search(rf"^{name}=(.*)$", out, re.M)
        return m.group(1).strip() if m else ""
    def cn(dn):
        m = re.search(r"CN\s*=\s*([^,]+)", dn)
        return m.group(1).strip() if m else dn
    san = re.search(r"Subject Alternative Name:.*\n\s*(.*)", out)
    eku = re.search(r"Extended Key Usage:.*\n\s*(.*)", out)
    return {
        "cn": cn(field("subject")),
        "subject": field("subject"),
        "issuer": field("issuer"),
        "issuerCn": cn(field("issuer")),
        "serial": field("serial"),
        "notBefore": field("notBefore"),
        "notAfter": field("notAfter"),
        "isCa": "CA:TRUE" in out,
        "san": san.group(1).strip() if san else "",
        "eku": eku.group(1).strip() if eku else "",
        "fingerprint": hashlib.sha256(der).hexdigest(),
    }


def main():
    certs = {}
    lists = []

    def add(der_b64, source):
        info = parse_cert(der_b64)
        entry = certs.setdefault(info["fingerprint"], {**info, "sources": []})
        if source not in entry["sources"]:
            entry["sources"].append(source)
        return entry

    for name in LISTS:
        jwt = get(f"https://trust.sandbox.walletmap.eu/{name}.jwt")
        head, payload, _ = jwt.split(".")
        header = json.loads(b64d(head))
        lote = json.loads(b64d(payload))["LoTE"]
        info = lote["ListAndSchemeInformation"]
        for der in header.get("x5c", []):
            add(der, f"podpis LoTE {name}")
        entities = []
        for entity in lote.get("TrustedEntitiesList", []):
            te = entity.get("TrustedEntityInformation", {})
            te_name = (te.get("TEName") or [{}])[0].get("value", "")
            services = []
            for svc in entity.get("TrustedEntityServices", []):
                si = svc.get("ServiceInformation", {})
                fps = []
                for cert in si.get("ServiceDigitalIdentity", {}).get("X509Certificates", []):
                    der = cert.get("val") if isinstance(cert, dict) else cert
                    if der:
                        fps.append(add(der, f"LoTE {name}")["fingerprint"])
                services.append({
                    "name": (si.get("ServiceName") or [{}])[0].get("value", ""),
                    "type": si.get("ServiceTypeIdentifier", ""),
                    "status": si.get("ServiceStatus", ""),
                    "certificates": fps,
                })
            entities.append({"name": te_name, "services": services})
        lists.append({
            "name": name,
            "url": f"https://trust.sandbox.walletmap.eu/{name}.jwt",
            "type": info.get("LoTEType", ""),
            "sequence": info.get("LoTESequenceNumber"),
            "issued": info.get("ListIssueDateTime", ""),
            "nextUpdate": info.get("NextUpdate", ""),
            "schemeName": (info.get("SchemeName") or [{}])[0].get("value", ""),
            "entities": entities,
        })

    # Metadata PID Issueru jsou podepsaný JWT; x5c je listový certifikát issueru.
    try:
        jwt = get("https://pid.sandbox.walletmap.eu/.well-known/openid-credential-issuer")
        header = json.loads(b64d(jwt.split(".")[0]))
        for der in header.get("x5c", []):
            add(der, "metadata PID Issueru")
    except Exception as e:  # snímek má vzniknout i bez tohoto zdroje
        print(f"metadata PID Issueru přeskočena: {e}", file=sys.stderr)

    # Živý request verifieru registrátoru: přístupový certifikát a WRPRC signer.
    # request_uri je jednorázové, při neúplné odpovědi se proto žádá čerstvá
    # výzva z /authentication, ne opakování stejné URL.
    try:
        from urllib.parse import parse_qs, urlparse
        request_jwt = None
        last = None
        for _ in range(8):
            try:
                auth = json.loads(get(
                    "https://rp-registry.sandbox.walletmap.eu/authentication"))
                qs = parse_qs(urlparse(auth["QR_code_url"]).query)
                request_jwt = get(qs["request_uri"][0])
                break
            except Exception as exc:
                last = exc
        if request_jwt is None:
            raise last
        header = json.loads(b64d(request_jwt.split(".")[0]))
        for der in header.get("x5c", []):
            add(der, "request verifieru registrátoru")
        payload = json.loads(b64d(request_jwt.split(".")[1]))
        for info in payload.get("verifier_info", []):
            data = info.get("data") or info.get("credential") or ""
            if isinstance(data, str) and data.count(".") == 2:
                rc_header = json.loads(b64d(data.split(".")[0]))
                for der in rc_header.get("x5c", []):
                    add(der, "bootstrap WRPRC verifieru")
    except Exception as e:
        print(f"request verifieru přeskočen: {e}", file=sys.stderr)

    result_certs = []
    for entry in certs.values():
        entry["id"] = slug(entry["cn"])
        entry["description"] = DESCRIPTIONS.get(entry["cn"], "")
        entry["parentCn"] = entry["issuerCn"] or PARENTS.get(entry["cn"], "")
        entry["published"] = True
        result_certs.append(entry)
    known = {c["cn"] for c in result_certs}
    for cn in UNPUBLISHED:
        if cn not in known:
            result_certs.append({
                "id": slug(cn), "cn": cn, "subject": "", "issuer": "", "issuerCn": "",
                "serial": "", "notBefore": "", "notAfter": "", "isCa": cn.endswith("CA") or " CA " in cn,
                "san": "", "eku": "", "fingerprint": "", "sources": [],
                "description": DESCRIPTIONS.get(cn, ""), "published": False,
                "parentCn": PARENTS.get(cn, ""),
            })
    result_certs.sort(key=lambda c: (not c["isCa"], c["cn"]))

    snapshot = {
        "generatedAt": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "certificates": result_certs,
        "lists": lists,
    }
    OUT.write_text(json.dumps(snapshot, ensure_ascii=False, indent=1) + "\n")
    print(f"Zapsáno {OUT}: {len(result_certs)} certifikátů, {len(lists)} seznamů.")


if __name__ == "__main__":
    main()
