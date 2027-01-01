#!/usr/bin/env python3
"""Read-only diagnostika sessions EUDIPLO. Hodnoty PID ani tokeny nevypisuje.

Kromě stavu sessions vypisuje i parametry finálního redirectu chained AS
pid-login, pokud je lze najít v session logu nebo událostech: názvy
parametrů, hodnotu iss a boolean shodu state s authorize/PAR requestem.
Hodnota kódu ani state se nikdy nevypisuje.
"""
from __future__ import annotations

import importlib.util
import json
import re
import urllib.parse
import urllib.request
from pathlib import Path

STAGE06 = Path(__file__).with_name("ci-stage06.py")
SPEC = importlib.util.spec_from_file_location("ci_stage06", STAGE06)
stage06 = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(stage06)

SAFE_KEYS = (
    "id", "status", "requestId", "createdAt", "updatedAt", "expiresAt",
    "credentialConfigurationIds", "completedPresentationConfigIds",
    "subjectBinding", "outcome", "error", "errorCode", "flow",
    "authorizationServerId", "consumed", "consumedAt",
)

AS_METADATA_PATH = (
    "/.well-known/oauth-authorization-server"
    "/issuers/sandbox/authorization-servers/pid-login"
)

# Parametry, jejichž hodnoty se nikdy nevypisují; hlásí se jen přítomnost.
SECRET_PARAMS = ("code", "state", "response_code", "access_token",
                 "refresh_token", "id_token", "vp_token", "issuer_state")
PARAM_RE = re.compile(
    r"(?:[?&#\s\"']|^)(code|state|iss|error|error_description|response_code"
    r"|session_state|scope)=([^&\s\"'<>]+)")
JSON_PARAM_RE = re.compile(
    r'"(code|state|iss|error|response_code)"\s*:\s*"([^"]*)"')


def shape(value: object, depth: int = 0) -> object:
    """Tvar hodnoty bez obsahu: klíče a typy, nikdy hodnoty claimů."""
    if depth > 3:
        return type(value).__name__
    if isinstance(value, dict):
        return {k: shape(v, depth + 1) for k, v in list(value.items())[:30]}
    if isinstance(value, list):
        return [shape(v, depth + 1) for v in value[:3]]
    if isinstance(value, str):
        return f"str({len(value)})"
    return type(value).__name__


def redact(text: str) -> str:
    """Nahradí hodnoty tajných parametrů v textu, názvy parametrů nechá."""
    for param in SECRET_PARAMS:
        text = re.sub(rf"({param}=)[^&\s\"'<>]+", r"\1<redacted>", text)
        text = re.sub(rf'("{param}"\s*:\s*")[^"]*(")', r"\1<redacted>\2", text)
    return text


def scan_redirect_params(text: str, expected_state: str | None,
                         as_issuer: str | None) -> dict | None:
    """Najde parametry redirectu v textu logu/události.

    Vrací názvy parametrů, hodnotu iss a boolean shodu state; hodnoty
    code a state se nevracejí. None, když text žádný parametr nenese.
    """
    found: dict[str, str] = {}
    for regex in (PARAM_RE, JSON_PARAM_RE):
        for name, value in regex.findall(text):
            found.setdefault(name, urllib.parse.unquote(value))
    if not found:
        return None
    result: dict = {"param_names": sorted(found)}
    if "iss" in found:
        result["iss"] = found["iss"]
        if as_issuer:
            result["iss_matches_as_metadata"] = found["iss"] == as_issuer
    if "state" in found:
        result["state_present"] = True
        if expected_state is not None:
            result["state_matches_authorize"] = found["state"] == expected_state
    if "code" in found:
        result["code_present"] = True
    if "error" in found:
        result["error"] = found["error"]
    return result


def redirect_summary(session: dict, as_issuer: str | None) -> dict:
    """Co o finálním redirectu říkají pole session, bez tajných hodnot."""
    auth_queries = session.get("auth_queries")
    if not isinstance(auth_queries, dict):
        auth_queries = {}
    redirect_uri = (auth_queries.get("redirect_uri")
                    or session.get("redirectUri") or "")
    parsed = urllib.parse.urlsplit(str(redirect_uri))
    summary: dict = {
        "authorization_server_id": session.get("authorizationServerId"),
        "auth_query_keys": sorted(auth_queries.keys()),
        "redirect_uri_base": (
            f"{parsed.scheme}://{parsed.netloc}{parsed.path}"
            if parsed.scheme else None),
        "state_in_authorize_present": bool(auth_queries.get("state")),
        # authorization_code v session je jen SHA-256 hash kódu, ne kód.
        "authorization_code_issued": bool(session.get("authorization_code")),
        "expected_iss_from_as_metadata": as_issuer,
    }
    return summary


