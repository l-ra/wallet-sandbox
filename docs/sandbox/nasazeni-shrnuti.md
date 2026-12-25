# Shrnutí skutečného nasazení sandboxu

Tento zápis popisuje skutečný stav sandboxu k 24. 12. 2026 po merge PR [#77](https://github.com/l-ra/wallet-sandbox/pull/77) na `main` `86b3be6`, publikaci image registrátoru a opakovaném `stage-05.yaml`. Veřejná rozhraní se ověřila přímými HTTPS requesty na hostname `*.sandbox.walletmap.eu`. Na adresu Ingress se nečekalo. Cluster se při této aktualizaci dokumentace znovu neměnil. Tajné hodnoty se nevypisují.

Opakovatelný postup nasazení je v [runbooku](08-runbook.md). Připnuté verze jsou v [docs/versions.md](../versions.md). Etapa 09 je přeskočená a důvěra zůstává na podepsaných LoTE.

Provozní služby běží v namespace `edw-sbx`. Izolovaná zkouška obnovy doběhla do `edw-sbx-restore` bez veřejného Ingress.

## Veřejné služby

| Komponenta | Nasazení | Veřejná adresa | Živý výsledek 24. 12. 2026 | Co ještě chybí |
| --- | --- | --- | --- | --- |
| EUDIPLO UI | Release `default`, image `11.3.0` po upgradu v etapě 07 | `https://eudiplo.sandbox.walletmap.eu` | UI `/` i `/health` vrátily 200 (`healthy`) | Registrovaná prezentace PID na telefonu |
| EUDIPLO API | Stejný release, tenant `sandbox` | `https://eudiplo-api.sandbox.walletmap.eu` | `/health` 200, `/api/docs` a `/docs` 200, anonymní `GET /api/tenant` 401 | Secret `eudiplo-rp-registration` s PKCS#12 a registračním JWT |
| Keycloak | Realm `pid-issuer-realm`, osoby `sandbox-operator` a `sandbox-tester` | `https://idp.sandbox.walletmap.eu` | OIDC metadata realmu 200 včetně `challenge_endpoint` | Vydání PID na fyzickém telefonu |
| PID Issuer | `v0.11.3`, bootstrap WRPAC a bootstrap WRPRC | `https://pid.sandbox.walletmap.eu` | Metadata `/.well-known/openid-credential-issuer` 200; `issuer_info` nese `sub` `urn:wallet-sandbox:pid-issuer` a entitlement PID providera | Registrace v registrátoru a výměna bootstrap certifikátů |
| Wallet Provider | `v0.2.2` | `https://wallet-provider.sandbox.walletmap.eu` | `/` vrací 302 na `/swagger`, `/swagger` vrátilo 200 | Inicializace peněženky z APK na telefonu |
| Status List | `0.10.0`, veřejné jen čtecí cesty | `https://status.sandbox.walletmap.eu` | Host odpovídá přes HTTPS. `/` vrací 404. `/token_status_list` a `/identifier_list` bez existujícího seznamu vracejí 404 | Zápis stavu po vydání dokladu |
| LoTE / trust | Podepsané seznamy na PVC | `https://trust.sandbox.walletmap.eu` | `/`, `lote-signer.pem` a `PIDProviders.jwt`, `WRPACProviders.jwt`, `WRPRCProviders.jwt`, `WalletProviders.jwt`, `PubEAAProviders.jwt` vrátily 200 | Instalace APK s vloženým sandboxovým podepisovatelem LoTE na telefonu |
| Registrátor RP | `v0.2.2`, intended use `1` po publikaci image a `stage-05.yaml` [51538385634](https://github.com/l-ra/wallet-sandbox/actions/runs/51538385634) | `https://rp-registry.sandbox.walletmap.eu` | `/` a `/guide` 200. `GET /wrp` 200 s prázdným seznamem. `GET /authentication` 200 s výzvou `eudi-openid4vp://` | Přihlášení PID, registrace PID Issueru a EUDIPLO |
| Verifier registrátoru | `v0.12.3`, bootstrap WRPRC, intended use `1` | `https://rp-verifier.sandbox.walletmap.eu` | `GET /actuator/health` 200 `UP`. Kořen `/` vrací 307 na `/swagger-ui` | — |
| Rozcestník | Chart a image `0.1.0` jsou v Gitu; na cíli zatím nenasazené | `https://rozcestnik.sandbox.walletmap.eu` | Tato revize cíl nemění. Živé HTTPS se ověří až po merge, publikaci image a `helm-install.yaml`. | Publikace image, instalace a ověření záložek Rozcestník a Architektura |

## Interní služby

Tyto služby nemají veřejný Ingress. Ready stav doložily příslušné workflow. Tato aktualizace dokumentace cluster znovu nečetla.

| Komponenta | Nasazení | Veřejná adresa | Poslední doložený stav | Co ještě chybí |
| --- | --- | --- | --- | --- |
| PKI | OpenSSL bootstrap v Secretu `sandbox-pki` | žádná | Etapa 03 klíče znovu negenerovala a Secret ponechala | Obnova LoTE podle runbooku, až bude potřeba |
| Trust Validator | `v0.1.0`, truststore Wallet Provideru | žádná | Etapa 03 a 04: rollout Ready po sandboxovém arm64 image | Samostatná akceptace atestace z telefonu |
| EJBCA | CE `9.6.3`, `TLS_SETUP_ENABLED=simple` | žádná | Etapa 05 Ready. P12 workflow [51410467311](https://github.com/l-ra/wallet-sandbox/actions/runs/51410467311) zapnulo REST, CA `PID Issuer CA - CZ 02` a profily `WRPAC` | Správa zůstává interní |
| TSA | `sandbox-tsa:0.1.0` | žádná | Etapa 05 Ready; RC signer ji volá jako `http://sandbox-tsa:3161` | — |
| RC signer | commit `c0ab35cd21b59fe93567ed450e4582eb0918ed40` | žádná | Etapa 05 Ready po doplnění TSA | Vydání WRPRC z registrátoru po registraci RP |
| eaa-provider | interní attribute provider | žádná | Etapa 07 Ready | Vydání testovacího EAA čeká na registrační JWT a přístupový klíč EUDIPLO |

## Registrátor a PID Issuer

Přihlášení do registrátoru vyžaduje mdoc PID z peněženky. Jiná autentizace registrátor `v0.2.2` nemá. Keycloak heslo `sandbox-operator` k registrátoru nestačí.

Sandboxový intended use je `1`. Chart verifieru, bootstrap WRPRC i živý `POST /ui/presentations` tuto hodnotu používají. Image registrátoru při sestavení nastaví `intended_use_id` na `1`. Živý `GET https://rp-registry.sandbox.walletmap.eu/authentication` vrací 200 a výzvu peněženky `eudi-openid4vp://`.

`GET /wrp` vrací podepsaný prázdný seznam. `GET /wrp/urn:wallet-sandbox:pid-issuer` hlásí, že Wallet Relying Party neexistuje.

PID Issuer proto běží na bootstrap WRPAC z etapy 03 a bootstrap WRPRC z etapy 04. Veřejná metadata issueru tento bootstrap registrační certifikát publikují. Registrátor o subjektu neví. Etapa 05 má bootstrap WRPRC nahradit až po registraci.

Klientský P12 z EJBCA je přihlášení registrátoru k EJBCA REST. Operátora do registrátoru nepřihlásí.

## Etapy a zbývající práce

| Etapa | Skutečný stav |
| --- | --- |
| 01 | EUDIPLO čistě nasazené; později upgradované na 11.3.0 |
| 02 | Charty, aplikační databáze a APK buildy existují. Workflow [51426389929](https://github.com/l-ra/wallet-sandbox/actions/runs/51426389929) sestavilo sandbox APK z `dd5aa29` po vložení sandboxového podepisovatele LoTE. Instalace na telefonu neproběhla |
| 03 | PKI a podepsané LoTE jsou publikované |
| 04 | Keycloak, PID Issuer, Wallet Provider, Status List a Trust Validator běží. Akceptace PID na telefonu neproběhla |
| 05 | Služby etapy 05 včetně registrátoru běží. `GET /authentication` vrací výzvu peněženky. Operátorské přihlášení a registrace RP zůstávají nedokončené |
| 06 | Workflow doběhlo a přeskočilo import klíče, protože chybí `eudiplo-rp-registration` |
| 07 | EUDIPLO 11.3.0, `eaa-provider` a konfigurace `sandbox-membership` jsou na cíli. SD-JWT, issuance a prezentace EAA se přeskočily |
| 08 | Runbook existuje. Zkouška obnovy [51345005460](https://github.com/l-ra/wallet-sandbox/actions/runs/51345005460) doběhla. Předávací test na telefonu neproběhl |
| 09 | Přeskočená. XML TL, LoTL ani Trusted List Manager se nenasazují |

Varianta `sandbox` vkládá veřejný certifikát `Wallet Sandbox LoTE Signer` z `https://trust.sandbox.walletmap.eu/lote-signer.pem`. Název APK je `Wallet Sandbox`, `applicationId` je `eu.walletmap.sandbox`, `versionName` je `2026.12.1` a cílový telefon je fyzický Android podle [wallet/readme.md](../../wallet/readme.md). Ruční `android-apk.yaml` [51426389929](https://github.com/l-ra/wallet-sandbox/actions/runs/51426389929) na commitu `dd5aa296135b6f74e8826c2a9d2a9a5a708d3827` doběhlo úspěšně. Tehdejší artefakt [`wallet-sandbox-dd5aa296135b6f74e8826c2a9d2a9a5a708d3827`](https://github.com/l-ra/wallet-sandbox/actions/runs/51426389929/artifacts/17702943321) byl jeden zip se `sandbox/debug/app-sandbox-debug.apk` a `sandbox/release/app-sandbox-release.apk`. Další běhy mají nahrát každé APK zvlášť jako `app-sandbox-debug.apk` a `app-sandbox-release.apk`. Obě APK mají uvedené `applicationId`, `versionName` a název, vložený certifikát odpovídá živému `lote-signer.pem` a hosty jsou `*.sandbox.walletmap.eu`. Instalace na telefonu zatím neproběhla.

Podmínka dokončení jádra z [plánu](../plan.md) zatím splněná není: chybí PID na telefonu, registrace EUDIPLO a prezentace se zapnutou kontrolou registrací.

## Doložené běhy

- Android APK: [51426389929](https://github.com/l-ra/wallet-sandbox/actions/runs/51426389929)
- P12 registrátoru: [51410467311](https://github.com/l-ra/wallet-sandbox/actions/runs/51410467311)
- Publikace image registrátoru: [51537967712](https://github.com/l-ra/wallet-sandbox/actions/runs/51537967712)
- Etapa 05 po srovnání intended use: [51538385634](https://github.com/l-ra/wallet-sandbox/actions/runs/51538385634)
- Etapa 05 po P12: [51411356313](https://github.com/l-ra/wallet-sandbox/actions/runs/51411356313)
- Etapa 04: [51318937687](https://github.com/l-ra/wallet-sandbox/actions/runs/51318937687)
- PKI a LoTE: [51300842326](https://github.com/l-ra/wallet-sandbox/actions/runs/51300842326)
- Etapa 06: [51326427078](https://github.com/l-ra/wallet-sandbox/actions/runs/51326427078)
- Etapa 07: [51328154842](https://github.com/l-ra/wallet-sandbox/actions/runs/51328154842)
- Etapa 08: [51345005460](https://github.com/l-ra/wallet-sandbox/actions/runs/51345005460)
