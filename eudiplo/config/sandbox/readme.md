# Šablony tenantu sandbox pro EUDIPLO 11.3.0

Pravidla: [AGENTS.md](../../../AGENTS.md). Privátní klíče, PKCS#12, hesla a registrační JWT do těchto souborů nepatří.

| Soubor | Účel |
| --- | --- |
| `key-chain-access.template.json` | Import přístupového klíče. `keyPem` a `crt` doplní workflow z PKCS#12. |
| `presentation-mdoc-pid.json` | DCQL pro `mso_mdoc` PID, jen `given_name` a `family_name`. Důvěra přes `PIDProviders.jwt`. |
| `presentation-mdoc-pid-overask.json` | Oddělená konfigurace, která žádá i `birth_date`. EUDIPLO ji má odmítnout, pokud registrace tento prvek nepokrývá. |

`verifierX509Der` se při aplikaci doplní z veřejného `https://trust.sandbox.walletmap.eu/lote-signer.pem`. `registration_cert.jwt` doplní workflow ze Secretu `eudiplo-rp-registration`.
