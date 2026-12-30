#!/usr/bin/env python3
"""Backend UI registrátoru RP pro wallet-sandbox.

Bezpečnostní model:
- hash_pid z registrátoru drží backend v paměti session. Do URL ani logů
  se nikdy nedostane; prohlížeči ho vydá jen vědomá akce operátora
  (token pro EUDIPLO hub shim, /api/hub/token).
- Prohlížeč má jen HttpOnly session cookie a CSRF token.
- Výstupy certifikátů (PKCS#12, heslo, registrační JWT) jdou z backendu
  rovnou do Kubernetes Secretu; UI vidí jen názvy klíčů.
- RBAC ServiceAccountu je omezené na dva Secrety (viz chart).
"""
import base64
import hashlib
import json
import os
import re
import secrets
import ssl
import subprocess
import threading
import time
import uuid
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

try:
    import segno
except ImportError:  # lokální testy bez segno: QR se nevykreslí, deep link ano
    segno = None

PORT = int(os.environ.get("PORT", "8080"))
REGISTRAR_URL = os.environ.get(
    "REGISTRAR_URL", "https://rp-registry.sandbox.walletmap.eu"
).rstrip("/")
NAMESPACE = os.environ.get("NAMESPACE", "edw-sbx")
SECRET_NAME = os.environ.get("SECRET_NAME", "eudiplo-rp-registration")
ALLOWED_SECRETS = {"eudiplo-rp-registration", "rp-verifier-registration",
                   "pid-issuer-registration"}
TEMPLATE_SECRETS = {
    "eudiplo": "eudiplo-rp-registration",
    "pid-issuer": "pid-issuer-registration",
    "rp-verifier": "rp-verifier-registration",
}
# Cílový Secret určuje, čí registrace smí certifikáty nést. Přístupový
# certifikát odvozuje CN ze trade_name a SAN ze supportURI záznamu
# wallet_rp, takže zápis cizí registrace do Secretu (např. certifikát
# verifieru do pid-issuer-registration, opakovaně 2026-12-29/30) musí
# backend odmítnout ještě před vydáním, ne až etapa při přepnutí.
SECRET_REGISTRATIONS = {
    "eudiplo-rp-registration": {
        "trade_name": "EUDIPLO sandbox",
        "support_host": "rozcestnik.sandbox.walletmap.eu",
        "intended_use_identifier": "eudiplo-1",
    },
    "pid-issuer-registration": {
        "trade_name": "PID Issuer sandbox",
        "support_host": "pid.sandbox.walletmap.eu",
        "intended_use_identifier": "pid-issuer-1",
    },
    "rp-verifier-registration": {
        "trade_name": "RP Verifier sandbox",
        "support_host": "rp-verifier.sandbox.walletmap.eu",
        "intended_use_identifier": "rp-verifier-1",
    },
}
SECRET_WRITE_ENABLED = os.environ.get("SECRET_WRITE_ENABLED", "true") == "true"
K8S_API_URL = os.environ.get("K8S_API_URL", "https://kubernetes.default.svc").rstrip("/")
K8S_TOKEN_FILE = os.environ.get(
    "K8S_TOKEN_FILE", "/var/run/secrets/kubernetes.io/serviceaccount/token"
)
K8S_CA_FILE = os.environ.get(
    "K8S_CA_FILE", "/var/run/secrets/kubernetes.io/serviceaccount/ca.crt"
)
# Hub-kompatibilní shim (issue #101, varianta A): EUDIPLO volá Organization
# API německého EUDI Hubu, shim ho překládá na registrátor a access-ca
# (issue #162). Token access-ca čte pod ze Secretu access-ca-auth.
ACCESS_CA_URL = os.environ.get(
    "ACCESS_CA_URL", "http://access-ca:8080").rstrip("/")
# Read-only klient EUDIPLO (jen role issuance:read, Secret
# rp-registrar-ui-eudiplo) pro doplnění claims, když EUDIPLO v hub
# credential issuance/requestu pošle prázdné claims. Bez credentials
# shim dál používá zástupný claim. Tenant admin sem nepatří.
EUDIPLO_API_URL = os.environ.get(
    "EUDIPLO_API_URL", "https://eudiplo-api.sandbox.walletmap.eu").rstrip("/")
EUDIPLO_CLIENT_ID = os.environ.get("EUDIPLO_CLIENT_ID", "")
EUDIPLO_CLIENT_SECRET = os.environ.get("EUDIPLO_CLIENT_SECRET", "")
# Registrovaná identita EUDIPLO v sandboxu; DN přístupového certifikátu
# doplní access-ca podle registrace, ne podle CSR (CSR má jen CN=<keyId>).
HUB_ACCESS_SUBJECT = {
    "common_name": "EUDIPLO sandbox",
    "organization": "Wallet Sandbox",
    "country": "CZ",
    "organization_identifier": "EORCZ-CZ-SANDBOX-001",
}
HUB_ACCESS_SAN_DNS = ["eudiplo.sandbox.walletmap.eu", "eudiplo-api.sandbox.walletmap.eu"]
HUB_ACCESS_SAN_URI = ["https://eudiplo.sandbox.walletmap.eu/", "https://eudiplo-api.sandbox.walletmap.eu/"]
HUB_ORG_ID = "3f6b8f2e-7a1c-4d5e-9b0a-1c2d3e4f5a6b"  # EUDIPLO vyžaduje UUID
HUB_ORG = {
    "id": HUB_ORG_ID,
    "name": "Wallet Sandbox",
    "tradeName": "EUDIPLO sandbox",
    "identifier": {
        "type": "http://data.europa.eu/eudi/id/EORI-No",
        "value": "CZ-SANDBOX-001",
    },
    "supportUri": "https://rozcestnik.sandbox.walletmap.eu/",
    "infoUri": "https://rozcestnik.sandbox.walletmap.eu/",
    "privacyPolicyUri": "https://rozcestnik.sandbox.walletmap.eu/policy/eudiplo#privacy",
    "serviceDescription": [
        {"lang": "de", "content": "EUDIPLO Sandbox des Wallet-Sandbox-Projekts"},
        {"lang": "en", "content": "EUDIPLO sandbox of the wallet-sandbox project"},
        {"lang": "cs", "content": "EUDIPLO sandbox projektu wallet-sandbox"},
    ],
}
SESSION_TTL = 30 * 60
AUTH_TTL = 10 * 60
STATIC_DIR = Path(__file__).resolve().parent / "static"

ALLOWED_ENTITIES = {
    "law", "legal_person", "natural_person", "identifier", "legal_entity",
    "policy", "provider", "credential", "intended_use",
    "provided_attestation", "supervisory_authority", "wallet_rp",
}
ALLOWED_JWT_KEYS = {
    "registration.jwt", "registration-sdjwt.jwt",
    "registration-issuer.jwt", "registration-eaa.jwt",
}

_sessions = {}
_lock = threading.Lock()
_auth_starts = {}
# Stav shimu jen v paměti procesu: restart ztrácí mapování a seznamy.
# Stažení certifikátů v EUDIPLO probíhá hned po vytvoření, takže to stačí.
_hub = {"credential_requests": {}, "credential_issuances": {},
        "access_certificates": {}, "registration_certificates": {}}
_hub_token_cache = {}  # sha256(token) -> čas ověření; token sám se nedrží
_eudiplo_token_cache = {"token": "", "expires": 0.0}
_eudiplo_lock = threading.Lock()


def now():
    return time.time()


def new_session():
    sid = secrets.token_urlsafe(32)
    with _lock:
        _sessions[sid] = {
            "created": now(), "csrf": secrets.token_urlsafe(24),
            "presentation_id": None, "auth_started": 0,
            "hash_pid": None, "last_registration": None,
        }
    return sid


def get_session(sid):
    if not sid:
        return None
    with _lock:
        sess = _sessions.get(sid)
        if sess and now() - sess["created"] > SESSION_TTL:
            del _sessions[sid]
            return None
        return sess


class RegistrarError(Exception):
    def __init__(self, status, message):
        self.status = status
        self.message = message


def registrar(method, path, body=None, params=None):
    url = REGISTRAR_URL + path
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        url, data=data, method=method,
        headers={"Content-Type": "application/json", "Accept": "application/json"},
    )
    try:
        with urllib.request.urlopen(req, timeout=30) as resp:
            raw = resp.read().decode("utf-8", "replace")
            status = resp.status
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        status = exc.code
    except (urllib.error.URLError, TimeoutError, OSError) as exc:
        raise RegistrarError(502, f"Registrátor není dosažitelný: {exc.__class__.__name__}")
    try:
        parsed = json.loads(raw)
    except ValueError:
        parsed = raw.strip()
    if status >= 400:
        message = ""
        if isinstance(parsed, dict):
            message = str(parsed.get("message") or parsed.get("error") or "")
        raise RegistrarError(status, message or f"Registrátor vrátil HTTP {status}.")
    return parsed


