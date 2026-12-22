# Připnutá matice verzí sandboxu

Matice je připnutá podle pravidla: vždy nejnovější stabilní verze; pokud stabilní verze není, použije se nejnovější vydaná verze. Úkol eviduje [#18](https://github.com/l-ra/wallet-sandbox/issues/18). Kompatibilita sestavy na cíli zatím ověřená není. Tato revize cíl nemění.

Stabilní verze je vydání bez označení alpha, beta, rc, demo, nightly nebo snapshot. Android peněženka vydává jen kanál Demo, proto se u ní bere nejnovější vydaný Demo release.

| Komponenta | Připnutá verze | Image nebo zdroj | Proč tato verze |
| --- | --- | --- | --- |
| Android wallet | `2026.12.44-Demo`, commit `267e08b9a32ccaa69b60fce26d29c7dd1722db31` | Import v `wallet/android/`, varianta `sandbox`. | Stabilní kanál bez Demo neexistuje. Nejnovější vydaný release je `2026.12.44-Demo` (4. 12. 2026). |
| EUDIPLO | `11.3.0` | `ghcr.io/eudiplo/eudiplo:11.3.0`, `ghcr.io/eudiplo/eudiplo-client:11.3.0` | Nejnovější stabilní release `v11.3.0` (22. 12. 2026). Na clusteru zatím běží nasazená `11.2.0`; upgrade až po merge a výslovném `helm-install`. |
| PID Issuer | `v0.11.3` | `ghcr.io/eu-digital-identity-wallet/eudi-srv-pid-issuer:v0.11.3` | Nejnovější stabilní release. |
| Keycloak ABCA | `0.2.3` | Maven `eu.europa.ec.eudi:abca-keycloak-ext:0.2.3` | Nejnovější stabilní release rozšíření. |
| Keycloak | `26.8.4-1` | `quay.io/keycloak/keycloak:26.8.4-1` | Nejnovější stabilní Keycloak je `26.8.4`. Kontejnerový rebuild `26.8.4-1` je nejnovější vydaný image této verze. README ABCA uvádí Keycloak 26.6.2; compose PID Issueru `v0.11.3` používá 26.8.2-3. Kompatibilita 26.8.4-1 s ABCA 0.2.3 se ověří až při běhu na cíli. Image se sestaví z `images/keycloak-abca/` jako `ghcr.io/l-ra/wallet-sandbox/keycloak-abca:0.2.3-kc26.8.4-1`. |
| Wallet Provider | `v0.2.2` | `ghcr.io/eu-digital-identity-wallet/eudi-srv-wallet-provider:v0.2.2` | Nejnovější stabilní release. |
| Registrátor RP | `v0.2.2` | Dockerfile `images/rp-registrar/`, image `ghcr.io/l-ra/wallet-sandbox/rp-registrar:v0.2.2` | Nejnovější stabilní release. Oficiální verzovaný image není. |
| Verifier | `v0.12.3` | `ghcr.io/eu-digital-identity-wallet/eudi-srv-verifier-endpoint:v0.12.3` | Nejnovější stabilní release. |
| Trust Validator | `v0.1.0` | `ghcr.io/eu-digital-identity-wallet/eudi-srv-trust-validator:v0.1.0` | Jediná stabilní verze bez přípony alpha. Novější vydání jsou `*-alpha`; nejnovější z nich je `0.3.2-alpha`. Chart dřív ukazoval neexistující GHCR tag `v0.3.2-alpha`; publikovaný tag je `0.3.2-alpha`. |
| Status List | `v0.10.0` | `ghcr.io/eu-digital-identity-wallet/eudi-srv-statuslist-py:0.10.0` | Nejnovější stabilní release. GHCR tag je bez prefixu `v`. Compose PID Issueru `v0.11.3` stále staví status list `v0.9.0`. |
| EJBCA CE | `9.6.3` | `keyfactor/ejbca-ce:9.6.3` | Nejnovější stabilní release (`r9.6.3`) a stejný Docker tag. |
| RC signer | commit `c0ab35cd21b59fe93567ed450e4582eb0918ed40` | Dockerfile `images/rprc-signer/` | Release ani tag neexistuje. Připnutý je aktuální commit výchozí větve, tedy nejnovější dostupný zdroj. |
| NGINX unprivileged | `1.30.6-alpine` | `nginxinc/nginx-unprivileged:1.30.6-alpine` | Řada 1.30 je aktuální stabilní NGINX. 1.31 je mainline. Nejnovější patch stabilní řady je 1.30.6. |
| LoTE SDK | `@owf/eudi-lote@0.9.0` | npm dist-tag `latest` | Nejnovější stabilní balík. Dist-tag `alpha` ukazuje na `0.9.1-alpha-…`. |
| Trusted List Manager | `v0.2.0` | `eu-digital-identity-wallet/eudi-srv-web-trustedlist-manager-py` | Nejnovější a jediný stabilní release. Etapa 09 je přeskočená; jádro zůstává na podepsaných LoTE. |

Ověřené dvojice registrátor–signer a issuer–Keycloak se zapíšou až po běhu na cíli. Etapa 08 udržuje tuto tabulku jako zdroj připnutých verzí pro runbook.
