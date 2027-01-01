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
    """Najdi prezentaci PID se jménem a příjmením; jméno nemusí být seedové.

    Operátor si konfigurace zakládá v UI pod vlastními jmény a s WRPRC
    z hub registrace, seedové mdoc-pid-name pak v EUDIPLO vůbec nemusí být.
    Prezentace nastavená v živé issuance konfiguraci má přednost: subject
    binding dokladu se musí vázat na její credential query, jinak issuance
    po úspěšné prezentaci spadne (2026-12-31, pid verification basic).
    Preferovaná prezentace smí být i SD-JWT PID (pid_verify_basic s query
    jwt_pid_basic); bez preference se bere mdoc, aby se výchozí chování
    neměnilo pouhou existencí SD-JWT konfigurace.
    """
    if not isinstance(configs, list):
        return None
    fallback = None
    preferred_mdoc = None
    preferred_sdjwt = None
    for config in configs:
        if not isinstance(config, dict) or not config.get("id"):
            continue
        for credential in (config.get("dcql_query") or {}).get("credentials") or []:
            meta = credential.get("meta") or {}
            paths = {tuple(claim.get("path") or []) for claim in credential.get("claims") or []}
            if meta.get("doctype_value") == "eu.europa.ec.eudi.pid.1":
                needed = {
                    ("eu.europa.ec.eudi.pid.1", "given_name"),
                    ("eu.europa.ec.eudi.pid.1", "family_name"),
                }
                is_mdoc = True
            elif "urn:eudi:pid:1" in (meta.get("vct_values") or []) and config["id"] == preferred_id:
                needed = {("given_name",), ("family_name",)}
                is_mdoc = False
            else:
                continue
            if needed <= paths:
                candidate = (config["id"], credential.get("id") or "pid")
                if config["id"] == preferred_id:
                    # Jedna prezentace může žádat mdoc i SD-JWT PID
                    # (pid_verificaion); mdoc query má přednost, SD-JWT
                    # se bere jen když mdoc v prezentaci není.
                    if is_mdoc:
                        preferred_mdoc = preferred_mdoc or candidate
                    else:
                        preferred_sdjwt = preferred_sdjwt or candidate
                elif config["id"] == "mdoc-pid-name" and not preferred_id:
                    return candidate
                if is_mdoc:
                    fallback = fallback or candidate
    return preferred_mdoc or preferred_sdjwt or fallback