def fetch_as_metadata() -> dict:
    """Veřejná metadata AS pid-login; read-only, bez tokenu."""
    url = f"https://{stage06.API_HOST}{AS_METADATA_PATH}"
    try:
        with urllib.request.urlopen(url, timeout=30) as resp:
            payload = json.load(resp)
            status = resp.status
    except Exception as exc:
        print(f"GET AS metadata pid-login: {type(exc).__name__}")
        return {}
    keep = {k: payload.get(k) for k in (
        "issuer", "authorization_endpoint", "token_endpoint",
        "pushed_authorization_request_endpoint",
        "authorization_response_iss_parameter_supported",
    ) if isinstance(payload, dict)}
    keep["authorization_response_iss_parameter_supported_present"] = (
        isinstance(payload, dict)
        and "authorization_response_iss_parameter_supported" in payload)
    print(f"GET AS metadata pid-login HTTP {status}:",
          json.dumps(keep, ensure_ascii=False))
    return keep


def session_summary(session: dict) -> dict:
    summary = {k: session.get(k) for k in SAFE_KEYS if k in session}
    credentials = session.get("credentials")
    if isinstance(credentials, list):
        summary["credentials"] = [
            {
                "id": c.get("id"),
                "values": [
                    sorted(v.keys()) if isinstance(v, dict) else type(v).__name__
                    for v in (c.get("values") or [])
                ],
            }
            for c in credentials if isinstance(c, dict)
        ]
    for key in ("offer", "authorization", "claims", "issuedCredentials"):
        if key in session:
            summary[key + "_shape"] = shape(session[key])
    return summary


