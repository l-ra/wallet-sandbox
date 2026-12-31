#!/usr/bin/env python3
"""Read-only diagnostika sessions EUDIPLO. Hodnoty PID ani tokeny nevypisuje."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

STAGE06 = Path(__file__).with_name("ci-stage06.py")
SPEC = importlib.util.spec_from_file_location("ci_stage06", STAGE06)
stage06 = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(stage06)

SAFE_KEYS = (
    "id", "status", "requestId", "createdAt", "updatedAt", "expiresAt",
    "credentialConfigurationIds", "completedPresentationConfigIds",
    "subjectBinding", "subjectBindings", "outcome", "error", "errorCode",
    "flow", "authorizationServerId", "consumed", "consumedAt",
    "errorReason", "failureCode", "clientId", "claimsExpireAt",
)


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
    for key in ("authorization_code", "request_uri", "walletNonce",
                "refresh_token", "responseCode"):
        if key in session:
            summary[key + "_present"] = bool(session.get(key))
    redirect = session.get("redirectUri")
    if isinstance(redirect, str) and redirect:
        summary["redirectUri_scheme_host"] = redirect.split("?")[0][:80]
    for key in ("offer", "authorization", "claims", "issuedCredentials",
                "credentialPayload", "notifications"):
        if key in session:
            summary[key + "_shape"] = shape(session[key])
    return summary


def main() -> int:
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
        if isinstance(session, dict):
            print(json.dumps(session_summary(session), ensure_ascii=False, default=str))
            sid = session.get("id")
            if sid and session is sessions[-1] or sid and session is sessions[-2]:
                for suffix in ("", "/logs"):
                    try:
                        d_status, detail = stage06.http_json(
                            "GET", f"/api/session/{sid}{suffix}", token)
                    except Exception as exc:
                        print(f"  detail{suffix}: {type(exc).__name__}")
                        continue
                    print(f"  detail{suffix} HTTP {d_status}")
                    if isinstance(detail, dict):
                        print("   keys:", sorted(detail.keys()))
                        print("   ", json.dumps(session_summary(detail),
                              ensure_ascii=False, default=str)[:1500])
                    elif isinstance(detail, list):
                        for entry in detail[-15:]:
                            print("   ", json.dumps(shape(entry),
                                  ensure_ascii=False, default=str)[:600])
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
    print("Diagnostika doběhla read-only. Hodnoty PID ani tokeny se nevypsaly.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
