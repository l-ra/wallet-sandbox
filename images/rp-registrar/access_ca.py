"""Klient interní access-ca pro registrátor RP (issue #162).

Nahrazuje EJBCA REST: registrátor sestaví CSR s plným DN registrace
(včetně organizationIdentifier) a SAN z supportURI, access-ca certifikát
vydá a vrátí DER i sériové číslo v tvaru, který upstream cesta
``/wallet_rp/certificate`` čeká (``certificate`` + ``serial_number``).
Token se čte z prostředí podu (Secret ``access-ca-auth``) a nikdy se
neloguje.
"""
import json
import urllib.error
import urllib.parse
import urllib.request

from cryptography import x509

_SUBJECT_FIELDS = {
    "2.5.4.3": "common_name",
    "2.5.4.10": "organization",
    "2.5.4.11": "organizational_unit",
    "2.5.4.6": "country",
    "2.5.4.7": "locality",
    "2.5.4.8": "state",
    "2.5.4.97": "organization_identifier",
    "2.5.4.5": "serial_number",
    "2.5.4.42": "given_name",
    "2.5.4.4": "surname",
}


def build_payload(certificate_request_pem):
    """Z CSR registrátoru sestaví tělo POST /v1/certificates access-ca."""
    csr = x509.load_pem_x509_csr(certificate_request_pem.encode())
    subject = {}
    for attr in csr.subject:
        field = _SUBJECT_FIELDS.get(attr.oid.dotted_string)
        if field:
            subject[field] = attr.value
    san_dns, san_uri = [], []
    try:
        san = csr.extensions.get_extension_for_class(
            x509.SubjectAlternativeName).value
        san_dns = san.get_values_for_type(x509.DNSName)
        san_uri = san.get_values_for_type(x509.UniformResourceIdentifier)
    except x509.ExtensionNotFound:
        pass
    # access-ca vyžaduje DNS i URI SAN; chybějící stranu odvodíme z druhé.
    if not san_dns and san_uri:
        host = urllib.parse.urlparse(san_uri[0]).hostname
        if host:
            san_dns = [host]
    if not san_uri and san_dns:
        san_uri = [f"https://{san_dns[0]}/"]
    return {
        "csr_pem": certificate_request_pem,
        "subject": subject,
        "san_dns": san_dns,
        "san_uri": san_uri,
    }


class EnrollResponse:
    """Minimální náhrada requests.Response pro upstream cestu registrátoru."""

    def __init__(self, payload):
        self._payload = payload

    def json(self):
        return self._payload


def _call(method, url, token, body=None):
    if not token:
        raise RuntimeError(
            "Chybí ACCESS_CA_TOKEN (Secret access-ca-auth); "
            "přístupový certifikát nelze vydat.")
    req = urllib.request.Request(
        url, method=method,
        data=json.dumps(body).encode() if body is not None else None,
        headers={"Content-Type": "application/json",
                 "Accept": "application/json",
                 "Authorization": f"Bearer {token}"})
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as exc:
        detail = ""
        try:
            detail = json.loads(exc.read().decode()).get("detail", "")
        except Exception:
            pass
        raise RuntimeError(
            f"access-ca odmítla požadavek (HTTP {exc.code}): {detail}")
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RuntimeError(
            f"access-ca není dosažitelná: {exc.__class__.__name__}")


def enroll(url, payload, token):
    """Vydá certifikát; vrací dict s certificate (DER base64) a serial_number."""
    result = _call("POST", url, token, payload)
    try:
        return {"certificate": result["certificate_der_b64"],
                "serial_number": result["serial_number"]}
    except KeyError:
        raise RuntimeError("access-ca odpověděla bez certifikátu.")


def revoke(base_url, serial_number, token, reason="cessation_of_operation"):
    """Revokuje certifikát podle sériového čísla (ověřovací cesta)."""
    url = (base_url.rstrip("/")
           + f"/v1/certificates/{serial_number}/revoke")
    return _call("POST", url, token, {"reason": reason})