def k8s(method, path, body=None):
    token = os.environ.get("K8S_TOKEN", "")
    if not token and Path(K8S_TOKEN_FILE).exists():
        token = Path(K8S_TOKEN_FILE).read_text().strip()
    ctx = None
    if K8S_API_URL.startswith("https://") and Path(K8S_CA_FILE).exists():
        ctx = ssl.create_default_context(cafile=K8S_CA_FILE)
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(
        K8S_API_URL + path, data=data, method=method,
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
            "Accept": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=20, context=ctx) as resp:
            return resp.status, json.loads(resp.read().decode() or "{}")
    except urllib.error.HTTPError as exc:
        raw = exc.read().decode("utf-8", "replace")
        try:
            return exc.code, json.loads(raw)
        except ValueError:
            return exc.code, {}


def secret_path(name=SECRET_NAME):
    return f"/api/v1/namespaces/{NAMESPACE}/secrets/{name}"


def write_secret(values, name=SECRET_NAME):
    """values: {klíč: bytes}. Vrací seznam zapsaných klíčů. Hodnoty neloguje."""
    if not SECRET_WRITE_ENABLED:
        raise RegistrarError(403, "Zápis do Secretu je v této instalaci vypnutý.")
    encoded = {k: base64.b64encode(v).decode() for k, v in values.items()}
    status, existing = k8s("GET", secret_path(name))
    if status == 404:
        body = {
            "apiVersion": "v1", "kind": "Secret",
            "metadata": {"name": name, "namespace": NAMESPACE},
            "type": "Opaque", "data": encoded,
        }
        status, _ = k8s(
            "POST", f"/api/v1/namespaces/{NAMESPACE}/secrets", body)
        if status not in (200, 201):
            raise RegistrarError(502, f"Kubernetes API odmítlo založení Secretu (HTTP {status}).")
    elif status == 200:
        data = dict(existing.get("data") or {})
        data.update(encoded)
        body = {
            "apiVersion": "v1", "kind": "Secret",
            "metadata": {
                "name": name, "namespace": NAMESPACE,
                "resourceVersion": existing.get("metadata", {}).get("resourceVersion"),
            },
            "type": existing.get("type", "Opaque"), "data": data,
        }
        status, _ = k8s("PUT", secret_path(name), body)
        if status != 200:
            raise RegistrarError(502, f"Kubernetes API odmítlo zápis Secretu (HTTP {status}).")
    else:
        raise RegistrarError(502, f"Kubernetes API vrátilo HTTP {status} při čtení Secretu.")
    return sorted(values)


def first_id(create_result):
    data = create_result.get("data") if isinstance(create_result, dict) else None
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list) and value:
                return value[0]
    raise RegistrarError(502, "Registrátor nevrátil ID vytvořené entity.")


def list_items(hash_pid, entity):
    result = registrar("POST", f"/{entity}/list", {"hash_pid": hash_pid})
    data = result.get("data") if isinstance(result, dict) else None
    if isinstance(data, dict):
        for value in data.values():
            if isinstance(value, list):
                return value
    return []


# Vlastní ID každé entity registrátoru. Nikdy se nesmí vzít první
# klíč končící _id: Flask jsonify řadí klíče abecedně, takže záznam
# wallet_rp nese provider_id (sdílený všemi registracemi) před wrp_id
# a průvodce vracel wrp_id=1 pro všechny šablony (2026-12-30).
# Záznam provider zase nese legal_entity_id před provider_id.
ENTITY_ID_KEYS = {
    "law": ("law_id",),
    "legal_person": ("legal_person_id",),
    "identifier": ("identifier_id",),
    "legal_entity": ("legal_entity_id",),
    "policy": ("policy_id",),
    "provider": ("provider_id",),
    "credential": ("credential_id",),
    "intended_use": ("intended_use_id",),
    "provided_attestation": ("provided_attestation_id",),
    "supervisory_authority": ("supervisory_authority_id",),
    # Mock v testu ukládá wallet_rp_id, reálný registrátor wrp_id.
    "wallet_rp": ("wrp_id", "wallet_rp_id"),
}


def item_id(item, entity=None):
    if not isinstance(item, dict):
        return None
    for key in ENTITY_ID_KEYS.get(entity, ()):
        value = item.get(key)
        if isinstance(value, int):
            return value
    if entity is None and isinstance(item.get("id"), int):
        return item["id"]
    return None


def _contains_exact(value, marker):
    """True, když marker je přesnou hodnotou někde v JSON struktuře.

    Podřetězec nestačí: marker "1" by se našel v JSONu cizí registrace
    a průvodce by znovu použil její intended use (chyba z 2026-12-29,
    kdy se certifikát PID Issueru vydal pro registraci verifieru).
    """
    if isinstance(value, str):
        return value == marker
    if isinstance(value, list):
        return any(_contains_exact(item, marker) for item in value)
    if isinstance(value, dict):
        return any(_contains_exact(item, marker) for item in value.values())
    return False


def _contains_key_exact(value, key, marker):
    """True, když hodnota pod klíčem key přesně odpovídá markeru."""
    if isinstance(value, dict):
        if key in value and _contains_exact(value[key], marker):
            return True
        return any(_contains_key_exact(item, key, marker)
                   for item in value.values())
    if isinstance(value, list):
        return any(_contains_key_exact(item, key, marker) for item in value)
    return False


def find_existing(items, marker, match_key=None, entity=None):
    """Najde položku s přesnou shodou markeru; vrací její ID.

    S match_key se marker porovnává jen s hodnotou daného klíče
    (např. intendedUseIdentifier; může jít o více tvarů klíče, reálný
    registrátor vrací trade_name, create payload tradeName), jinak
    s libovolnou přesnou řetězcovou hodnotou položky. Nikdy podřetězcově.
    """
    if not marker:
        return None
    keys = (match_key,) if isinstance(match_key, str) else tuple(
        match_key or ())
    if keys and any(_has_key(item, key) for item in items for key in keys):
        matcher = lambda item: any(
            _contains_key_exact(item, key, marker) for key in keys)
    else:
        matcher = lambda item: _contains_exact(item, marker)
    for item in items:
        if matcher(item):
            found = item_id(item, entity)
            if found is not None:
                return found
    return None


def _has_key(value, key):
    if isinstance(value, dict):
        return key in value or any(_has_key(item, key)
                                    for item in value.values())
    if isinstance(value, list):
        return any(_has_key(item, key) for item in value)
    return False


def ensure_entity(hash_pid, entity, marker, payload, steps, label,
                  match_key=None):
    existing = find_existing(list_items(hash_pid, entity), marker,
                             match_key=match_key, entity=entity)
    if existing is not None:
        steps.append({"step": label, "id": existing, "reused": True})
        return existing
    body = {"hash_pid": hash_pid}
    body.update(payload)
    created = first_id(registrar("POST", f"/{entity}/create", body))
    steps.append({"step": label, "id": created, "reused": False})
    return created


def _item_by_id(items, wanted_id, entity):
    for item in items:
        if isinstance(item, dict) and item_id(item, entity) == wanted_id:
            return item
    return None


def validate_certificate_target(hash_pid, wrp_id, intended_use_id,
                                secret_name, iu_identifier=None):
    """Ověří, že wrp_id/intended_use_id patří registraci cílového Secretu.

    Registrátor vydá přístupový certifikát s CN = trade_name a SAN
    z supportURI záznamu wallet_rp a WRPRC pro dané intended use.
    Bez téhle kontroly UI zapsalo certifikát verifieru do Secretu
    PID Issueru a etapa 04 přepnutí odmítla kvůli SAN. Vrací popis
    registrace pro odpověď a log; při neshodě vyhodí RegistrarError
    a nic se nevydá ani nezapíše.
    """
    expected = SECRET_REGISTRATIONS[secret_name]
    wrp = _item_by_id(list_items(hash_pid, "wallet_rp"), wrp_id, "wallet_rp")
    if wrp is None:
        raise RegistrarError(
            400, f"Registrace wallet_rp id {wrp_id} v registrátoru "
                 f"neexistuje; spusť průvodce znovu.")
    # Reálný registrátor vrací trade_name, mock a create payload tradeName.
    trade_name = wrp.get("trade_name") or wrp.get("tradeName")
    support_uris = wrp.get("supportURI") or []
    if isinstance(support_uris, str):
        support_uris = [support_uris]
    support_hosts = [urllib.parse.urlparse(uri).hostname
                     for uri in support_uris if isinstance(uri, str)]
    intended = _item_by_id(
        list_items(hash_pid, "intended_use"), intended_use_id,
        "intended_use")
    if intended is None:
        raise RegistrarError(
            400, f"Intended use id {intended_use_id} v registrátoru "
                 f"neexistuje; spusť průvodce znovu.")
    identifier = intended.get("intendedUseIdentifier")
    problems = []
    if trade_name != expected["trade_name"]:
        problems.append(
            f"registrace je {trade_name!r}, ne {expected['trade_name']!r}")
    if expected["support_host"] not in support_hosts:
        problems.append(
            f"supportURI registrace je {support_uris}, "
            f"ne host {expected['support_host']}")
    if identifier != expected["intended_use_identifier"]:
        problems.append(
            f"intended use je {identifier!r}, "
            f"ne {expected['intended_use_identifier']!r}")
    if iu_identifier and iu_identifier != identifier:
        problems.append(
            f"formulář posílá intended_use_identifier {iu_identifier!r}, "
            f"registrátor má {identifier!r}")
    # Vazba intended use na registraci: reálný tvar nese wrp_id
    # u intended use a intendedUses u wallet_rp, mock intendedUse_ids.
    owner = intended.get("wrp_id")
    if isinstance(owner, int) and owner != wrp_id:
        problems.append(
            f"intended use patří registraci wrp_id {owner}, ne {wrp_id}")
    linked = [entry.get("id") for entry in wrp.get("intendedUses") or []
              if isinstance(entry, dict)
              and isinstance(entry.get("id"), int)]
    linked += [value for value in wrp.get("intendedUse_ids") or []
               if isinstance(value, int)]
    if linked and intended_use_id not in linked:
        problems.append(
            f"intended use id {intended_use_id} není navázané na "
            f"registraci wrp_id {wrp_id}")
    if problems:
        raise RegistrarError(
            400, f"Certifikáty se nevydají: pro Secret {secret_name} "
                 + "; ".join(problems)
                 + ". Spusť průvodce správné šablony a hned po něm "
                   "generuj certifikáty.")
    return {"trade_name": trade_name, "supportURI": support_uris,
            "intended_use_identifier": identifier}