def consistency_problems(live: object, configs: object, credential: object, provider: object) -> list[str]:
    """Konzistence subjectBinding dokladu se zbytkem issuance konfigurace.

    credentialQueryId musí být id credential query té prezentace, kterou
    používá oid4vp autorizační server issuance; jinak issuance po úspěšné
    prezentaci PID spadne na generickou chybu peněženky (2026-12-31).
    Claims webhook (attribute provider) a pole dokladu musí nést stejné
    jméno a příjmení, jaké prezentace žádá.
    """
    problems: list[str] = []
    servers = []
    if isinstance(live, dict):
        servers = [s for s in live.get("authorizationServers") or [] if isinstance(s, dict)]
    oid4vp = [s for s in servers if s.get("type") == "oid4vp"]
    if not oid4vp:
        problems.append("issuance konfigurace nemá oid4vp autorizační server")
        preferred_id = None
    else:
        preferred_id = oid4vp[0].get("presentationConfigId")
        if oid4vp[0].get("id") != "pid-login":
            problems.append(f"oid4vp autorizační server má id {oid4vp[0].get('id')!r}, ne pid-login")
    picked = pick_presentation_config(configs, preferred_id)
    if not picked:
        problems.append("žádná prezentace PID se jménem a příjmením neexistuje")
        return problems
    presentation_id, query_id = picked
    if preferred_id and preferred_id != presentation_id:
        problems.append(
            f"autorizační server odkazuje na prezentaci {preferred_id}, "
            f"která není použitelná prezentace PID (vybraná je {presentation_id})"
        )
    if not isinstance(credential, dict):
        problems.append("konfigurace dokladu sandbox-membership neexistuje")
        return problems
    binding = credential.get("subjectBinding") or {}
    if binding.get("credentialQueryId") != query_id:
        problems.append(
            f"subjectBinding.credentialQueryId je {binding.get('credentialQueryId')!r}, "
            f"ale credential query prezentace {presentation_id} má id {query_id!r}"
        )
    bound = {
        (tuple(field.get("presented") or []), tuple(field.get("source") or []))
        for field in binding.get("fields") or [] if isinstance(field, dict)
    }
    expected = {(("given_name",), ("given_name",)), (("family_name",), ("family_name",))}
    if bound != expected:
        problems.append(f"subjectBinding.fields jsou {sorted(bound)}, čeká se given_name a family_name")
    issued = {tuple(field.get("path") or []) for field in credential.get("fields") or [] if isinstance(field, dict)}
    if issued != {("given_name",), ("family_name",)}:
        problems.append(f"pole dokladu jsou {sorted(issued)}, čeká se given_name a family_name")
    if credential.get("attributeProviderId") != "pid-claims":
        problems.append(f"attributeProviderId je {credential.get('attributeProviderId')!r}, ne pid-claims")
    # Bez keyAttestationsRequired publikuje EUDIPLO proof_types_supported
    # attestation i jwt bez key_attestations_required a peněženka v ETSI
    # profilu nenajde kompatibilní proof type (log 2027-01-01: attestation
    # Unsupported missing key_attestations_required, jwt bez požadavku).
    # Hodnoty zrcadlí PID Issuer, jehož doklady peněženka přijímá.
    config = credential.get("config") or {}
    expected_ka = {
        "key_storage": ["iso_18045_high"],
        "user_authentication": ["iso_18045_high"],
    }
    if config.get("keyAttestationsRequired") != expected_ka:
        problems.append(
            f"config.keyAttestationsRequired je {config.get('keyAttestationsRequired')!r}, "
            f"čeká se {expected_ka!r}"
        )
    if set(config.get("proofTypesSupported") or []) != {"attestation", "jwt"}:
        problems.append(
            f"config.proofTypesSupported je {config.get('proofTypesSupported')!r}, "
            "čeká se attestation a jwt"
        )
    if not isinstance(provider, dict) or provider.get("url") != "http://eaa-provider:8080/claims":
        url = provider.get("url") if isinstance(provider, dict) else None
        problems.append(f"claims webhook pid-claims míří na {url!r}, ne http://eaa-provider:8080/claims")
    return problems


def describe_state(label: str, live: object, configs: object, credential: object, provider: object) -> list[str]:
    """Vypíše necitlivý souhrn vazeb a vrátí nalezené nesrovnalosti."""
    print(f"Kontrola konzistence ({label}):")
    if isinstance(live, dict):
        for server in live.get("authorizationServers") or []:
            if isinstance(server, dict):
                print(f"  autorizační server: type={server.get('type')} id={server.get('id')} "
                      f"presentationConfigId={server.get('presentationConfigId')}")
    if isinstance(configs, list):
        for config in configs:
            if not isinstance(config, dict):
                continue
            for cred in (config.get("dcql_query") or {}).get("credentials") or []:
                if isinstance(cred, dict):
                    paths = [claim.get("path") for claim in cred.get("claims") or [] if isinstance(claim, dict)]
                    print(f"  prezentace {config.get('id')}: credential query id={cred.get('id')} "
                          f"doctype={(cred.get('meta') or {}).get('doctype_value')} claims={paths}")
    if isinstance(credential, dict):
        binding = credential.get("subjectBinding") or {}
        config = credential.get("config") or {}
        print(f"  doklad {credential.get('id')}: attributeProviderId={credential.get('attributeProviderId')} "
              f"subjectBinding.credentialQueryId={binding.get('credentialQueryId')} "
              f"fields={binding.get('fields')} onMismatch={binding.get('onMismatch')} "
              f"onIncomplete={binding.get('onIncomplete')} "
              f"proofTypesSupported={config.get('proofTypesSupported')} "
              f"keyAttestationsRequired={config.get('keyAttestationsRequired')}")
    else:
        print("  doklad sandbox-membership: chybí")
    if isinstance(provider, dict):
        print(f"  attribute provider {provider.get('id')}: url={provider.get('url')}")
    problems = consistency_problems(live, configs, credential, provider)
    if problems:
        for problem in problems:
            print(f"  NESROVNALOST: {problem}")
    else:
        print("  subjectBinding, prezentace, claims webhook, autorizační server i key attestation jsou v souladu.")
    return problems


