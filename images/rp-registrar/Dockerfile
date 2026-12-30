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
# Přístupové certifikáty vydává interní access-ca místo EJBCA REST
# (issue #162). Upstream funkce getJsonBody, getTrustManagerOfCACertificate
# a http_post_requests_with_custom_ssl_context se nahradí delegací na
# app.access_ca (kopíruje se do image níže); cesta /wallet_rp/certificate
# pak volá POST {ACCESS_CA_URL}/v1/certificates s bearer tokenem ze
# Secretu access-ca-auth. DN včetně organizationIdentifier a SAN nese
# CSR registrátoru, access-ca je převezme z parametrů entity.
import re
text = ejbca_func.read_text()
replacements = [
    (r"def getJsonBody\(.*?\n(?=\ndef getTrustManagerOfCACertificate)",
     "def getJsonBody(certificateRequest, certificateAuthorityName, countryName):\n"
     "    from app.access_ca import build_payload\n"
     "    return build_payload(certificateRequest)\n"),
    (r"def getTrustManagerOfCACertificate\(.*?\n(?=\ndef http_post_requests)",
     "def getTrustManagerOfCACertificate(ManagementCA):\n"
     "    # P12 nese jen listový certifikát jako dosud; řetěz CA je v LoTE\n"
     "    # WRPACProviders a na veřejném /chain.pem access-ca.\n"
     "    return None\n"),
    (r"def http_post_requests_with_custom_ssl_context\(.*?\n(?=\ndef generateCertificateRequest)",
     "def http_post_requests_with_custom_ssl_context(trust_manager, key_manager_filepath, key_manager_password, url, json_body, headers):\n"
     "    from app.access_ca import EnrollResponse, enroll\n"
     "    return EnrollResponse(enroll(url, json_body, os.getenv('ACCESS_CA_TOKEN', '')))\n"),
]
for pattern, replacement in replacements:
    text, count = re.subn(pattern, replacement, text, flags=re.S)
    if count != 1:
        raise SystemExit(f"Patch access-ca registrátoru nenašel právě jeden cíl: {pattern}")
ejbca_func.write_text(text)
if "pkcs10enroll" in ejbca_func.read_text() or "build_payload" not in ejbca_func.read_text():
    raise SystemExit("Patch access-ca registrátoru se nepodařil.")
routes = pathlib.Path("/app/app/RPR_routes.py")
text = routes.read_text()
old = '    postUrl = "https://" + ejbca.cahost + "/ejbca/ejbca-rest-api/v1" + ejbca.endpoint'
new = '    postUrl = os.getenv("ACCESS_CA_URL", "http://access-ca:8080").rstrip("/") + "/v1/certificates"'
if text.count(old) != 1:
    raise SystemExit("Registrátor v0.2.2 nemá právě jeden postUrl EJBCA.")
routes.write_text(text.replace(old, new, 1))
if "ejbca.cahost" in routes.read_text():
    raise SystemExit("Patch postUrl access-ca registrátoru se nepodařil.")