def main() -> int:
    as_metadata = fetch_as_metadata()
    as_issuer = as_metadata.get("issuer")
    token = stage06.tenant_token()
    status, payload = stage06.http_json("GET", "/api/session", token)
    print(f"GET /api/session HTTP {status}")
    sessions = payload if isinstance(payload, list) else (
        payload.get("data") or payload.get("items") or []
        if isinstance(payload, dict) else []
    )
    if isinstance(payload, dict) and not sessions:
        print("Klíče odpovědi:", sorted(payload.keys()))
    print(f"Sessions celkem: {len(sessions)}")
    sessions = sorted(
        (s for s in sessions if isinstance(s, dict)),
        key=lambda s: str(s.get("createdAt") or ""))
    if sessions:
        print("Klíče session:", sorted(sessions[-1].keys()))
    for session in sessions[-10:]:
        if not isinstance(session, dict):
            continue
        print(json.dumps(session_summary(session), ensure_ascii=False, default=str))
        sid = session.get("id")
        if not sid:
            continue
        # Seznam sessions vrací jen souhrn; auth_queries a další pole
        # redirectu jsou až v detailu. Detail se nikdy nevypisuje celý.
        try:
            detail_status, detail = stage06.http_json(
                "GET", f"/api/session/{sid}", token)
        except Exception as exc:
            print(f"  detail: {type(exc).__name__}")
            detail_status, detail = None, None
        if isinstance(detail, dict) and detail_status == 200:
            print("  klíče detailu session:", sorted(detail.keys()))
            session = {**session, **detail}
        else:
            print(f"  detail HTTP {detail_status}")
        # Souhrn až po sloučení detailu: seznam sessions credentials ani
        # outcome nenese, bez detailu by tvar credentials chyběl.
        print("  detail souhrn:", json.dumps(
            session_summary(session), ensure_ascii=False, default=str))
        print("  přítomnost polí:", json.dumps({
            key: session.get(key) is not None
            for key in ("credentials", "subjectBindings", "outcome",
                        "errorReason", "failureCode", "cancelReason",
                        "authorization_code", "refresh_token",
                        "completedPresentationConfigIds", "consumed")
        }, ensure_ascii=False))
        print("  redirect:", json.dumps(
            redirect_summary(session, as_issuer), ensure_ascii=False))
        auth_queries = session.get("auth_queries")
        expected_state_early = (auth_queries.get("state")
                                if isinstance(auth_queries, dict) else None)
        # Session log bývá prázdný; parametry redirectu se proto hledají
        # i v textových polích detailu. Citlivá pole se neskenují vůbec.
        skip_fields = {"credentials", "credentialPayload", "offer",
                       "responseEncryptionPrivateJwk", "refresh_token",
                       "authorization_code", "requestObject", "vp_nonce",
                       "walletNonce", "responseCode", "parsedWebhook",
                       "transaction_data", "subjectBindings"}
        for field, value in sorted(session.items()):
            if field in skip_fields or not isinstance(value, str):
                continue
            params = scan_redirect_params(
                value, expected_state_early, as_issuer)
            if params:
                print(f"    redirect parametry z pole {field}:",
                      json.dumps(params, ensure_ascii=False))
        expected_state = (auth_queries.get("state")
                          if isinstance(auth_queries, dict) else None)
        try:
            log_status, logs = stage06.http_json(
                "GET", f"/api/session/{sid}/logs", token)
        except Exception as exc:
            print(f"  logs: {type(exc).__name__}")
            logs = None
            log_status = None
        if isinstance(logs, list):
            print(f"  logs HTTP {log_status}: {len(logs)} záznamů")
            for entry in logs[-20:]:
                if not isinstance(entry, dict):
                    continue
                text = json.dumps(entry, ensure_ascii=False, default=str)
                print("   ", redact(json.dumps(
                    {k: entry.get(k) for k in
                     ("timestamp", "level", "stage", "message")
                     if k in entry},
                    ensure_ascii=False, default=str))[:500])
                params = scan_redirect_params(text, expected_state, as_issuer)
                if params:
                    print("    redirect parametry z logu:",
                          json.dumps(params, ensure_ascii=False))
        try:
            ev_status, events = stage06.http_json(
                "GET", f"/api/session/{sid}/events", token)
        except Exception as exc:  # events mohou být SSE, ne JSON
            print(f"  events: {type(exc).__name__}")
            continue
        print(f"  events HTTP {ev_status}:",
              json.dumps(shape(events), ensure_ascii=False, default=str)[:800])
        if isinstance(events, list):
            for event in events[-10:]:
                if isinstance(event, dict):
                    text = json.dumps(event, ensure_ascii=False, default=str)
                    print("   ", redact(json.dumps(
                        {k: event.get(k) for k in
                         ("type", "createdAt", "at", "details")
                         if k in event},
                        ensure_ascii=False, default=str))[:500])
                    params = scan_redirect_params(
                        text, expected_state, as_issuer)
                    if params:
                        print("    redirect parametry z události:",
                              json.dumps(params, ensure_ascii=False))
    for path in ("/api/issuer/config",
                 "/api/issuer/credentials/sandbox-membership",
                 "/api/verifier/config/pid_verify_basic"):
        status, payload = stage06.http_json("GET", path, token)
        print(f"GET {path} HTTP {status}")
        if isinstance(payload, dict):
            keep = {k: payload.get(k) for k in (
                "id", "attributeProviderId", "subjectBinding", "keyChainId",
                "statusManagement", "allowOverasking", "accessKeyChainId",
            ) if k in payload}
            if "authorizationServers" in payload:
                keep["authorizationServers"] = [
                    {k: s.get(k) for k in ("id", "type", "presentationConfigId",
                                           "requireDPoP", "walletAttestationRequired")}
                    for s in payload["authorizationServers"] if isinstance(s, dict)
                ]
            if "dcql_query" in payload:
                keep["dcql"] = [
                    {"id": c.get("id"), "format": c.get("format"),
                     "claims": [cl.get("path") for cl in c.get("claims") or []]}
                    for c in (payload["dcql_query"].get("credentials") or [])
                    if isinstance(c, dict)
                ]
            keep["registration_cert_present"] = bool(
                (payload.get("registration_cert") or {}).get("jwt")
                or payload.get("registrationCertificate"))
            print(json.dumps(keep, ensure_ascii=False, default=str))
    print("Diagnostika doběhla read-only. Hodnoty PID, kódu, state ani tokeny se nevypsaly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