def credential_meta(fmt, type_value):
    """Meta dokladu jako objekt podle formátu, jak registrátor vyžaduje."""
    if fmt == "dc+sd-jwt":
        return {"vct_values": [type_value]}
    return {"doctype_value": type_value}


def ensure_credential(hash_pid, cred, steps):
    """Credential entita se hledá přesnou shodou formátu, meta a cest claims."""
    claims = [{"path": [str(seg) for seg in claim.get("path") or []]}
              for claim in cred.get("claims") or []]
    meta = credential_meta(cred["format"], cred["type"])
    wanted = sorted(tuple(c["path"]) for c in claims)
    for item in list_items(hash_pid, "credential"):
        if not isinstance(item, dict):
            continue
        have = sorted(
            tuple(c.get("path") or []) for c in item.get("claims") or []
            if isinstance(c, dict))
        if item.get("format") == cred["format"] \
                and item.get("meta") == meta and have == wanted:
            found = item_id(item, "credential")
            if found is not None:
                steps.append({"step": f"Požadovaný doklad ({cred['type']})",
                              "id": found, "reused": True})
                return found
    created = first_id(registrar("POST", "/credential/create", {
        "hash_pid": hash_pid,
        "credentials": [{"format": cred["format"], "meta": meta,
                         "claims": claims}],
    }))
    steps.append({"step": f"Požadovaný doklad ({cred['type']})",
                  "id": created, "reused": False})
    return created


def sync_intended_use_credentials(hash_pid, intended_use_id,
                                  credential_ids, steps):
    """Doplní chybějící credential vazby existujícího intended use.

    ensure_entity existující intended use jen znovu použije, takže bez
    synchronizace by rozšíření šablony (PID Issuer o mDL a learning
    credential, 2026-12-30) do registrace nikdy nepropsalo a nový
    WRPRC by dál kryl jen PID. Update endpoint registrátoru duplicity
    nehlídá, proto se posílají jen chybějící ID podle list výpisu.
    """
    item = _item_by_id(list_items(hash_pid, "intended_use"),
                       intended_use_id, "intended_use") or {}
    existing = {entry.get("credential_id")
                for entry in item.get("credentials") or []
                if isinstance(entry, dict)}
    existing |= {value for value in item.get("credential_ids") or []
                 if isinstance(value, int)}
    missing = [cid for cid in credential_ids if cid not in existing]
    if missing:
        registrar("POST", "/intended_use/update_credential", {
            "hash_pid": hash_pid, "intended_use_id": intended_use_id,
            "credential_ids": missing,
        })
        steps.append({"step": "Doplněné doklady intended use",
                      "id": intended_use_id, "reused": False,
                      "added": missing})


def sync_wallet_rp_associations(hash_pid, wrp_id, provided_ids,
                                entitlements, steps, intended_use_id=None):
    """Doplní chybějící vazby existující registrace.

    Existující registrace se jen znovu použije, takže bez synchronizace
    by nový WRPRC nekryl mDL ani learning credential a nové intended
    use z hub shimu (hub-*, hub-iss-*) by zůstalo bez vazby na wallet_rp:
    registrátor pak /intended_use/certificate odmítne HTTP 400
    "doesn't have a Wallet Relying Party associated" (2026-12-30,
    intended use 7 registrace EUDIPLO wrp_id 3). Vazbu doplní upstream
    /wallet_rp/update_intended_use; volá se jen když v list výpisu
    registrace chybí, protože upstream odmítá i opakované navázání.
    Entitlements upstream aktualizovat neumí, proto sandboxový
    endpoint /wallet_rp/update_entitlement.
    """
    item = _item_by_id(list_items(hash_pid, "wallet_rp"), wrp_id,
                       "wallet_rp") or {}
    if intended_use_id is not None:
        linked = {entry.get("id")
                  for entry in item.get("intendedUses") or []
                  if isinstance(entry, dict)}
        linked |= {value for value in item.get("intendedUse_ids") or []
                   if isinstance(value, int)}
        if intended_use_id not in linked:
            registrar("POST", "/wallet_rp/update_intended_use", {
                "hash_pid": hash_pid, "wrp_id": wrp_id,
                "intended_use_ids": [intended_use_id],
            })
            steps.append({"step": "Navázané intended use na registraci",
                          "id": wrp_id, "reused": False,
                          "added": [intended_use_id]})
    existing_provided = {entry.get("id")
                         for entry in item.get("providedAttestation") or []
                         if isinstance(entry, dict)}
    existing_provided |= {value
                          for value in item.get("providesAttestations_id")
                          or [] if isinstance(value, int)}
    missing_provided = [pid for pid in provided_ids
                        if pid not in existing_provided]
    if missing_provided:
        registrar("POST", "/wallet_rp/update_provided_attestation", {
            "hash_pid": hash_pid, "wrp_id": wrp_id,
            "provided_attestation_ids": missing_provided,
        })
        steps.append({"step": "Doplněné poskytované atestace",
                      "id": wrp_id, "reused": False,
                      "added": missing_provided})
    existing_entitlements = set(item.get("entitlements") or [])
    missing_entitlements = [value for value in entitlements
                            if value not in existing_entitlements]
    if missing_entitlements:
        registrar("POST", "/wallet_rp/update_entitlement", {
            "hash_pid": hash_pid, "wrp_id": wrp_id,
            "entitlements": missing_entitlements,
        })
        steps.append({"step": "Doplněné entitlements registrace",
                      "id": wrp_id, "reused": False,
                      "added": missing_entitlements})


def _wrp_support_uris(item):
    uris = item.get("supportURI") or []
    if isinstance(uris, str):
        uris = [uris]
    return [uri for uri in uris if isinstance(uri, str)]


def ensure_wallet_rp(hash_pid, fields, iu_identifier, payload, steps):
    """Najde, opraví, nebo vytvoří registraci wallet_rp šablony.

    Kandidáti se hledají přesnou shodou trade name na nejvyšší úrovni
    záznamu. Přednost má kandidát, jehož supportURI nese host šablony
    (duplicitní starší záznam se špatným supportURI se přeskočí).
    Když žádný kandidát host nenese, ale některý má navázané intended
    use šablony, jeho supportURI se opraví přes sandboxový endpoint
    registrátoru /wallet_rp/update_support_uri; upstream update
    supportURI neumí a záznam vzniklý s cizím supportURI (PID Issuer
    se supportURI verifieru, 2026-12-30) by jinak nešel použít ani
    nahradit, protože intended use patří jemu. Kandidát bez vazby na
    intended use šablony se nikdy nepřepisuje.
    """
    expected_host = urllib.parse.urlparse(fields["supportURI"]).hostname
    candidates = []
    for item in list_items(hash_pid, "wallet_rp"):
        if not isinstance(item, dict):
            continue
        trade = item.get("trade_name") or item.get("tradeName")
        if trade == fields["tradeName"] and item_id(item, "wallet_rp") is not None:
            candidates.append(item)
    for item in candidates:
        hosts = [urllib.parse.urlparse(uri).hostname
                 for uri in _wrp_support_uris(item)]
        if expected_host in hosts:
            steps.append({"step": "Wallet Relying Party",
                          "id": item_id(item, "wallet_rp"), "reused": True})
            return item_id(item, "wallet_rp")
    for item in candidates:
        linked = [entry.get("identifier")
                  for entry in item.get("intendedUses") or []
                  if isinstance(entry, dict)]
        if iu_identifier in linked:
            registrar("POST", "/wallet_rp/update_support_uri", {
                "hash_pid": hash_pid, "wrp_id": item_id(item, "wallet_rp"),
                "supportURI": [fields["supportURI"]],
            })
            steps.append({"step": "Wallet Relying Party (opravené "
                                  "supportURI)",
                          "id": item_id(item, "wallet_rp"), "reused": True})
            return item_id(item, "wallet_rp")
    if candidates:
        popis = "; ".join(
            f"wrp_id {item_id(item, 'wallet_rp')} supportURI "
            f"{_wrp_support_uris(item)}" for item in candidates)
        raise RegistrarError(
            409, f"Existující registrace {fields['tradeName']!r} nemá "
                 f"supportURI {fields['supportURI']} ani navázané "
                 f"intended use {iu_identifier!r} ({popis}); "
                 f"certifikát by nesl cizí SAN a záznam se bez vazby "
                 f"na intended use šablony nepřepisuje.")
    body = {"hash_pid": hash_pid}
    body.update(payload)
    created = first_id(registrar("POST", "/wallet_rp/create", body))
    steps.append({"step": "Wallet Relying Party", "id": created,
                  "reused": False})
    return created