def fetch_state(token: str) -> tuple[object, object, object, object]:
    def get(path: str) -> object:
        status, payload = stage06.http_json("GET", path, token)
        return payload if status == 200 else None

    return (
        get("/api/issuer/config"),
        get("/api/verifier/config"),
        get("/api/issuer/credentials/sandbox-membership"),
        get("/api/issuer/attribute-providers/pid-claims"),
    )


def ensure_presentation(token: str, config: dict) -> None:
    """Existující prezentaci nepřepisuj: může nést WRPRC z hub registrace."""
    status, _ = stage06.http_json("GET", f"/api/verifier/config/{config['id']}", token)
    if status == 200:
        print(f"Konfigurace {config['id']} už existuje, ponechává se.")
        return
    # Založení se starým registračním JWT ze Secretu může selhat; issuance
    # EAA potřebuje pid_verify_basic, proto to nesmí zastavit etapu.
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
    describe_state("stav před srovnáním", *fetch_state(token))
    import_attestation_chain(token)

    sdjwt_jwt = stage06.secret_text("eudiplo-rp-registration", "registration-sdjwt.jwt") or stage06.secret_text(
        "eudiplo-rp-registration", "registration.jwt"
    )
    if sdjwt_jwt:
        sdjwt = stage06.fill_trust(load_json("presentation-sdjwt-pid.json"), der_b64)
        sdjwt["registration_cert"]["jwt"] = sdjwt_jwt.strip()
        ensure_presentation(token, sdjwt)
        # Pid verification basic je výchozí prezentace pid-login pro vydání
        # EAA; komplexní pid_verificaion operátora nefunguje (2026-12-31).
        basic = stage06.fill_trust(load_json("presentation-pid-verify-basic.json"), der_b64)
        basic["registration_cert"]["jwt"] = sdjwt_jwt.strip()
        ensure_presentation(token, basic)
    else:
        print("Registrační JWT pro SD-JWT PID chybí. Konfigurace sdjwt-pid-name a pid_verify_basic se přeskočí.")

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
    # Výchozí prezentace pid-login je pid verification basic ze seedu;
    # komplexní pid_verificaion nefunguje, takže živá volba ji nesmí
    # vrátit. Vstup workflow může prezentaci výslovně přepsat. Když basic
    # v tenantu chybí a založit nešla, pick spadne na mdoc zálohu.
    preferred_id = os.environ.get("PRESENTATION_CONFIG_ID") or "pid_verify_basic"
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
        print("Prezentace PID chybí. Issuance konfigurace se přeskočí.")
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
            # Seedové jméno v tenantu není; access chain se pozná podle usageType.
            kc_status, chains = stage06.http_json("GET", "/api/key-chain", token)
            access = next(
                (c["id"] for c in chains if isinstance(c, dict) and c.get("usageType") == "access"),
                None,
            ) if isinstance(chains, list) else None
            if access:
                issuance["signedMetadata"] = {"keyChainId": access}
                print(f"Signed metadata podepíše access key chain {access}.")
            else:
                issuance.pop("signedMetadata", None)
                print("Access key chain chybí, signed metadata se vynechají.")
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

    problems = describe_state("stav po srovnání", *fetch_state(token))
    if problems:
        fail("Issuance konfigurace po srovnání není konzistentní, viz nesrovnalosti výše.")
    print("Konfigurace etapy 07 je připravená v dostupném rozsahu. Tajné hodnoty se nevypisují.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
