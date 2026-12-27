FROM python:3.9.22-slim-bookworm
ARG VERSION=v0.2.2
ENV VERSION=${VERSION}
RUN python - <<'PY'
import io
import os
import pathlib
import shutil
import urllib.request
import zipfile

version = os.environ["VERSION"]
url = (
    "https://github.com/eu-digital-identity-wallet/"
    f"eudi-srv-web-relyingparty-registration-py/archive/refs/tags/{version}.zip"
)
with urllib.request.urlopen(url) as response:
    payload = response.read()
with zipfile.ZipFile(io.BytesIO(payload)) as archive:
    archive.extractall("/tmp")
matches = sorted(pathlib.Path("/tmp").glob("eudi-srv-web-relyingparty-registration-py-*"))
if len(matches) != 1:
    raise SystemExit("Archiv registrátoru RP nemá očekávaný kořenový adresář.")
shutil.move(str(matches[0]), "/app")
# Upstream v0.2.2 žádá intended_use_id TEST-01. Sandboxový verifier a bootstrap WRPRC používají rp-verifier-1.
routes = pathlib.Path("/app/app/RPR_routes.py")
text = routes.read_text()
old = '"intended_use_id": "TEST-01"'
new = '"intended_use_id": "rp-verifier-1"'
if text.count(old) != 1:
    raise SystemExit("Registrátor v0.2.2 nemá právě jeden intended_use_id TEST-01.")
routes.write_text(text.replace(old, new, 1))
if '"intended_use_id": "TEST-01"' in routes.read_text():
    raise SystemExit("Patch intended_use_id registrátoru se nepodařil.")
# Upstream do CSR přístupového certifikátu dává jen URI SAN ze supportURI.
# Verifier používá client_id x509_san_dns, proto CSR musí nést i DNS SAN
# z hostu supportURI, jinak peněženka request odmítne.
ejbca_func = pathlib.Path("/app/app/EJBCA_and_DB_func.py")
text = ejbca_func.read_text()
old = "    final_SubjectAlternativename.append(x509.UniformResourceIdentifier(uniformResourceIdentifier))"
new = (
    "    final_SubjectAlternativename.append(x509.UniformResourceIdentifier(uniformResourceIdentifier))\n"
    "    from urllib.parse import urlparse as _urlparse\n"
    "    _host = _urlparse(uniformResourceIdentifier).hostname\n"
    "    if _host:\n"
    "        final_SubjectAlternativename.append(x509.DNSName(_host))"
)
if text.count(old) != 1:
    raise SystemExit("Registrátor v0.2.2 nemá právě jeden URI SAN v CSR.")
ejbca_func.write_text(text.replace(old, new, 1))
if "x509.DNSName(_host)" not in ejbca_func.read_text():
    raise SystemExit("Patch DNS SAN registrátoru se nepodařil.")

# Upstream načítá důvěryhodné CA ze souborů .pem a klíčuje je podle issueru
# certifikátu CA. Sandboxová PID CA je intermediate pod kořenovou CA, takže
# issuer je kořen a ověření PID listu (issuer = PID CA) nikdy neprojde.
# Klíč musí být subject CA.
init = pathlib.Path("/app/app/__init__.py")
text = init.read_text()
old = "                    issuer=certificate.issuer"
new = "                    issuer=certificate.subject"
if text.count(old) != 1:
    raise SystemExit("Registrátor v0.2.2 nemá právě jeden issuer trusted CA.")
init.write_text(text.replace(old, new, 1))
if "issuer=certificate.subject" not in init.read_text():
    raise SystemExit("Patch trusted CA registrátoru se nepodařil.")
# Upstream endpoint EJBCA je zdvojený (.../pkcs10enroll/certificate/pkcs10enroll)
# a EJBCA na něj vrací 404. Správná cesta je jednoduchá.
ejbca_cfg = pathlib.Path("/app/app/app_config/EJBCA_config.py")
text = ejbca_cfg.read_text()
old = 'endpoint= "/certificate/pkcs10enroll/certificate/pkcs10enroll"'
new = 'endpoint= "/certificate/pkcs10enroll"'
if text.count(old) != 1:
    raise SystemExit("Registrátor v0.2.2 nemá právě jeden zdvojený EJBCA endpoint.")
ejbca_cfg.write_text(text.replace(old, new, 1))
if "pkcs10enroll/certificate" in ejbca_cfg.read_text():
    raise SystemExit("Patch EJBCA endpointu registrátoru se nepodařil.")
# EJBCA CE nezná organizationIdentifier jako DN pole EE profilu a enroll
# bez subject_dn validuje DN z CSR. Posíláme proto subject_dn bez
# organizationIdentifier; plné DN včetně něj nese CSR a cert profil má
# povolený DN override, takže se dostane do vydaného certifikátu.
text = ejbca_func.read_text()
old = "    return payload\n\ndef getTrustManagerOfCACertificate"
new = (
    "    try:\n"
    "        _csr = x509.load_pem_x509_csr(certificateRequest.encode())\n"
    "        _parts = []\n"
    "        for _attr in _csr.subject:\n"
    "            if _attr.oid.dotted_string == '2.5.4.97':\n"
    "                continue\n"
    "            _short = {'2.5.4.3': 'CN', '2.5.4.10': 'O', '2.5.4.6': 'C', '2.5.4.7': 'L', '2.5.4.8': 'ST'}.get(_attr.oid.dotted_string, _attr.oid.dotted_string)\n"
    "            _parts.append(f'{_short}={_attr.value}')\n"
    "        if _parts:\n"
    "            payload['subject_dn'] = ','.join(_parts)\n"
    "    except Exception:\n"
    "        pass\n"
    "    return payload\n\ndef getTrustManagerOfCACertificate"
)
if text.count(old) != 1:
    raise SystemExit("Registrátor v0.2.2 nemá právě jeden return payload v getJsonBody.")
ejbca_func.write_text(text.replace(old, new, 1))
if "payload['subject_dn']" not in ejbca_func.read_text():
    raise SystemExit("Patch subject_dn registrátoru se nepodařil.")
# Status List sandboxu zná země CZ a WS a vyžaduje skutečný API klíč;
# upstream posílá zemi FC a klíč test.
routes = pathlib.Path("/app/app/RPR_routes.py")
text = routes.read_text()
for old, new in [
    ('"X-API-Key": "test"', '"X-API-Key": os.getenv("STATUS_LIST_API_KEY", "test")'),
    ('"country":"FC"', '"country":"CZ"'),
]:
    if text.count(old) != 1:
        raise SystemExit(f"Registrátor v0.2.2 nemá právě jeden výskyt {old}.")
    text = text.replace(old, new, 1)
routes.write_text(text)

# WRPRC signer certifikát je v sandboxu PEM; upstream ho čte jako DER.
old = "cert = x509.load_der_x509_certificate(f.read(), default_backend())"
new = "cert = x509.load_pem_x509_certificate(f.read(), default_backend())"
if text.count(old) != 1:
    raise SystemExit("Registrátor v0.2.2 nemá právě jeden load_der WRPRC certifikátu.")
text = text.replace(old, new, 1)
routes.write_text(text)

PY

WORKDIR /app
RUN python -m pip install --upgrade pip \
    && pip install --no-cache-dir -r app/requirements.txt
EXPOSE 5000
CMD ["flask", "--app", "app", "run", "--host=0.0.0.0", "--port=5000"]