def run_wizard(hash_pid, template, fields, hub_credentials=None,
               purpose_texts=None, privacy_policy_uri=None,
               intended_identifier=None, hub_issuer=False):
    if template not in ("eudiplo", "pid-issuer", "rp-verifier"):
        raise RegistrarError(400, "Neznámá šablona registrace.")
    f = {
        "legalName": "Wallet Sandbox",
        "tradeName": {
            "eudiplo": "EUDIPLO sandbox",
            "pid-issuer": "PID Issuer sandbox",
            "rp-verifier": "RP Verifier sandbox",
        }[template],
        "country": "CZ",
        "email": "operator@sandbox.walletmap.eu",
        "phone": "+420000000000",
        "postalAddress": "Sandbox, Praha",
        "identifier": "CZ-SANDBOX-001",
        "identifierType": "http://data.europa.eu/eudi/id/EORI-No",
        "supportURI": {
            "eudiplo": "https://rozcestnik.sandbox.walletmap.eu/",
            "pid-issuer": "https://pid.sandbox.walletmap.eu/",
            "rp-verifier": "https://rp-verifier.sandbox.walletmap.eu/",
        }[template],
        "registryURI": "https://rp-registry.sandbox.walletmap.eu/",
        # Identifikátory intended use jsou globálně unikátní napříč WRP;
        # každá šablona má vlastní, nikdy holé "1".
        "intendedUseIdentifier": {
            "eudiplo": "eudiplo-1",
            "pid-issuer": "pid-issuer-1",
            "rp-verifier": "rp-verifier-1",
        }[template],
        "purpose": {
            "eudiplo": "Ověření jména a příjmení z PID v sandboxu",
            "pid-issuer": "Vydávání PID v sandboxu",
            "rp-verifier": "Přihlášení operátora do registrátoru RP",
        }[template],
    }
    for key, value in (fields or {}).items():
        if key in f and isinstance(value, str) and value.strip():
            f[key] = value.strip()
    steps = []

    law_id = ensure_entity(
        hash_pid, "law", "GDPR-ART-6",
        {"law": [{"legislativeIdentifier": "GDPR-ART-6",
                  "legalBasis": ["consent", "contract"]}]},
        steps, "Zákon (law)")
    legal_person_id = ensure_entity(
        hash_pid, "legal_person", f["legalName"],
        {"legalPerson": [{"legalName": [f["legalName"]], "law": [law_id]}]},
        steps, "Právnická osoba")
    identifier_id = ensure_entity(
        hash_pid, "identifier", f["identifier"],
        {"identifier": [{"identifier": f["identifier"],
                         "type": f["identifierType"]}]},
        steps, "Identifikátor")
    legal_entity_id = ensure_entity(
        hash_pid, "legal_entity", f["legalName"],
        {"legal_entity": [{
            "country": f["country"], "email": [f["email"]],
            "identifiers": [identifier_id],
            "infoURI": [f["supportURI"]],
            "legal_person_id": legal_person_id,
            "phone": [f["phone"]], "postalAddress": [f["postalAddress"]],
        }]},
        steps, "Právní entita")
    policy_uri = f"https://rozcestnik.sandbox.walletmap.eu/policy/{template}"
    privacy_uri = privacy_policy_uri or (policy_uri + "#privacy")
    wrp_policy_id = ensure_entity(
        hash_pid, "policy", policy_uri + "#wrp",
        {"policy": [{
            "intention": "wrp", "policyURI": policy_uri + "#wrp",
            "type": "http://data.europa.eu/eudi/policy/trust-service-practice-statement",
        }]},
        steps, "Politika WRP")
    privacy_policy_id = ensure_entity(
        hash_pid, "policy", privacy_uri,
        {"policy": [{
            "intention": "intended_use", "policyURI": privacy_uri,
            "type": "http://data.europa.eu/eudi/policy/privacy-statement",
        }]},
        steps, "Politika soukromí")
    provider_type = "PID_Provider" if template == "pid-issuer" else "Service_Provider"
    provider_id = ensure_entity(
        hash_pid, "provider", provider_type,
        {"provider": [{
            "legalEntityId": legal_entity_id, "policy_id": [wrp_policy_id],
            "providerType": provider_type, "x5c": [],
        }]},
        steps, "Poskytovatel (provider)")
    credential_ids = []
    if hub_credentials:
        for cred in hub_credentials:
            credential_ids.append(ensure_credential(hash_pid, cred, steps))
        provided_ids = []
        if template == "pid-issuer" or hub_issuer:
            for cred in hub_credentials:
                provided_ids.append(ensure_entity(
                    hash_pid, "provided_attestation", cred["type"],
                    {"providesAttestations": [{
                        "format": cred["format"],
                        "meta": credential_meta(cred["format"], cred["type"]),
                    }]},
                    steps, f"Poskytovaná atestace ({cred['type']})"))
    elif template == "rp-verifier":
        # Přesně atributy, které registrátor při přihlášení v DCQL žádá.
        credential_id = ensure_credential(hash_pid, {
            "format": "mso_mdoc", "type": "eu.europa.ec.eudi.pid.1",
            "claims": [{"path": ["eu.europa.ec.eudi.pid.1", attr]} for attr in (
                "family_name", "given_name", "birth_date",
                "issuing_authority", "issuing_country")],
        }, steps)
        credential_ids = [credential_id]
        provided_ids = []
    elif template == "eudiplo":
        credential_id = ensure_credential(hash_pid, {
            "format": "mso_mdoc", "type": "eu.europa.ec.eudi.pid.1",
            "claims": [{"path": ["eu.europa.ec.eudi.pid.1", attr]} for attr in (
                "given_name", "family_name")],
        }, steps)
        credential_ids = [credential_id]
        provided_ids = []
    else:
        # Registrace kryje všechny typy, které PID Issuer nabízí
        # v metadatech. Jen PID v WRPRC znamenalo, že peněženka se
        # zapnutou kontrolou registrací mDL a learning credential
        # zablokovala jako nekryté (2026-12-30).
        credential_ids = []
        provided_ids = []
        for cred in (
            {"format": "mso_mdoc", "type": "eu.europa.ec.eudi.pid.1",
             "claims": [{"path": ["eu.europa.ec.eudi.pid.1",
                                  "given_name"]}]},
            {"format": "dc+sd-jwt", "type": "urn:eudi:pid:1",
             "claims": [{"path": ["given_name"]}]},
            {"format": "mso_mdoc", "type": "org.iso.18013.5.1.mDL",
             "claims": [{"path": ["org.iso.18013.5.1", "given_name"]}]},
            {"format": "dc+sd-jwt",
             "type": "urn:eu.europa.ec.eudi:learning:credential:1",
             "claims": [{"path": ["given_name"]}]},
        ):
            credential_ids.append(ensure_credential(hash_pid, cred, steps))
            provided_ids.append(ensure_entity(
                hash_pid, "provided_attestation", cred["type"],
                {"providesAttestations": [{
                    "format": cred["format"],
                    "meta": credential_meta(cred["format"], cred["type"]),
                }]},
                steps, f"Poskytovaná atestace ({cred['type']})",
                match_key=("doctype_value", "vct_values")))
    now_dt = datetime.now(timezone.utc)
    iu_identifier = intended_identifier or f["intendedUseIdentifier"]
    if purpose_texts:
        purpose = purpose_texts
    elif template == "rp-verifier":
        purpose = [{"content": f["purpose"], "lang": "cs"},
                   {"content": "Person identification", "lang": "en"}]
    else:
        purpose = [{"content": f["purpose"], "lang": "cs"}]
    intended_use_id = ensure_entity(
        hash_pid, "intended_use", iu_identifier,
        {"intended_uses": [{
            "intendedUseIdentifier": iu_identifier,
            "createdAt": now_dt.strftime("%Y-%m-%d"),
            "revokedAt": (now_dt + timedelta(days=365)).strftime("%Y-%m-%d"),
            "purpose": purpose,
            "privacyPolicy_id": [privacy_policy_id],
            "credential_ids": credential_ids,
        }]},
        steps, "Zamýšlené použití (intended use)",
        match_key="intendedUseIdentifier")
    sync_intended_use_credentials(hash_pid, intended_use_id,
                                  credential_ids, steps)
    supervisory_id = ensure_entity(
        hash_pid, "supervisory_authority", "Sandbox supervisory authority",
        {"supervisoryAuthority": [{
            "name": "Sandbox supervisory authority", "country": f["country"],
            "email": [f["email"]], "formURI": [f["supportURI"]],
            "phone": [f["phone"]],
        }]},
        steps, "Dozorový orgán")
    # PID Issuer vydává vedle PID i mDL a learning credential, tedy
    # ne-kvalifikované EAA; bez Non_Q_EAA_Provider by WRPRC jejich
    # vydání nekryl ani s doplněnými provides_attestations. mDL je
    # navíc veřejnoprávní attestation (Pub-EAA), takže wallet-core
    # entitlement check může vyžadovat i PUB_EAA_Provider; bez něj
    # peněženka se zapnutou kontrolou registrací mDL blokovala
    # i s krytým provides_attestations (2026-12-30).
    entitlements = (
        ["https://uri.etsi.org/19475/Entitlement/PID_Provider",
         "https://uri.etsi.org/19475/Entitlement/Non_Q_EAA_Provider",
         "https://uri.etsi.org/19475/Entitlement/PUB_EAA_Provider"]
        if template == "pid-issuer"
        else ["https://uri.etsi.org/19475/Entitlement/Service_Provider"]
        + (["https://uri.etsi.org/19475/Entitlement/Non_Q_EAA_Provider"]
           if hub_issuer else [])
    )
    wrp_id = ensure_wallet_rp(
        hash_pid, f, iu_identifier,
        {"WalletRelyingParty": [{
            "entitlements": entitlements,
            "intendedUse_ids": [intended_use_id],
            "isPSB": False, "provider_id": provider_id,
            "providesAttestations_id": provided_ids,
            "registryURI": f["registryURI"],
            "srvDescription": [{"content": f["purpose"], "lang": "cs"}],
            "supervisoryAuthority": supervisory_id,
            "supportURI": [f["supportURI"]],
            "tradeName": f["tradeName"],
        }]}, steps)
    sync_wallet_rp_associations(hash_pid, wrp_id, provided_ids,
                                entitlements, steps,
                                intended_use_id=intended_use_id)
    print(f"wizard template={template} wrp_id={wrp_id} "
          f"intended_use_id={intended_use_id} "
          f"intended_use_identifier={iu_identifier} "
          f"secret_name={TEMPLATE_SECRETS[template]}", flush=True)
    return {"template": template, "steps": steps,
            "wrp_id": wrp_id, "intended_use_id": intended_use_id,
            "intended_use_identifier": iu_identifier,
            "secret_name": TEMPLATE_SECRETS[template]}


