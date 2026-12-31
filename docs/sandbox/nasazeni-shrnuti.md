# Shrnutí skutečného nasazení sandboxu

Tento zápis popisuje skutečný stav sandboxu k 29. 12. 2026. Etapy 01 až 08 jsou nasazené, etapa 09 je přeskočená a důvěra zůstává na podepsaných LoTE podle ETSI TS 119 602. Verifier registrátoru i PID Issuer jsou registrované v registrátoru RP a peněženka jejich registrační certifikáty ověřuje. Operátorský PID je v peněžence na fyzickém telefonu v obou formátech (mdoc i SD-JWT), vedle něj mDL a learning credential. Veřejná rozhraní se ověřila přímými HTTPS requesty na hostname `*.sandbox.walletmap.eu` 29. 12. 2026. Tajné hodnoty se nevypisují.

Opakovatelný postup nasazení je v [runbooku](08-runbook.md). Připnuté verze jsou v [docs/versions.md](../versions.md). Provozní služby běží v namespace `edw-sbx`, izolovaná zkouška obnovy doběhla do `edw-sbx-restore` bez veřejného Ingress.

## Co se od 25. 12. 2026 změnilo

- Vzniklo UI registrátoru RP (varianta B s backendem a zápisem do Kubernetes Secretů) s průvodcem registrací, šablonami EUDIPLO, PID Issuer a RP Verifier a hub-kompatibilním shimem pro přímou registraci EUDIPLO. Přihlášení operátorským mdoc PID funguje.
- Přístupové certifikáty vydává lehká access-ca pod bootstrap WRPAC CA (issue #162): registrátor i hub shim jsou na ni přepnutí a ověření testovacím certifikátem s revokací. LoTE `WRPACProviders` (sekvence 10) má dvě entity: bootstrap WRPAC CA a access-ca; EJBCA CA byla odebrána po přeregistraci verifieru a PID Issueru. Pozor na cache LoTE v peněžence, po změně důvěry může být potřeba ji vyčistit.
- Verifier registrátoru je registrovaný standardní cestou: přístupový certifikát vydala EJBCA, WRPRC podepsal registrátor, etapa 05 verifier přepnula a přihlášení do registrátoru po vyčištění cache peněženky prošlo (27. 12. 2026).
- PID Issuer je registrovaný stejně (intended use `pid-issuer-1`), etapa 04 ho přepnula na registrovaný certifikát a WRPRC a opakované vydání PID prošlo i s verifikací registračního certifikátu v peněžence (28. 12. 2026). mDL a learning credential WRPRC nepokrývá, u nich peněženka hlásí, že ověření vydavatele neproběhlo.
- Rozcestník má záložky Rozcestník, Architektura, Certifikáty, LoTE, Strom PKI a Wallet lifecycle a kartu access-ca. Snapshot PKI má 23 certifikátů včetně access-ca a registrovaných přístupových certifikátů, bez EJBCA certifikátů.
- Swagger Wallet Provideru je opravený, `/swagger/openapi.json` vrací 200. Chart má `imagePullPolicy: Always`, aby se sandboxové opravy image se stejným tagem po restartu skutečně stáhly.
- Vznikl MCP server k EUDIPLO: všech 180 management operací jako nástroje s anglickými popisy, včetně zápisových a mazacích, s OAuth 2.1 pro připojení do cloudového ChatGPT a statickým bearer tokenem jako zálohou.

## Veřejné služby

| Komponenta | Nasazení | Veřejná adresa | Živý výsledek 29. 12. 2026 | Co ještě chybí |
| --- | --- | --- | --- | --- |
| EUDIPLO UI | Release `default`, image `11.3.0`, hub shim nastavený přes `EUDI_HUB_API_URL` | `https://eudiplo.sandbox.walletmap.eu` | `/health` 200 | Přímá registrace přes hub shim a registrovaná prezentace PID |
| EUDIPLO API | Stejný release, tenant `sandbox` | `https://eudiplo-api.sandbox.walletmap.eu` | `/health` 200 | Registrační certifikáty EUDIPLO |
| EUDIPLO MCP | Image `0.2.0`, 180 nástrojů, OAuth 2.1 i statický bearer token | `https://eudiplo-mcp.sandbox.walletmap.eu/mcp` | `/health` 200 s 180 nástroji, protected resource metadata 200 | Oprava ověření `redirect_uri` v authorize |
| Keycloak | Realm `pid-issuer-realm`, osoby `sandbox-operator` a `sandbox-tester` | `https://idp.sandbox.walletmap.eu` | OIDC metadata realmu 200 | Vydání PID testerovi a ověření deaktivace účtu |
| PID Issuer | `v0.11.3`, registrovaný přístupový certifikát z access-ca a WRPRC registrátoru | `https://pid.sandbox.walletmap.eu` | Metadata issueru 200, vydání PID ověřené v peněžence | — |
| Wallet Provider | `v0.2.2`, sandboxový rebuild, `imagePullPolicy: Always` | `https://wallet-provider.sandbox.walletmap.eu` | `/swagger/openapi.json` 200 | — |
| Status List | `0.10.0`, veřejné jen čtecí cesty, země `CZ`/`WS`/`RC` | `https://status.sandbox.walletmap.eu` | Kořen 404, čtecí cesty odpovídají, země `RC` podepsaná WRPRC Status listem pod WRPRC Status CA | — |
| LoTE / trust | Podepsané seznamy na PVC, `WRPACProviders` sekvence 10 se dvěma entitami (bootstrap, access-ca) | `https://trust.sandbox.walletmap.eu` | Seznamy 200 | Načtení důvěry v EUDIPLO při prezentaci |
| Registrátor RP | `v0.2.2` sandboxově patchovaný, intended use přihlášení `rp-verifier-1` | `https://rp-registry.sandbox.walletmap.eu` | `/wrp` i `/authentication` 200, registrace verifieru a PID Issueru v seznamu | Registrace EUDIPLO |
| Verifier registrátoru | `v0.12.3`, registrované certifikáty | `https://rp-verifier.sandbox.walletmap.eu` | `/actuator/health` 200, přihlášení PID ověřené | — |
| UI registrátoru RP | Image `0.3.20`, průvodce, hub shim pod `/hub` vydává přes access-ca | `https://registrator.sandbox.walletmap.eu` | `/health` 200 | Živý test přímé registrace EUDIPLO |
| Rozcestník | Image `0.4.12`, záložky včetně Wallet lifecycle, karty access-ca, odkazů na stažení debug a release APK aktuální i předchozích verzí a interaktivního diagramu komunikace v Architektuře | `https://rozcestnik.sandbox.walletmap.eu` | `/` 200, snapshot 23 certifikátů | — |
| Access CA | Image `0.1.1` bez AIA caIssuers ve vydávaných certifikátech, podřízená CA pod bootstrap WRPAC CA, evidence SQLite na PVC | `https://access-ca.sandbox.walletmap.eu` | `/health` ok verze 0.1.1, veřejné CRL, `/v1` zvenku 404, testovací certifikát bez AIA vydán a revokován | Nový přístupový certifikát EUDIPLO Luem a retry issuance EAA membership |

## Interní služby

Tyto služby nemají veřejný Ingress. Ready stav doložily příslušné workflow.

| Komponenta | Nasazení | Poslední doložený stav | Co ještě chybí |
| --- | --- | --- | --- |
| PKI | OpenSSL bootstrap v Secretu `sandbox-pki` | LoTE publikované, bootstrap CA zůstávají pro wallet a PID issuer | — |
| Trust Validator | `v0.2.1-alpha`, všechny LoTE kontexty včetně PID a WRPAC/WRPRC | Atestace peněženky prochází při vydání PID | Odmítnutí atestace jiného podepisovatele |
| EJBCA | Odstraněná (issue #162); chart, workflow, deployment i entita v LoTE pryč | Zbylé Secrets, PVC a MariaDB databáze k úklidu | Úklid zbytků |
| TSA | `sandbox-tsa:0.1.0` | RC signer ji volá interně | — |
| RC signer | commit `c0ab35cd21b59fe93567ed450e4582eb0918ed40` | WRPRC vydávané registrátorem procházejí ověřením v peněžence | — |
| eaa-provider | interní attribute provider | Etapa 07 Ready | Vydání a prezentace EAA |

## Registrace a důvěra

Konsolidace PKI podle rozhodnutí z 26. 12. 2026 a issue #162 z 29. 12. 2026: wallet issuer a PID issuer zůstávají pod bootstrap CA, přístupové certifikáty vydává access-ca přes registrátor a hub shim a registrační certifikáty jsou podepsané JWT tokeny registrátoru. Verifier i PID Issuer mají přístupové certifikáty z access-ca a EJBCA CA je odebraná z LoTE i rozcestniku.

Přihlášení do registrátoru vyžaduje mdoc PID z peněženky, jiná autentizace registrátor nemá. Klíče registrace verifieru jsou v Secretu `eudiplo-rp-registration` (výchozí cíl UI), etapa 05 je odtud přebírá záložní cestou. Klíče PID Issueru jsou v Secretu `pid-issuer-registration`.

Přímá registrace EUDIPLO přes hub shim zatím dokončená není. První pokus skončil na špatném Organization ID, správné je `3f6b8f2e-7a1c-4d5e-9b0a-1c2d3e4f5a6b`, token operátora přitom prošel. Certifikát ze shimu od přepnutí na access-ca nese `organizationIdentifier=EORCZ-CZ-SANDBOX-001` podle registrace; živá registrace EUDIPLO to ještě nepotvrdila.

## MCP server k EUDIPLO

MCP server na `https://eudiplo-mcp.sandbox.walletmap.eu/mcp` zpřístupňuje všech 180 management operací EUDIPLO 11.3.0 jako nástroje s anglickými popisy, vstupními schématy, příklady a anotacemi read-only/destructive/idempotent. Zápisové i mazací operace jsou zahrnuté. Připojení je přes OAuth 2.1 (protected resource metadata, discovery, dynamic client registration, authorization code s PKCE S256 a resource indicator) například do cloudového ChatGPT, nebo statickým bearer tokenem ze Secretu `eudiplo-mcp-auth`. Vůči EUDIPLO se server hlásí OAuth2 klientem tenantu `sandbox`.

Známá díra verze 0.2.0: authorize endpoint neověřuje `client_id` a `redirect_uri` proti registru klientů, takže schvalovat se má jen flow spuštěné z nastavení konektoru, ne z poslaného odkazu. Oprava se připravuje jako větev a PR. Další omezení: jeden scope pro všechny nástroje, registrace klientů jen v paměti, bez per-token revokace, OpenAPI snapshot je potřeba obnovit při upgradu EUDIPLO.

## Etapy a zbývající práce

| Etapa | Skutečný stav |
| --- | --- |
| 01 | EUDIPLO čistě nasazené a upgradované na 11.3.0 |
| 02 | Charty, databáze a APK buildy existují, APK na fyzickém telefonu aktualizované několikrát |
| 03 | PKI a podepsané LoTE publikované, EJBCA CA přidané do `WRPACProviders` |
| 04 | Keycloak, PID Issuer, Wallet Provider, Status List a Trust Validator běží. Operátorský PID vydaný v obou formátech, PID Issuer registrovaný. Zbývá tester a deaktivace účtu |
| 05 | Registrátor, verifier, access-ca, RC signer a TSA běží. Verifier registrovaný a přihlášení ověřené |
| 06 | Čeká na registraci EUDIPLO přes hub shim |
| 07 | EUDIPLO 11.3.0 a `eaa-provider` na cíli. EAA issuance, prezentace a životní cyklus zbývají |
| 08 | Runbook a zkouška obnovy hotové. Celý předávací scénář zbývá |
| 09 | Přeskočená. XML TL, LoTL ani Trusted List Manager se nenasazují |

Podmínka dokončení jádra z [plánu](../plan.md) zatím splněná není: chybí registrace EUDIPLO a registrovaná prezentace PID. Dále zbývá životní cyklus credentialů a EAA, tester a deaktivace účtu a rozhodnutí o měsíční kontrole platnosti certifikátů a LoTE. Nejbližší veřejná expirace certifikátů je 26. 3. 2029, LoTE seznamy mají nextUpdate 22. 5. 2027.
