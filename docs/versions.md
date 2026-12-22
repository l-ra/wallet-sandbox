# Kandidátní verze sestavy

Matice verzí se připne až v [#18](https://github.com/l-ra/wallet-sandbox/issues/18). Níže jsou kandidáti pro první kompatibilní sestavu. Nejsou akceptačním připnutím.

| Komponenta | Kandidát | Poznámka |
| --- | --- | --- |
| Android wallet | `2026.12.44-Demo`, commit `267e08b9a32ccaa69b60fce26d29c7dd1722db31` | Import v `wallet/android/`, varianta `sandbox`. |
| EUDIPLO | `11.2.0` | Chart `eudiplo/` už existuje. |
| PID Issuer | `v0.11.3` | Image `ghcr.io/eu-digital-identity-wallet/eudi-srv-pid-issuer:v0.11.3`. Compose této verze staví Keycloak ABCA `0.2.3` a Keycloak `26.8.2-3`. |
| Keycloak ABCA | `0.2.3` | Image se sestaví z `images/keycloak-abca/`. README rozšíření uvádí Keycloak 26.6.2; compose PID Issueru používá 26.8.2-3. |
| Wallet Provider | `v0.2.2` | Image `ghcr.io/eu-digital-identity-wallet/eudi-srv-wallet-provider:v0.2.2`. |
| Registrátor RP | `v0.2.2` | Oficiální verzovaný image není; Dockerfile `images/rp-registrar/`. |
| Verifier | `v0.12.3` | Image `ghcr.io/eu-digital-identity-wallet/eudi-srv-verifier-endpoint:v0.12.3`. |
| Trust Validator | `v0.3.2-alpha` | Image `ghcr.io/eu-digital-identity-wallet/eudi-srv-trust-validator:v0.3.2-alpha`. |
| Status List | `v0.10.0` | Kandidátní tag image `0.10.0`. Compose PID Issueru `v0.11.3` stále používá status list `v0.9.0`. |
| EJBCA CE | `9.6.3` | Image `keyfactor/ejbca-ce:9.6.3`. |
| RC signer | commit `c0ab35cd21b59fe93567ed450e4582eb0918ed40` | Release není; Dockerfile `images/rprc-signer/`. |

Ověřené dvojice registrátor–signer a issuer–Keycloak se zapíšou až po běhu na cíli. Tato revize cíl nemění.