def decode_jws_payload(signed):
    payload = signed.get("payload") if isinstance(signed, dict) else None
    if not payload:
        return signed
    padded = payload + "=" * (-len(payload) % 4)
    try:
        return json.loads(base64.urlsafe_b64decode(padded))
    except (ValueError, UnicodeDecodeError):
        return signed


class HubError(Exception):
    """Chyba shimu ve tvaru problem JSON, jak ho čeká klient EUDIPLO."""

    def __init__(self, status, detail):
        self.status = status
        self.detail = detail


def safe_registrar_detail(exc, token=""):
    """Zpráva registrátoru pro log a odpověď shimu, bez tokenu/PID.

    Shim dřív zprávu zahazoval ("Registrar request failed.") a důvod
    HTTP 400 registrátoru nešel z logů ani z UI EUDIPLO zjistit
    (2026-12-30). Zpráva se ořízne a případný výskyt tokenu nahradí.
    """
    detail = " ".join(str(exc.message or "").split())[:300]
    if token:
        detail = detail.replace(token, "[redacted]")
    return detail or f"HTTP {exc.status}"


def hub_verify_token(token):
    """Token je hash_pid operátora; ověří se voláním registrátoru."""
    if not token:
        raise HubError(401, "Missing bearer token.")
    digest = hashlib.sha256(token.encode()).hexdigest()
    with _lock:
        if now() - _hub_token_cache.get(digest, 0) < 300:
            return
    try:
        registrar("POST", "/legal_entity/list", {"hash_pid": token})
    except RegistrarError:
        raise HubError(401, "Token was not accepted by the registrar.")
    with _lock:
        _hub_token_cache[digest] = now()


def hub_texts(value):
    return [{"lang": t["lang"], "content": t["content"]}
            for t in value or []
            if isinstance(t, dict) and isinstance(t.get("lang"), str)
            and isinstance(t.get("content"), str)]


