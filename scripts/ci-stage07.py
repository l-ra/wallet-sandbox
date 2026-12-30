#!/usr/bin/env python3
"""Připraví SD-JWT ověření a vydání EAA v EUDIPLO. Tajné hodnoty nevypisuje."""
from __future__ import annotations

import importlib.util
import json
import os
import subprocess
import sys
from pathlib import Path

STAGE06 = Path(__file__).with_name("ci-stage06.py")
SPEC = importlib.util.spec_from_file_location("ci_stage06", STAGE06)
stage06 = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(stage06)

CONFIG_DIR = Path("eudiplo/config/sandbox")
NAMESPACE = os.environ.get("NAMESPACE", "edw-sbx")


def fail(message: str) -> None:
    print(message, file=sys.stderr)
    raise SystemExit(1)


def load_json(name: str) -> dict:
    return json.loads((CONFIG_DIR / name).read_text())


def fill_wallet_trust(config: dict, der_b64: str) -> dict:
    for entry in config.get("walletProviderTrustLists") or []:
        entry["verifierX509Der"] = der_b64
    for server in config.get("authorizationServers") or []:
        for entry in server.get("walletProviderTrustLists") or []:
            entry["verifierX509Der"] = der_b64
    return config


def api_detail(payload: object) -> str:
    if isinstance(payload, dict):
        message = payload.get("message") or payload.get("error")
        if isinstance(message, list):
            message = "; ".join(str(item) for item in message)
        if message:
            return f" {message}"
    return ""


def upsert(token: str, method_get: str, method_post: str, method_patch: str, body: dict, label: str) -> None:
    status, _ = stage06.http_json("GET", method_get, token)
    if status == 200:
        patch_body = {key: value for key, value in body.items() if key != "id"}
        patch_status, patch_payload = stage06.http_json("PATCH", method_patch, token, patch_body)
        if patch_status not in (200, 204):
            fail(f"PATCH {label} vrátil HTTP {patch_status}.{api_detail(patch_payload)}")
        print(f"{label} je aktualizovaný.")
        return
    post_status, post_payload = stage06.http_json("POST", method_post, token, body)
    if post_status not in (200, 201):
        fail(f"POST {label} vrátil HTTP {post_status}.{api_detail(post_payload)}")
    print(f"{label} je založený.")


def merge_issuance(live: object, seed: dict, issuer_jwt: str | None) -> dict:
    """Seed určuje autorizační server; živá registrace a podepsaná metadata zůstávají.

    Bez oid4vp serveru pid-login běží issuance přes built-in server bez
    prezentace PID, session pak nemá claims a claims webhook vrací 404
    (2026-12-30). Živý WRPRC z hub registrace a key chain podepsaných
    metadat se proto nesmí přepsat starým secretem ani seedem.
    """
    issuance = dict(seed)
    if isinstance(live, dict):
        for key in ("registrationCertificate", "signedMetadata", "display"):
            if live.get(key):
                issuance[key] = live[key]
    if "registrationCertificate" not in issuance and issuer_jwt:
        issuance["registrationCertificate"] = {
            "enabled": True,
            "jwt": issuer_jwt.strip(),
            "privacyPolicy": "https://eudiplo.sandbox.walletmap.eu/",
            "supportUri": "https://eudiplo.sandbox.walletmap.eu/",
        }
    return issuance


def pick_presentation_config(configs: object, preferred_id: str | None = None) -> tuple[str, str] | None:
    """Najdi prezentaci mdoc PID se jménem a příjmením; jméno nemusí být seedové.

    Operátor si konfigurace zakládá v UI pod vlastními jmény a s WRPRC
    z hub registrace, seedové mdoc-pid-name pak v EUDIPLO vůbec nemusí být.
    Prezentace nastavená v živé issuance konfiguraci má přednost: subject
    binding dokladu se musí vázat na její credential query, jinak issuance
    po úspěšné prezentaci spadne (2026-12-31, pid verification basic).
    """
    if not isinstance(configs, list):
        return None
    fallback = None
    preferred = None
    for config in configs:
        if not isinstance(config, dict) or not config.get("id"):
            continue
        for credential in (config.get("dcql_query") or {}).get("credentials") or []:
            if (credential.get("meta") or {}).get("doctype_value") != "eu.europa.ec.eudi.pid.1":
                continue
            paths = {tuple(claim.get("path") or []) for claim in credential.get("claims") or []}
            needed = {
                ("eu.europa.ec.eudi.pid.1", "given_name"),
                ("eu.europa.ec.eudi.pid.1", "family_name"),
            }
            if needed <= paths:
                if config["id"] == preferred_id:
                    preferred = (config["id"], credential.get("id") or "pid")
                elif config["id"] == "mdoc-pid-name" and not preferred_id:
                    return config["id"], credential.get("id") or "pid"
                fallback = fallback or (config["id"], credential.get("id") or "pid")
    return preferred or fallback