# Status List sandboxu zná země CZ, WS a RC a vyžaduje skutečný API
# klíč; upstream posílá zemi FC a klíč test. Stav WRPRC musí brát ze
# země RC podepisované listem pod WRPRC Status CA, protože revokační
# služba LoTE WRPRCProviders nese právě WRPRC Status CA; země CZ je
# podepsaná listem pod PID Status CA a peněženka stav WRPRC
# z takové země neověří (REVOCATION_STATUS_UNKNOWN, 2026-12-30).
# Existující WRPRC s odkazem na zemi CZ peněženka neověří;
# je třeba je přeregistrovat, nové dostanou RC. Takto vznikl
# warning u verifieru 2026-12-30 (WRPRC z 2026-12-29).
routes = pathlib.Path("/app/app/RPR_routes.py")
text = routes.read_text()
for old, new in [
    ('"X-API-Key": "test"', '"X-API-Key": os.getenv("STATUS_LIST_API_KEY", "test")'),
    ('"country":"FC"', '"country":"RC"'),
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


# Upstream nemá update supportURI registrace. Záznam vzniklý s cizím
# supportURI (PID Issuer se supportURI verifieru, 2026-12-30) by nešel
# opravit ani nahradit, protože intended use patří jemu a remove
# posledního intended use upstream odmítá. Sandboxový endpoint
# POST /wallet_rp/update_support_uri supportURI nahradí; volá ho jen
# průvodce UI po ověření vazby na intended use šablony.
models = pathlib.Path("/app/app/models.py")
text = models.read_text()
addition = """

def update_wrp_support_uri(wrp_id, uris):
    try:
        connection = conn()
        if connection:
            cursor = connection.cursor()
            cursor.execute(
                "DELETE FROM wrp_support_uri WHERE wrp_id = %s",
                (wrp_id,))
            for uri in uris:
                cursor.execute(
                    "INSERT INTO wrp_support_uri (wrp_id, uri) "
                    "VALUES (%s, %s)", (wrp_id, uri))
            connection.commit()
            logger.info(
                "Wallet Relying Party Support Uri updated. "
                f"Wallet Relying Party ID: {wrp_id}")
            return len(uris)
    except pymysql.MySQLError as e:
        logger.error(f"Error updating Wallet Relying Party Support Uri : {e}")
        return None
    finally:
        if connection:
            cursor.close()
            connection.close()
"""
if "def update_wrp_support_uri" in text:
    raise SystemExit("models.py už update_wrp_support_uri obsahuje.")
models.write_text(text + addition)
routes = pathlib.Path("/app/app/RPR_routes.py")
text = routes.read_text()
addition = '''

@rpr.route('/wallet_rp/update_support_uri', methods=['POST'])
def update_wrp_support_uri_route():
    # Sandboxový endpoint (issue #162): upstream update supportURI
    # neumí, viz komentář v Dockerfile image registrátoru.
    data = request.get_json(silent=True)
    if not data:
        return error_response("Invalid or missing JSON body")
    missing = validate_required_fields(
        data, ["hash_pid", "wrp_id", "supportURI"])
    if missing:
        return error_response("Missing required fields.", missing)
    hash_pid = data.get("hash_pid")
    wrp_id = data.get("wrp_id")
    support_uris = data.get("supportURI", [])
    if not isinstance(support_uris, list) or not support_uris or not all(
            isinstance(uri, str) and uri.startswith("https://")
            for uri in support_uris):
        return error_invalid("supportURI must be a non-empty list of https URIs")
    user_id = db.check_user(hash_pid)
    if user_id is None:
        return error_invalid("Invalid hash_pid")
    if user_id != db.check_wrp(wrp_id):
        return error_invalid(
            f"Wallet Relying Party id {wrp_id} doesn't belong to this user")
    updated = db.update_wrp_support_uri(wrp_id, support_uris)
    if updated is None:
        return error_invalid("Support URI update failed")
    return update_response(
        "Wallet Relying Party Support URI updated successfully", updated)
'''
if "update_support_uri" in text:
    raise SystemExit("RPR_routes.py už update_support_uri obsahuje.")
routes.write_text(text + addition)
if "def update_wrp_support_uri" not in models.read_text():
    raise SystemExit("Patch update_support_uri v models.py se nepodařil.")
if "/wallet_rp/update_support_uri" not in routes.read_text():
    raise SystemExit("Patch update_support_uri v RPR_routes.py se nepodařil.")

# Upstream nemá update entitlements registrace. Existující registrace
# PID Issueru nese jen PID_Provider; mDL a learning credential jsou
# ne-kvalifikované EAA a WRPRC bez Non_Q_EAA_Provider jejich vydání
# nekryje (peněženka se zapnutou kontrolou registrací vydání
# zablokovala, 2026-12-30). Sandboxový endpoint
# POST /wallet_rp/update_entitlement chybějící entitlements doplní;
# volá ho jen průvodce UI a duplicity neinsertuje.
models = pathlib.Path("/app/app/models.py")
text = models.read_text()
addition = """

def add_wrp_entitlements(wrp_id, entitlements):
    try:
        connection = conn()
        if connection:
            cursor = connection.cursor()
            cursor.execute(
                "SELECT entitlement FROM wrp_entitlement "
                "WHERE wrp_id = %s", (wrp_id,))
            existing = {row[0] for row in cursor.fetchall()}
            added = 0
            for entitlement in entitlements:
                if entitlement in existing:
                    continue
                cursor.execute(
                    "INSERT INTO wrp_entitlement (wrp_id, entitlement) "
                    "VALUES (%s, %s)", (wrp_id, entitlement))
                added += 1
            connection.commit()
            logger.info(
                "Wallet Relying Party Entitlements updated. "
                f"Wallet Relying Party ID: {wrp_id}")
            return added
    except pymysql.MySQLError as e:
        logger.error(f"Error updating Wallet Relying Party Entitlements : {e}")
        return None
    finally:
        if connection:
            cursor.close()
            connection.close()
"""
if "def add_wrp_entitlements" in text:
    raise SystemExit("models.py už add_wrp_entitlements obsahuje.")
models.write_text(text + addition)
routes = pathlib.Path("/app/app/RPR_routes.py")
text = routes.read_text()
addition = '''

@rpr.route('/wallet_rp/update_entitlement', methods=['POST'])
def update_wrp_entitlement_route():
    # Sandboxový endpoint: upstream update entitlements neumí,
    # viz komentář v Dockerfile image registrátoru.
    data = request.get_json(silent=True)
    if not data:
        return error_response("Invalid or missing JSON body")
    missing = validate_required_fields(
        data, ["hash_pid", "wrp_id", "entitlements"])
    if missing:
        return error_response("Missing required fields.", missing)
    hash_pid = data.get("hash_pid")
    wrp_id = data.get("wrp_id")
    entitlements = data.get("entitlements", [])
    if not isinstance(entitlements, list) or not entitlements:
        return error_invalid("entitlements must be a non-empty list")
    for entitlement in entitlements:
        if entitlement not in cfgserv.relying_party["Entitlement"]:
            return error_invalid(
                "Invalid entitlement. Must be one of: "
                + ", ".join(cfgserv.relying_party["Entitlement"]))
    user_id = db.check_user(hash_pid)
    if user_id is None:
        return error_invalid("Invalid hash_pid")
    if user_id != db.check_wrp(wrp_id):
        return error_invalid(
            f"Wallet Relying Party id {wrp_id} doesn't belong to this user")
    added = db.add_wrp_entitlements(wrp_id, entitlements)
    if added is None:
        return error_invalid("Entitlement update failed")
    return update_response(
        "Wallet Relying Party Entitlements updated successfully", added)
'''
if "update_entitlement" in text:
    raise SystemExit("RPR_routes.py už update_entitlement obsahuje.")
routes.write_text(text + addition)
if "def add_wrp_entitlements" not in models.read_text():
    raise SystemExit("Patch update_entitlement v models.py se nepodařil.")
if "/wallet_rp/update_entitlement" not in routes.read_text():
    raise SystemExit("Patch update_entitlement v RPR_routes.py se nepodařil.")

PY

COPY access_ca.py /app/app/access_ca.py
RUN python -m py_compile /app/app/access_ca.py /app/app/EJBCA_and_DB_func.py /app/app/RPR_routes.py /app/app/models.py
WORKDIR /app
RUN python -m pip install --upgrade pip \
    && pip install --no-cache-dir -r app/requirements.txt
EXPOSE 5000
CMD ["flask", "--app", "app", "run", "--host=0.0.0.0", "--port=5000"]