def eudiplo_token(force=False):
    """Access token read-only klienta EUDIPLO (client_credentials).

    Cache do expirace minus rezerva. Token ani secret se nelogují;
    chyby nesou jen HTTP stav nebo třídu výjimky.
    """
    with _eudiplo_lock:
        if not force and _eudiplo_token_cache["token"] \
                and now() < _eudiplo_token_cache["expires"] - 30:
            return _eudiplo_token_cache["token"]
    body = urllib.parse.urlencode({
        "grant_type": "client_credentials",
        "client_id": EUDIPLO_CLIENT_ID,
        "client_secret": EUDIPLO_CLIENT_SECRET,
    }).encode()
    req = urllib.request.Request(
        EUDIPLO_API_URL + "/api/oauth2/token", data=body, method="POST",
        headers={"Content-Type": "application/x-www-form-urlencoded",
                 "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        payload = json.loads(resp.read().decode())
    token = payload.get("access_token")
    if not token:
        raise ValueError("token response without access_token")
    try:
        expires_in = float(payload.get("expires_in", 300))
    except (TypeError, ValueError):
        expires_in = 300
    with _eudiplo_lock:
        _eudiplo_token_cache["token"] = token
        _eudiplo_token_cache["expires"] = now() + expires_in
    return token


def eudiplo_credential_configs():
    """GET /api/issuer/credentials (scope issuance:read)."""
    for attempt in (0, 1):
        req = urllib.request.Request(
            EUDIPLO_API_URL + "/api/issuer/credentials", method="GET",
            headers={"Authorization": f"Bearer {eudiplo_token(force=attempt > 0)}",
                     "Accept": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=15) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            if exc.code == 401 and attempt == 0:
                continue  # expirovaný token v cache; jeden čerstvý pokus
            raise


def eudiplo_claims(cred_format, cred_type):
    """Claims z konfigurace dokladu v EUDIPLO, nebo (None, důvod).

    Shoda podle formátu a typu: dc+sd-jwt přes vct (řetězec, nebo
    objekt s klíčem vct), mso_mdoc přes config.docType. Claims jsou
    cesty fields[].path konfigurace.
    """
    if not EUDIPLO_CLIENT_ID or not EUDIPLO_CLIENT_SECRET:
        return None, "EUDIPLO client credentials are not configured"
    try:
        configs = eudiplo_credential_configs()
    except urllib.error.HTTPError as exc:
        return None, f"EUDIPLO credentials list returned HTTP {exc.code}"
    except (urllib.error.URLError, TimeoutError, OSError, ValueError) as exc:
        return None, f"EUDIPLO is not reachable ({exc.__class__.__name__})"
    if not isinstance(configs, list):
        return None, "EUDIPLO credentials list is not an array"
    for config in configs:
        if not isinstance(config, dict):
            continue
        inner = config.get("config") or {}
        if not isinstance(inner, dict) or inner.get("format") != cred_format:
            continue
        if cred_format == "dc+sd-jwt":
            vct = config.get("vct")
            if isinstance(vct, dict):
                vct = vct.get("vct")
            if vct != cred_type:
                continue
        elif inner.get("docType", inner.get("doctype")) != cred_type:
            continue
        claims = []
        for field in config.get("fields") or []:
            if not isinstance(field, dict):
                continue
            path = field.get("path")
            if isinstance(path, str):
                path = [path]
            if not isinstance(path, list) or not path or any(
                    not isinstance(seg, (str, int)) or str(seg) == ""
                    for seg in path):
                continue
            claim = {"path": [str(seg) for seg in path]}
            if claim not in claims:
                claims.append(claim)
        if claims:
            return claims, ""
        return None, "matching EUDIPLO credential config has no fields"
    return None, "no matching EUDIPLO credential config"


def hub_credentials(value):
    creds = []
    for cred in value or []:
        if not isinstance(cred, dict) \
                or cred.get("format") not in ("mso_mdoc", "dc+sd-jwt") \
                or not isinstance(cred.get("type"), str):
            raise HubError(400, "Unsupported credential in request.")
        claims = []
        for claim in cred.get("claims") or []:
            if not isinstance(claim, dict):
                continue
            path = claim.get("path")
            if isinstance(path, str):
                path = [path]
            path = [str(seg) for seg in path or [] if str(seg)]
            if path:
                claims.append({"path": path})
        if not claims:
            # EUDIPLO u credential issuance bez definovaných claims
            # posílá prázdný seznam; registrátor credential bez claims
            # odmítne jako Missing required fields (2026-12-30,
            # urn:wallet-sandbox:eaa:membership:1). Claims se proto
            # stáhnou z konfigurace dokladu v EUDIPLO (fields[].path)
            # read-only klientem; když to nejde, zástupný claim zajistí,
            # že entita jde založit a WRPRC kryje aspoň typ dokladu.
            claims, reason = eudiplo_claims(cred["format"], cred["type"])
            if claims:
                print(f"hub claims doplněny z EUDIPLO format={cred['format']} "
                      f"type={cred['type']} claims="
                      f"{['.'.join(c['path']) for c in claims]}", flush=True)
            else:
                print(f"hub claims z EUDIPLO nedostupné format={cred['format']} "
                      f"type={cred['type']} důvod={reason}; "
                      f"použije se zástupný claim", flush=True)
                claims = [{"path": [cred["type"], "given_name"]}
                          if cred["format"] == "mso_mdoc"
                          else {"path": ["given_name"]}]
        creds.append({"format": cred["format"], "type": cred["type"],
                      "claims": claims})
    if not creds:
        raise HubError(400, "Request names no credentials.")
    return creds


def access_ca_call(method, path, body=None):
    token = os.environ.get("ACCESS_CA_TOKEN", "")
    if not token:
        raise HubError(
            501, "access-ca is not configured for the registrar shim "
                 "(missing ACCESS_CA_TOKEN from Secret access-ca-auth).")
    req = urllib.request.Request(
        ACCESS_CA_URL + path, method=method,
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
        raise HubError(
            502, f"access-ca refused the request (HTTP {exc.code}): {detail}")
    except (urllib.error.URLError, TimeoutError, OSError, ValueError):
        raise HubError(502, "access-ca is not reachable.")


def access_ca_enroll(csr_pem):
    """Podepíše CSR z EUDIPLO přes access-ca; vrací (DER, sériové číslo).

    DN doplní access-ca podle registrace organizace
    (organizationIdentifier=EORCZ-CZ-SANDBOX-001, aby seděl s sub WRPRC)
    a SAN nese host EUDIPLO, aby client_id x509_san_dns seděl.
    """
    result = access_ca_call("POST", "/v1/certificates", {
        "csr_pem": csr_pem,
        "subject": HUB_ACCESS_SUBJECT,
        "san_dns": HUB_ACCESS_SAN_DNS,
        "san_uri": HUB_ACCESS_SAN_URI,
    })
    try:
        der = base64.b64decode(result["certificate_der_b64"], validate=True)
        return der, result["serial_number"]
    except (KeyError, TypeError, ValueError):
        raise HubError(502, "access-ca answered without a certificate.")


def access_ca_revoke(serial_number):
    """Revokuje přístupový certifikát v access-ca podle sériového čísla."""
    return access_ca_call(
        "POST", f"/v1/certificates/{serial_number}/revoke",
        {"reason": "cessation_of_operation"})


def cert_info(der):
    """createdAt/expirationDate/clientId z DER certifikátu přes openssl."""
    info = {"createdAt": None, "expirationDate": None,
            "clientId": "x509_san_dns:eudiplo.sandbox.walletmap.eu"}
    try:
        result = subprocess.run(
            ["openssl", "x509", "-inform", "DER", "-noout",
             "-startdate", "-enddate", "-ext", "subjectAltName"],
            input=der, capture_output=True, timeout=15)
        text = result.stdout.decode("utf-8", "replace")
    except (OSError, subprocess.TimeoutExpired):
        return info
    for line in text.splitlines():
        key, _, value = line.partition("=")
        if key.strip() in ("notBefore", "notAfter"):
            try:
                parsed = datetime.strptime(
                    " ".join(value.split()), "%b %d %H:%M:%S %Y %Z")
                stamp = parsed.replace(tzinfo=timezone.utc).strftime(
                    "%Y-%m-%dT%H:%M:%SZ")
            except ValueError:
                continue
            info["createdAt" if key.strip() == "notBefore"
                 else "expirationDate"] = stamp
    dns = re.search(r"DNS:([A-Za-z0-9.-]+)", text)
    uri = re.search(r"URI:([^,\s]+)", text)
    if dns:
        info["clientId"] = f"x509_san_dns:{dns.group(1)}"
    elif uri:
        info["clientId"] = uri.group(1)
    return info


class Handler(BaseHTTPRequestHandler):
    server_version = "rp-registrar-ui/0.3.21"

    def log_message(self, fmt, *args):  # bez query stringu a těla
        path = urllib.parse.urlparse(self.path).path
        print(f"{self.command} {path}", flush=True)

    def send_json(self, status, obj, extra_headers=None):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.security_headers()
        for key, value in (extra_headers or {}).items():
            self.send_header(key, value)
        self.end_headers()
        self.wfile.write(body)

    def send_problem(self, status, detail):
        body = json.dumps(
            {"type": "about:blank", "title": detail, "detail": detail,
             "status": status}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/problem+json")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.security_headers()
        self.end_headers()
        self.wfile.write(body)

    def send_bytes(self, status, data, content_type):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.security_headers()
        self.end_headers()
        self.wfile.write(data)

    def security_headers(self):
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; img-src 'self' data:; style-src 'self'; "
            "script-src 'self'; connect-src 'self'; base-uri 'none'; "
            "frame-ancestors 'none'",
        )
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")

    def read_json(self):
        length = int(self.headers.get("Content-Length") or 0)
        if length > 1_000_000:
            raise RegistrarError(413, "Tělo požadavku je příliš velké.")
        raw = self.rfile.read(length) if length else b"{}"
        try:
            return json.loads(raw or b"{}")
        except ValueError:
            raise RegistrarError(400, "Neplatný JSON.")

    def session(self, create=False):
        cookie = self.headers.get("Cookie") or ""
        sid = None
        for part in cookie.split(";"):
            name, _, value = part.strip().partition("=")
            if name == "registrator_session":
                sid = value
        sess = get_session(sid)
        headers = {}
        if sess is None and create:
            sid = new_session()
            sess = get_session(sid)
            headers["Set-Cookie"] = (
                f"registrator_session={sid}; Path=/; HttpOnly; Secure; "
                "SameSite=Strict; Max-Age=1800"
            )
        return sess, headers

    def require_auth(self):
        sess, _ = self.session()
        if not sess or not sess.get("hash_pid"):
            raise RegistrarError(401, "Nejdřív se přihlas PID z peněženky.")
        return sess

    def check_csrf(self, sess):
        if self.headers.get("X-CSRF-Token") != sess["csrf"]:
            raise RegistrarError(403, "Chybí nebo nesouhlasí CSRF token.")

    def do_GET(self):
        path = urllib.parse.urlparse(self.path).path
        if path.startswith("/hub/"):
            return self.hub("GET", path)
        try:
            if path == "/health":
                return self.send_json(200, {"status": "ok"})
            if path in ("/", "/index.html", "/app.js", "/style.css"):
                return self.serve_static(path)
            if path == "/api/session":
                sess, headers = self.session(create=True)
                return self.send_json(200, {
                    "authenticated": bool(sess.get("hash_pid")),
                    "csrf": sess["csrf"],
                    "last_registration": sess.get("last_registration"),
                    "secret_write_enabled": SECRET_WRITE_ENABLED,
                    "secret_name": SECRET_NAME, "namespace": NAMESPACE,
                    "secret_names": sorted(ALLOWED_SECRETS),
                }, headers)
            if path == "/api/public/wrp":
                return self.send_json(
                    200, {"registrations": decode_jws_payload(registrar("GET", "/wrp"))})
            if path == "/api/auth/status":
                return self.auth_status()
            if path == "/api/secret/status":
                self.require_auth()
                query = urllib.parse.parse_qs(
                    urllib.parse.urlparse(self.path).query)
                name = (query.get("name") or [SECRET_NAME])[0]
                if name not in ALLOWED_SECRETS:
                    raise RegistrarError(400, "Nepovolený Secret.")
                status, existing = k8s("GET", secret_path(name))
                if status == 404:
                    return self.send_json(
                        200, {"exists": False, "keys": [], "name": name})
                if status != 200:
                    raise RegistrarError(502, f"Kubernetes API vrátilo HTTP {status}.")
                return self.send_json(200, {
                    "exists": True, "name": name,
                    "keys": sorted((existing.get("data") or {}).keys()),
                })
            return self.send_json(404, {"error": "Nenalezeno."})
        except RegistrarError as exc:
            return self.send_json(exc.status, {"error": exc.message})

    def do_POST(self):
        path = urllib.parse.urlparse(self.path).path
        if path.startswith("/hub/"):
            return self.hub("POST", path)
        try:
            if path == "/api/auth/start":
                return self.auth_start()
            sess, _ = self.session()
            if not sess:
                raise RegistrarError(401, "Session vypršela, načti stránku znovu.")
            self.check_csrf(sess)
            body = self.read_json()
            if path == "/api/auth/logout":
                sess["hash_pid"] = None
                sess["presentation_id"] = None
                sess["last_registration"] = None
                return self.send_json(200, {"authenticated": False})
            auth = self.require_auth()
            if path == "/api/hub/token":
                # Jediné místo, kde hash_pid opouští backend: operátor ho
                # vědomě kopíruje do EUDIPLO jako hub token.
                return self.send_json(200, {"token": auth["hash_pid"]})
            if path == "/api/dashboard":
                # Read-only prohlížečka registrační databáze: backend
                # jen čte list endpointy s hash_pid ze session a veřejné
                # /wrp, nic nezapisuje a hash_pid neopouští backend.
                entities = {}
                for entity in sorted(ALLOWED_ENTITIES):
                    try:
                        entities[entity] = list_items(auth["hash_pid"], entity)
                    except RegistrarError:
                        entities[entity] = []
                try:
                    public = decode_jws_payload(registrar("GET", "/wrp"))
                except RegistrarError:
                    public = []
                return self.send_json(200, {
                    "entities": entities, "public": public})
            if path == "/api/registrar/full-info":
                result = registrar(
                    "POST", "/list_full_info", {"hash_pid": auth["hash_pid"]})
                return self.send_json(200, result)
            if path.startswith("/api/registrar/"):
                parts = path.strip("/").split("/")
                if len(parts) == 4 and parts[2] in ALLOWED_ENTITIES \
                        and parts[3] in ("create", "list"):
                    payload = {k: v for k, v in body.items() if k != "hash_pid"}
                    payload["hash_pid"] = auth["hash_pid"]
                    result = registrar(
                        "POST", f"/{parts[2]}/{parts[3]}", payload)
                    return self.send_json(200, result)
                raise RegistrarError(404, "Nepovolená operace registrátoru.")
            if path == "/api/wizard/run":
                result = run_wizard(
                    auth["hash_pid"], body.get("template"), body.get("fields"))
                auth["last_registration"] = {
                    "template": result["template"], "wrp_id": result["wrp_id"],
                    "intended_use_id": result["intended_use_id"],
                    "intended_use_identifier": result["intended_use_identifier"],
                    "secret_name": result["secret_name"],
                }
                return self.send_json(200, result)
            if path == "/api/certificates":
                return self.certificates(auth, body)
            return self.send_json(404, {"error": "Nenalezeno."})
        except RegistrarError as exc:
            return self.send_json(exc.status, {"error": exc.message})

    def hub(self, method, path):
        """Organization API EUDI Hubu nad registrátorem (issue #101)."""
        token = ""
        try:
            auth = self.headers.get("Authorization") or ""
            token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
            hub_verify_token(token)
            parts = [urllib.parse.unquote(x) for x in path.split("/") if x]
            # parts: hub, v1, ...
            if parts == ["hub", "v1", "me"] and method == "GET":
                return self.send_json(200, {"organizations": [
                    {"id": HUB_ORG_ID, "name": HUB_ORG["name"]}]})
            if len(parts) < 4 or parts[1] != "v1" or parts[2] != "organizations":
                raise HubError(404, "Unknown hub endpoint.")
            if parts[3] != HUB_ORG_ID:
                raise HubError(404, "Unknown organization.")
            rest = parts[4:]
            if not rest and method == "GET":
                return self.send_json(200, {
                    "id": HUB_ORG_ID, "name": HUB_ORG["name"],
                    "tradeName": HUB_ORG["tradeName"],
                    "legalInformation": {
                        "identifier": [HUB_ORG["identifier"]],
                        "privacyPolicyUris": [HUB_ORG["privacyPolicyUri"]],
                    },
                    "serviceDescription": [{
                        "name": HUB_ORG["tradeName"],
                        "descriptions": HUB_ORG["serviceDescription"],
                    }],
                    "contactInformation": {
                        "supportUris": [HUB_ORG["supportUri"]],
                        "infoUris": [HUB_ORG["infoUri"]],
                    },
                })
            if not rest:
                raise HubError(404, "Unknown hub endpoint.")
            collection, tail = rest[0], rest[1:]
            body = self.read_json() if method == "POST" else {}
            if collection == "access-certificates":
                return self.hub_access(method, tail, body)
            if collection == "credential-requests":
                return self.hub_credential_requests(method, tail, body, token)
            if collection == "credential-issuances":
                return self.hub_credential_issuances(method, tail, body, token)
            if collection == "registration-certificates":
                return self.hub_registration(method, tail, body, token)
            raise HubError(404, "Unknown hub endpoint.")
        except HubError as exc:
            return self.send_problem(exc.status, exc.detail)
        except RegistrarError as exc:
            detail = safe_registrar_detail(exc, token)
            print(f"hub registrar error status={exc.status} "
                  f"detail={detail!r}", flush=True)
            return self.send_problem(
                502, f"Registrar request failed (HTTP {exc.status}): "
                     f"{detail}")

    def hub_access(self, method, tail, body):
        store = _hub["access_certificates"]
        if not tail and method == "GET":
            return self.send_json(
                200, {"items": [entry["obj"] for entry in store.values()]})
        if not tail and method == "POST":
            csr = body.get("csr")
            if not isinstance(csr, str) or "CERTIFICATE REQUEST" not in csr:
                raise HubError(400, "Request carries no PEM CSR.")
            der, serial = access_ca_enroll(csr)
            cert_id = str(uuid.uuid4())
            obj = {
                "id": cert_id,
                "name": body.get("name") or "EUDIPLO access certificate",
                "status": "valid",
                "environment": body.get("environment") or "sandbox",
                **cert_info(der),
            }
            with _lock:
                store[cert_id] = {"obj": obj, "der": der, "serial": serial}
            return self.send_json(201, obj)
        if len(tail) == 2 and tail[1] == "download" and method == "GET":
            entry = store.get(tail[0])
            if not entry:
                raise HubError(404, "Unknown access certificate.")
            return self.send_bytes(200, entry["der"], "application/pkix-cert")
        if len(tail) == 2 and tail[1] == "revoke" and method == "POST":
            entry = store.get(tail[0])
            if not entry:
                raise HubError(404, "Unknown access certificate.")
            if entry.get("serial"):
                access_ca_revoke(entry["serial"])
            entry["obj"]["status"] = "revoked"
            return self.send_json(200, entry["obj"])
        raise HubError(404, "Unknown hub endpoint.")

    def hub_credential_requests(self, method, tail, body, token):
        store = _hub["credential_requests"]
        if not tail and method == "GET":
            return self.send_json(
                200, {"items": [entry["obj"] for entry in store.values()]})
        if not tail and method == "POST":
            creds = hub_credentials(body.get("credentials"))
            purpose = hub_texts(body.get("purpose"))
            privacy = body.get("privacyPolicy")
            if not purpose or not isinstance(privacy, str):
                raise HubError(400, "Purpose and privacyPolicy are required.")
            request_id = str(uuid.uuid4())
            result = run_wizard(
                token, "eudiplo", {"tradeName": HUB_ORG["tradeName"]},
                hub_credentials=creds, purpose_texts=purpose,
                privacy_policy_uri=privacy,
                intended_identifier=f"hub-{request_id[:8]}")
            obj = {
                "id": request_id,
                "name": body.get("name") or "Credential request",
                "purpose": purpose, "credentials": creds,
                "privacyPolicy": privacy,
                "environments": body.get("environments") or ["sandbox"],
            }
            with _lock:
                store[request_id] = {
                    "obj": obj, "intended_use_id": result["intended_use_id"],
                    "wrp_id": result["wrp_id"]}
            return self.send_json(201, obj)
        raise HubError(404, "Unknown hub endpoint.")

    def hub_credential_issuances(self, method, tail, body, token):
        store = _hub["credential_issuances"]
        if not tail and method == "GET":
            return self.send_json(
                200, {"items": [entry["obj"] for entry in store.values()]})
        if not tail and method == "POST":
            cred = hub_credentials([body.get("credential")])[0]
            issuance_id = str(uuid.uuid4())
            # Issuance patří registraci EUDIPLO (jeho přístupový
            # certifikát WRPRC páruje), ne PID Issueru.
            result = run_wizard(
                token, "eudiplo",
                {"tradeName": HUB_ORG["tradeName"],
                 "purpose": "Vydávání atestací v sandboxu"},
                hub_credentials=[cred], hub_issuer=True,
                intended_identifier=f"hub-iss-{issuance_id[:8]}")
            obj = {
                "id": issuance_id,
                "name": body.get("name") or "Credential issuance",
                "credential": cred,
                "environments": body.get("environments") or ["sandbox"],
            }
            with _lock:
                store[issuance_id] = {
                    "obj": obj, "intended_use_id": result["intended_use_id"],
                    "wrp_id": result["wrp_id"]}
            return self.send_json(201, obj)
        raise HubError(404, "Unknown hub endpoint.")

    def hub_registration(self, method, tail, body, token):
        store = _hub["registration_certificates"]
        if not tail and method == "POST":
            if body.get("type") == "credentialRequest":
                entry = _hub["credential_requests"].get(
                    body.get("credentialRequestId") or "")
            elif body.get("type") == "credentialIssuance":
                ids = body.get("credentialIssuanceIds") or []
                entry = _hub["credential_issuances"].get(ids[0]) if ids else None
            else:
                raise HubError(400, "Unknown registration certificate type.")
            if not entry:
                raise HubError(
                    404, "Credential request is unknown to the shim "
                         "(state is in memory; register it again).")
            result = registrar("POST", "/intended_use/certificate", {
                "hash_pid": token,
                "intended_use_id": entry["intended_use_id"],
            })
            try:
                jwt_b64 = result["data"]["file_base64"]
                jwt = base64.urlsafe_b64decode(
                    jwt_b64 + "=" * (-len(jwt_b64) % 4)).decode().strip()
            except (KeyError, TypeError, ValueError, UnicodeDecodeError):
                raise HubError(502, "Registrar returned no registration JWT.")
            if jwt.count(".") != 2:
                raise HubError(502, "Registration certificate is not a JWT.")
            cert_id = str(uuid.uuid4())
            expiration = None
            try:
                payload = json.loads(base64.urlsafe_b64decode(
                    jwt.split(".")[1] + "=" * (-len(jwt.split(".")[1]) % 4)))
                if isinstance(payload.get("exp"), (int, float)):
                    expiration = datetime.fromtimestamp(
                        payload["exp"], timezone.utc).strftime(
                        "%Y-%m-%dT%H:%M:%SZ")
            except (ValueError, UnicodeDecodeError):
                pass
            obj = {
                "id": cert_id,
                "name": body.get("name") or "Registration certificate",
                "status": "valid",
                "environment": body.get("environment") or "sandbox",
                "expirationDate": expiration,
            }
            with _lock:
                store[cert_id] = {"obj": obj, "jwt": jwt}
            return self.send_json(201, obj)
        if len(tail) == 2 and tail[1] == "download" and method == "GET":
            entry = store.get(tail[0])
            if not entry:
                raise HubError(404, "Unknown registration certificate.")
            return self.send_bytes(
                200, entry["jwt"].encode(), "application/jwt")
        if len(tail) == 2 and tail[1] == "revoke" and method == "POST":
            raise HubError(
                501, "Revocation is not supported by the sandbox registrar.")
        raise HubError(404, "Unknown hub endpoint.")


    def serve_static(self, path):
        name = "index.html" if path in ("/", "/index.html") else path.lstrip("/")
        file_path = STATIC_DIR / name
        if not file_path.exists():
            return self.send_json(404, {"error": "Nenalezeno."})
        content = file_path.read_bytes()
        types = {".html": "text/html; charset=utf-8",
                 ".js": "text/javascript; charset=utf-8",
                 ".css": "text/css; charset=utf-8"}
        self.send_response(200)
        self.send_header("Content-Type", types.get(file_path.suffix, "text/plain"))
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-store")
        self.security_headers()
        self.end_headers()
        self.wfile.write(content)

    def auth_start(self):
        sess, headers = self.session(create=True)
        self.check_csrf(sess)
        client = self.client_address[0]
        with _lock:
            starts = [t for t in _auth_starts.get(client, []) if now() - t < 600]
            if len(starts) >= 10:
                raise RegistrarError(429, "Příliš mnoho pokusů o přihlášení, počkej chvíli.")
            starts.append(now())
            _auth_starts[client] = starts
        result = registrar("GET", "/authentication")
        sess["presentation_id"] = result.get("presentation_id")
        sess["auth_started"] = now()
        sess["hash_pid"] = None
        qr_url = result.get("QR_code_url") or ""
        qr_svg = None
        if segno is not None and qr_url:
            import io
            out = io.BytesIO()
            segno.make(qr_url, error="m").save(
                out, kind="svg", scale=6, border=4, xmldecl=False)
            qr_svg = out.getvalue().decode()
            # segno SVG nemá viewBox; CSS škálování by pak QR ořízlo.
            import re as _re
            m = _re.search(r'width="(\d+)" height="(\d+)"', qr_svg)
            if m:
                qr_svg = qr_svg.replace(
                    "<svg ", f'<svg viewBox="0 0 {m.group(1)} {m.group(2)}" ', 1)
        return self.send_json(
            200, {"qr_url": qr_url, "qr_svg": qr_svg}, headers)

    def auth_status(self):
        sess, _ = self.session()
        if not sess:
            raise RegistrarError(401, "Session vypršela, načti stránku znovu.")
        if sess.get("hash_pid"):
            return self.send_json(200, {"authenticated": True})
        if not sess.get("presentation_id"):
            return self.send_json(200, {"authenticated": False, "pending": False})
        if now() - sess.get("auth_started", 0) > AUTH_TTL:
            sess["presentation_id"] = None
            return self.send_json(
                200, {"authenticated": False, "pending": False, "expired": True})
        try:
            registrar("GET", "/pid_authorization",
                      params={"presentation_id": sess["presentation_id"]})
        except RegistrarError:
            return self.send_json(200, {"authenticated": False, "pending": True})
        hash_pid = registrar(
            "POST", "/getpidoid4vp",
            params={"presentation_id": sess["presentation_id"]})
        if not isinstance(hash_pid, str) or not re.fullmatch(
                r"[A-Za-z0-9+/]{43}=", hash_pid.strip()):
            # Registrátor vrací chybu ověření PID jako prostý text s HTTP 200.
            detail = hash_pid.strip()[:200] if isinstance(hash_pid, str) else ""
            sess["presentation_id"] = None
            raise RegistrarError(
                502, f"Registrátor odmítl přihlášení: {detail or 'neplatná odpověď'}")
        sess["hash_pid"] = hash_pid.strip()
        sess["presentation_id"] = None
        return self.send_json(200, {"authenticated": True})

    def certificates(self, sess, body):
        wrp_id = body.get("wrp_id")
        intended_use_id = body.get("intended_use_id")
        jwt_key = body.get("jwt_key") or "registration.jwt"
        secret_name = body.get("secret_name") or SECRET_NAME
        if secret_name not in ALLOWED_SECRETS:
            raise RegistrarError(400, "Nepovolený cílový Secret.")
        iu_identifier = body.get("intended_use_identifier")
        if iu_identifier is not None and (
                not isinstance(iu_identifier, str)
                or not re.fullmatch(r"[A-Za-z0-9._-]{1,64}", iu_identifier)):
            raise RegistrarError(400, "Nepovolený identifikátor intended use.")
        if not isinstance(wrp_id, int) or not isinstance(intended_use_id, int):
            raise RegistrarError(400, "Chybí wrp_id nebo intended_use_id.")
        if jwt_key not in ALLOWED_JWT_KEYS:
            raise RegistrarError(400, "Nepovolený klíč Secretu pro registrační JWT.")
        password = body.get("password") or secrets.token_urlsafe(24)
        if not isinstance(password, str) or len(password) < 12:
            raise RegistrarError(400, "Heslo PKCS#12 musí mít aspoň 12 znaků.")
        hash_pid = sess["hash_pid"]
        target = validate_certificate_target(
            hash_pid, wrp_id, intended_use_id, secret_name, iu_identifier)
        print(f"certificates wrp_id={wrp_id} "
              f"intended_use_id={intended_use_id} "
              f"secret_name={secret_name} "
              f"trade_name={target['trade_name']!r} "
              f"supportURI={target['supportURI']}", flush=True)
        access = registrar("POST", "/wallet_rp/certificate", {
            "hash_pid": hash_pid, "wrp_id": wrp_id, "password": password,
        })
        registration = registrar("POST", "/intended_use/certificate", {
            "hash_pid": hash_pid, "intended_use_id": intended_use_id,
        })
        try:
            p12 = base64.b64decode(access["data"]["file_base64"], validate=True)
            jwt_b64 = registration["data"]["file_base64"]
            jwt = base64.urlsafe_b64decode(
                jwt_b64 + "=" * (-len(jwt_b64) % 4)).decode().strip()
        except (KeyError, TypeError, ValueError, UnicodeDecodeError):
            raise RegistrarError(
                502, "Registrátor nevrátil očekávaný tvar certifikátů.")
        if jwt.count(".") != 2:
            raise RegistrarError(502, "Registrační certifikát nemá tvar kompaktního JWT.")
        values = {
            "access.p12": p12,
            "access.p12.password": password.encode(),
            jwt_key: jwt.encode(),
        }
        if secret_name == "rp-verifier-registration":
            # Identifikátor intended use pro konfiguraci verifieru
            # (VERIFIER_INTENDEDUSES_0_ID v etapě 05).
            values["intended-use-id"] = (
                iu_identifier or "rp-verifier-1").encode()
        keys = write_secret(values, secret_name)
        presentation = {}
        if isinstance(access.get("data"), dict):
            presentation = access["data"].get("certificate_presentation") or {}
        return self.send_json(200, {
            "written_keys": keys, "secret_name": secret_name,
            "namespace": NAMESPACE, "certificate": presentation,
            "registration": target,
        })


def main():
    server = ThreadingHTTPServer(("0.0.0.0", PORT), Handler)
    print(f"rp-registrar-ui poslouchá na portu {PORT}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
