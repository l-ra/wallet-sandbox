# 07 SD-JWT PID, životní cyklus a EAA

## Výsledek

Sandbox vydá a ověří oba formáty PID. Správce umí změnit evidované údaje a obsloužit opětovné vydání a stav dokladů. EUDIPLO vydá jeden vlastní testovací EAA po ověření PID.

Etapa 07 používá stejnou instanci EUDIPLO v namespace `edw-sbx` na `https://eudiplo.sandbox.walletmap.eu` a `https://eudiplo-api.sandbox.walletmap.eu`. Důvěra jádra zůstává na podepsaných LoTE. Etapa 09 je přeskočená.

## Stav této revize

Git obsahuje DCQL pro SD-JWT PID, popis životního cyklu, šablony vydání testovacího EAA, interní attribute provider a ruční workflow `.github/workflows/stage-07.yaml`. Workflow se spouští jen `workflow_dispatch` a bez `KUBECONFIG` cluster nemění. Před během musí existovat tenant `sandbox`, publikované LoTE, Secret `sandbox-pki` a registrace pro SD-JWT PID i EAA. Klíče `pubeaa-ca.key` a `pubeaa-ca.crt` se čtou z JSON Secretu. Chart EUDIPLO běží ve verzi 11.3.0 s povoleným voláním interního provideru. Konfigurace EAA má `vct` na kořeni; EUDIPLO 11.3.0 neznámé pole `config.vct` odmítne HTTP 400. Běh [51328154842](https://github.com/l-ra/wallet-sandbox/actions/runs/51328154842) nasadil `eaa-provider`, upgradoval EUDIPLO a založil `sandbox-membership`. SD-JWT, issuance i `eaa-membership` se přeskočily, protože chybí registrační JWT a přístupový klíč.

## Práce

- Realm už obsahuje scope `eu.europa.ec.eudi.pid_vc_sd_jwt`. PID Issuer `v0.11.3` má zapnuté `issuer.pid.sd_jwt_vc` a `vct` `urn:eudi:pid:1`. Chart nastavuje `ISSUER_PID_SD_JWT_VC_NOTUSEBEFORE=PT0S`, protože výchozí `PT20S` zapíše `nbf` a Wallet Core doklad při okamžitém ověření odmítne. Konfigurace `sdjwt-pid-name` žádá jen `given_name` a `family_name`. Důvěra jde přes `PIDProviders.jwt`.
- Životní cyklus je v [07-zivotni-cyklus.md](07-zivotni-cyklus.md): změna údajů a nové vydání, expirace, revokace, deaktivace účtu a místní reset peněženky jsou oddělené. Pokud připnutý PID Issuer neumí revokovat jeden doklad přes veřejné API, akceptace doloží expiraci a deaktivaci a mezeru zapíše.
- EUDIPLO vydává testovací EAA `urn:wallet-sandbox:eaa:membership:1`. Podpis jde přes external CA chain `eudiplo-attestation` z Pub-EAA CA v `sandbox-pki`, která už je v `PubEAAProviders.jwt`. Atestaci peněženky ověřuje `WalletProviders.jwt`. Podepsaná metadata používají přístupový klíč `eudiplo-access`.
- Interní provider `eaa-provider` z ověřeného PID zkopíruje jméno a příjmení. EUDIPLO ho volá na `http://eaa-provider:8080/claims`. Chart EUDIPLO proto nastavuje `OUTBOUND_URL_ALLOW_HTTP` a `OUTBOUND_URL_ALLOW_PRIVATE_NETWORK`. Provider nemá Ingress a hodnoty PID neloguje.
- APK varianta `sandbox` povoluje vydavatele `https://eudiplo-api.sandbox.walletmap.eu/issuers/sandbox`. Tok: předložení SD-JWT PID prezentací pid verification basic (`pid_verify_basic`, credential query `jwt_pid_basic`) přes OID4VP authorization server `pid-login`, odvození atributů claims webhookem `pid-claims`, vydání EAA, prezentace EAA konfigurací `eaa-membership`. Komplexní prezentace `pid_verificaion` se pro issuance nepoužívá, protože nefunguje; etapa 07 basic prezentaci seeduje ze `presentation-pid-verify-basic.json`, volí ji jako výchozí a `subjectBinding.credentialQueryId` dokladu váže na `jwt_pid_basic`.
- Konfigurace dokladu `sandbox-membership` vyžaduje key attestation: `config.keyAttestationsRequired` s `key_storage` i `user_authentication` na `iso_18045_high` (stejně jako PID Issuer) a `config.proofTypesSupported` `attestation` i `jwt`. EUDIPLO požadavek publikuje jako `key_attestations_required` pod oba proof typy v `proof_types_supported`. Bez něj metadata nesou oba typy bez požadavku a peněženka v ETSI profilu issuance lokálně odmítne (`No compatible proof type found`, log 2027-01-01); etapa 07 konzistenci obou polí kontroluje před srovnáním i po něm.
- Registrace musí pokrýt SD-JWT PID u vydavatele i verifieru a EAA u EUDIPLO. JWT patří do Secretu `eudiplo-rp-registration` pod klíči `registration-sdjwt.jwt`, `registration-issuer.jwt` a `registration-eaa.jwt`. Chybí-li, workflow příslušnou konfiguraci přeskočí.

## Akceptace

SD-JWT PID projde úplným tokem a změněný údaj se objeví po novém vydání. Expirace a podporovaná revokace mají doložený výsledek ve verifieru. Z ověřeného PID vznikne EAA, které lze uložit do peněženky a předložit. EUDIPLO 11.3.0 a `eaa-provider` na cíli běží. Akceptace čeká na registrace etapy 05, PID na telefonu a doplnění přeskočených konfigurací.

[PID Issuer v0.11.3](https://github.com/eu-digital-identity-wallet/eudi-srv-pid-issuer/tree/v0.11.3) · [EUDIPLO Wallet Attestation](https://github.com/EUDIPLO/eudiplo/blob/v11.3.0/apps/docs/docs/trust/attestation.md) · [EUDIPLO Attribute Provider](https://github.com/EUDIPLO/eudiplo/blob/v11.3.0/apps/docs/docs/issuance/attribute-provider.md)
