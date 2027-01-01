# Šablony tenantu sandbox pro EUDIPLO 11.3.0

Pravidla: [AGENTS.md](../../../AGENTS.md). Privátní klíče, PKCS#12, hesla a registrační JWT do těchto souborů nepatří.

| Soubor | Účel |
| --- | --- |
| `key-chain-access.template.json` | Import přístupového klíče. `keyPem` a `crt` doplní workflow z PKCS#12. |
| `presentation-mdoc-pid.json` | DCQL pro `mso_mdoc` PID, jen `given_name` a `family_name`. Důvěra přes `PIDProviders.jwt`. |
| `presentation-mdoc-pid-overask.json` | Oddělená konfigurace, která žádá i `birth_date`. EUDIPLO ji má odmítnout, pokud registrace tento prvek nepokrývá. |
| `presentation-sdjwt-pid.json` | DCQL pro SD-JWT PID `urn:eudi:pid:1`, jen jméno a příjmení. |
| `presentation-pid-verify-basic.json` | Pid verification basic: výchozí prezentace `pid-login` pro vydání EAA, SD-JWT PID se základními údaji, credential query `jwt_pid_basic`. |
| `presentation-eaa-membership.json` | DCQL pro testovací EAA. Důvěra přes `PubEAAProviders.jwt`. |
| `credential-eaa-membership.json` | Vydání EAA po ověření PID, s `subjectBinding`. `vct` je na kořeni konfigurace, ne v `config`. `config.keyAttestationsRequired` (`iso_18045_high` pro `key_storage` i `user_authentication`, jako PID Issuer) a `config.proofTypesSupported` (`attestation`, `jwt`) musí zůstat: bez nich metadata nesou proof typy bez `key_attestations_required` a peněženka v ETSI profilu nenajde kompatibilní proof type. |
| `issuance.json` | OID4VP přihlášení PID, wallet attestation a podepsaná metadata. |
| `attribute-provider-pid-claims.json` | Interní provider `http://eaa-provider:8080/claims`. |
| `key-chain-attestation.template.json` | External CA chain pro podpis EAA. Klíč CA doplní workflow. |

`verifierX509Der` se při aplikaci doplní z veřejného `https://trust.sandbox.walletmap.eu/lote-signer.pem`. `registration_cert.jwt` doplní workflow ze Secretu `eudiplo-rp-registration`.
