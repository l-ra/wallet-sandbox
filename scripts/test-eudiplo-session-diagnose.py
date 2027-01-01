#!/usr/bin/env python3
"""Test read-only diagnostiky redirectu: kód ani state se nesmí vypsat."""
from __future__ import annotations

import importlib.util
import json
from pathlib import Path

SCRIPT = Path(__file__).with_name("ci-eudiplo-session-diagnose.py")
SPEC = importlib.util.spec_from_file_location("diagnose", SCRIPT)
diagnose = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(diagnose)

AS_ISSUER = ("https://eudiplo-api.sandbox.walletmap.eu"
             "/issuers/sandbox/authorization-servers/pid-login")
STATE = "tajny-state-123"
CODE = "tajny-kod-456"


def main() -> int:
    text = (f"redirect eu.europa.ec.euidi://authorization?code={CODE}"
            f"&state={STATE}&iss={AS_ISSUER}")
    params = diagnose.scan_redirect_params(text, STATE, AS_ISSUER)
    assert params is not None
    assert params["param_names"] == ["code", "iss", "state"], params
    assert params["iss"] == AS_ISSUER
    assert params["iss_matches_as_metadata"] is True
    assert params["state_matches_authorize"] is True
    assert params["code_present"] is True
    rendered = json.dumps(params)
    assert CODE not in rendered and STATE not in rendered

    mismatch = diagnose.scan_redirect_params(
        f"?code={CODE}&state=jiny&iss=https://example.invalid", STATE, AS_ISSUER)
    assert mismatch["state_matches_authorize"] is False
    assert mismatch["iss_matches_as_metadata"] is False

    assert diagnose.scan_redirect_params("zadne parametry", STATE, AS_ISSUER) is None

    redacted = diagnose.redact(text)
    assert CODE not in redacted and STATE not in redacted
    assert "code=<redacted>" in redacted and "state=<redacted>" in redacted
    assert AS_ISSUER in redacted

    session = {
        "authorizationServerId": "pid-login",
        "authorization_code": "hash-kodu",
        "auth_queries": {
            "redirect_uri": "eu.europa.ec.euidi://authorization?x=1",
            "state": STATE,
            "response_type": "code",
        },
    }
    summary = diagnose.redirect_summary(session, AS_ISSUER)
    assert summary["redirect_uri_base"] == "eu.europa.ec.euidi://authorization"
    assert summary["state_in_authorize_present"] is True
    assert summary["authorization_code_issued"] is True
    assert summary["expected_iss_from_as_metadata"] == AS_ISSUER
    rendered = json.dumps(summary)
    assert STATE not in rendered and "hash-kodu" not in rendered

    print("Test diagnostiky redirectu prošel: kód ani state se nevypisují.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