def ensure_presentation(token: str, config: dict) -> None:
    """Existující prezentaci nepřepisuj: může nést WRPRC z hub registrace."""
    status, _ = stage06.http_json("GET", f"/api/verifier/config/{config['id']}", token)
    if status == 200:
        print(f"Konfigurace {config['id']} už existuje, ponechává se.")
        return
    # Založení se starým registračním JWT ze Secretu může selhat; issuance
    # EAA potřebuje jen mdoc-pid-name, proto to nesmí zastavit etapu.
    post_status, _ = stage06.http_json("POST", "/api/verifier/config", token, config)
    if post_status in (200, 201):
        print(f"Konfigurace {config['id']} je založená.")
    else:
        print(f"Konfigurace {config['id']} se nezaložila (HTTP {post_status}), pokračuje se.")


def import_attestation_chain(token: str) -> None:
    status, _ = stage06.http_json("GET", "/api/key-chain/eudiplo-attestation", token)
    if status == 200:
        print("Attestační klíč eudiplo-attestation už existuje.")
        return
    key_pem = stage06.secret_bytes("sandbox-pki", "pubeaa-ca.key")
    crt_pem = stage06.secret_bytes("sandbox-pki", "pubeaa-ca.crt")
    if not key_pem or not crt_pem:
        fail("Secret sandbox-pki nemá pubeaa-ca. Hodnoty se nevypisují.")
    converted = subprocess.run(
        ["openssl", "pkcs8", "-topk8", "-nocrypt"],
        input=key_pem,
        capture_output=True,
        check=False,
    )
    if converted.returncode or b"BEGIN PRIVATE KEY" not in converted.stdout:
        fail("Převod Pub-EAA CA na PKCS#8 selhal. Tajné hodnoty se nevypisují.")
    body = load_json("key-chain-attestation.template.json")
    body["keyPem"] = converted.stdout.decode()
    body["crt"] = [crt_pem.decode()]
    post_status, _ = stage06.http_json("POST", "/api/key-chain/import", token, body)
    if post_status not in (200, 201):
        fail(f"Import Pub-EAA CA vrátil HTTP {post_status}.")
    print("Attestační řetězec eudiplo-attestation je importovaný.")


def main() -> int:
    der_b64 = stage06.fetch_lote_der_b64()
    if not der_b64:
        print("Veřejný certifikát podepisovatele LoTE zatím není dostupný. Konfigurace etapy 07 se neaplikuje.")
        return 0
    token = stage06.tenant_token()
    import_attestation_chain(token)

    sdjwt_jwt = stage06.secret_text("eudiplo-rp-registration", "registration-sdjwt.jwt") or stage06.secret_text(
        "eudiplo-rp-registration", "registration.jwt"
    )
    if sdjwt_jwt:
        sdjwt = stage06.fill_trust(load_json("presentation-sdjwt-pid.json"), der_b64)
        sdjwt["registration_cert"]["jwt"] = sdjwt_jwt.strip()
        ensure_presentation(token, sdjwt)
    else:
        print("Registrační JWT pro SD-JWT PID chybí. Konfigurace sdjwt-pid-name se přeskočí.")

    provider = load_json("attribute-provider-pid-claims.json")
    upsert(
        token,
        "/api/issuer/attribute-providers/pid-claims",
        "/api/issuer/attribute-providers",
        "/api/issuer/attribute-providers/pid-claims",
        provider,
        "Attribute provider pid-claims",
    )

    list_status, configs = stage06.http_json("GET", "/api/verifier/config", token)
    live_status, live = stage06.http_json("GET", "/api/issuer/config", token)
    preferred_id = None
    if live_status == 200 and isinstance(live, dict):
        for server in live.get("authorizationServers") or []:
            if isinstance(server, dict) and server.get("type") == "oid4vp":
                preferred_id = server.get("presentationConfigId")
    picked = pick_presentation_config(configs, preferred_id) if list_status == 200 else None
    presentation_id, credential_query_id = picked if picked else (None, None)

    credential = load_json("credential-eaa-membership.json")
    credential["keyChainId"] = "eudiplo-attestation"
    if credential_query_id:
        credential["subjectBinding"]["credentialQueryId"] = credential_query_id
    upsert(
        token,
        "/api/issuer/credentials/sandbox-membership",
        "/api/issuer/credentials",
        "/api/issuer/credentials/sandbox-membership",
        credential,
        "Konfigurace sandbox-membership",
    )

    # Key chain podepsaných metadat se zachovává z živé konfigurace, seedové
    # jméno eudiplo-access proto není podmínkou (operátor má vlastní).
    if not presentation_id:
        print("Prezentace mdoc PID chybí. Issuance konfigurace se přeskočí.")
        if isinstance(configs, list):
            for config in configs:
                if isinstance(config, dict):
                    creds = (config.get("dcql_query") or {}).get("credentials") or []
                    summary = [
                        (c.get("id"), (c.get("meta") or {}).get("doctype_value"),
                         [claim.get("path") for claim in c.get("claims") or []])
                        for c in creds if isinstance(c, dict)
                    ]
                    print(f"  konfigurace {config.get('id')}: {summary}")
        else:
            print(f"  seznam konfigurací má tvar {type(configs).__name__}")
    else:
        seed = fill_wallet_trust(load_json("issuance.json"), der_b64)
        seed["authorizationServers"][0]["presentationConfigId"] = presentation_id
        print(f"Issuance pid-login použije prezentaci {presentation_id}.")
        issuer_jwt = stage06.secret_text("eudiplo-rp-registration", "registration-issuer.jwt")
        issuance = merge_issuance(live if live_status == 200 else None, seed, issuer_jwt)
        if (issuance.get("signedMetadata") or {}).get("keyChainId") == "eudiplo-access":
            kc_status, chains = stage06.http_json("GET", "/api/key-chain", token)
            if isinstance(chains, list):
                for chain in chains:
                    if isinstance(chain, dict):
                        cert = chain.get("activeCertificate")
                        print(f"Key chain {chain.get('id')}: usageType={chain.get('usageType')} type={chain.get('type')} popis={chain.get('description')!r} cert={type(cert).__name__}:{len(cert) if isinstance(cert, str) else ''}")
            else:
                print(f"Seznam key chainů má tvar {type(chains).__name__}")
            print(f"Živá issuance pole: {sorted(live) if isinstance(live, dict) else type(live).__name__}")
            print(f"Živé signedMetadata: {(live or {}).get('signedMetadata') if isinstance(live, dict) else None}")
        post_status, post_payload = stage06.http_json("POST", "/api/issuer/config", token, issuance)
        if post_status not in (200, 201):
            fail(f"POST issuance config vrátil HTTP {post_status}.{api_detail(post_payload)}")
        print("Issuance konfigurace tenantu sandbox je uložená.")

    eaa_jwt = stage06.secret_text("eudiplo-rp-registration", "registration-eaa.jwt") or sdjwt_jwt
    if eaa_jwt:
        eaa = stage06.fill_trust(load_json("presentation-eaa-membership.json"), der_b64)
        eaa["registration_cert"]["jwt"] = eaa_jwt.strip()
        ensure_presentation(token, eaa)
    else:
        print("Registrační JWT pro ověření EAA chybí. Konfigurace eaa-membership se přeskočí.")

    print("Konfigurace etapy 07 je připravená v dostupném rozsahu. Tajné hodnoty se nevypisují.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
