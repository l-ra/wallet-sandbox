# UI registrátoru RP

Zadání: issue #93, navazuje na etapu 05 (issue #5). Rozhodnutí Lu
2026-12-25: varianta B, tedy vlastní UI s backendem a zápisem výstupů
registrace do Kubernetes Secretu.

## Proč

Registrátor `v0.2.2` má jen úvodní stránku, `/guide` a Swagger. Registrace
PID Issueru a EUDIPLO by jinak znamenala čtrnáct ručních volání API a ruční
přenos PKCS#12, hesla a registračního JWT do Secretu
`eudiplo-rp-registration`.

## Architektura

Nová služba `rp-registrar-ui` v namespace `edw-sbx`, veřejný host
`registrator.sandbox.walletmap.eu`, Helm chart podle vzoru `rozcestnik`,
image `ghcr.io/l-ra/wallet-sandbox/rp-registrar-ui:0.3.3` z
`images/rp-registrar-ui/` (základ `python:3.15.3-alpine3.25`, jediná
závislost `segno==1.6.6` pro QR kód, stejně jako upstream registrátor,
plus `openssl` pro parsování certifikátů hub shimu).

Backend je Python jen se standardní knihovnou. Volá veřejné API registrátoru
`https://rp-registry.sandbox.walletmap.eu` a Kubernetes API v clusteru.

Tok:

1. Bez přihlášení UI ukazuje veřejné registrace z `GET /wrp` (dekódovaný
   payload podepsaného seznamu; podpis UI neověřuje).
2. Přihlášení: backend zavolá `GET /authentication`, prohlížeči dá QR kód a
   deep link `eudi-openid4vp://`, operátor předloží mdoc PID. Backend pak
   přes `/pid_authorization` a `/getpidoid4vp` získá `hash_pid`.
3. `hash_pid` drží backend v paměti session (30 minut). Prohlížeč má
   HttpOnly, Secure, SameSite=Strict cookie a CSRF token; `hash_pid` se
   nedostane do URL ani logů a prohlížeči ho backend vydá jen na vědomou
   akci operátora jako token pro hub shim (viz níže). Loguje se jen metoda
   a cesta bez query stringu.
4. Po přihlášení jde prohlížet entity registrátoru (`list_full_info` a
   seznamy jednotlivých entit přes allowlist proxy; `hash_pid` doplňuje
   backend, klient ho poslat nemůže).
5. Průvodce registrací se šablonami EUDIPLO (RP, PID mdoc jen `given_name`
   a `family_name`, intended use `eudiplo-1`), PID Issuer (entitlement
   PID_Provider, poskytovaná atestace PID, intended use
   `pid-issuer-1`) a RP Verifier (verifier
   registrátoru, PID mdoc pět atributů přihlášení, intended use
   `rp-verifier-1`, supportURI verifieru; postup
   [registrace-verifieru.md](registrace-verifieru.md)) vytvoří chybějící entity
   (law, legal person, identifier, legal entity, policy, provider,
   credential, intended use, supervisory authority, wallet RP) a existující
   znovu použije, takže pokračování po chybě nevytváří duplicity.
   Existující entity se hledají přesnou shodou hodnoty (u intended use
   přesnou shodou `intendedUseIdentifier`), nikdy podřetězcově; jinak
   by průvodce mohl znovu použít intended use cizí registrace.
   Hodnoty šablony jdou v UI upravit; výchozí identifikátor a kontakty jsou
   sandboxové zástupné hodnoty.
6. Certifikáty: backend zavolá `/wallet_rp/certificate` (WRPAC jako
   PKCS#12) a `/intended_use/certificate` (WRPRC; registrátor vrací
   base64url kompaktního JWT, backend dekóduje) a zapíše klíče
   `access.p12`, `access.p12.password` a zvolený `registration*.jwt` do
   zvoleného Secretu z allowlistu `eudiplo-rp-registration` a
   `rp-verifier-registration` (RBAC ServiceAccountu je omezené na tyto
   dva Secrety); u verifieru navíc klíč `intended-use-id` s
   identifikátorem intended use pro konfiguraci verifieru v etapě 05.
   Heslo PKCS#12 buď zadá operátor
   (aspoň 12 znaků), nebo ho backend vygeneruje a uloží jen do Secretu.
   UI vidí jen názvy zapsaných klíčů a veřejné údaje certifikátu.
   Před vydáním backend ověří, že `wrp_id` a `intended_use_id` patří
   registraci cílového Secretu (trade name, host supportURI a
   identifikátor intended use podle šablony, vazba intended use na
   registraci); neshodu odmítne chybou a nic nevydá ani nezapíše.
   Přístupový certifikát totiž nese CN ze trade name a SAN ze
   supportURI záznamu, takže certifikát cizí registrace v Secretu
   by etapa přepnutí odmítla. Změna šablony v UI maže ID certifikátů
   předchozí registrace. Průvodce při hledání registrace bere
   přednostně záznam, jehož supportURI nese host šablony; záznam
   s cizím supportURI, ale navázaným intended use šablony, opraví
   přes sandboxový endpoint registrátoru
   `/wallet_rp/update_support_uri` (upstream update supportURI
   neumí), záznam bez vazby na intended use šablony nepřepisuje.
   ID záznamů registrátoru se čte podle entity (`wrp_id` u
   wallet_rp, `provider_id` u providera a obdobně ostatní), nikdy
   jako první klíč končící `_id`: Flask jsonify řadí klíče
   abecedně, takže záznam wallet_rp nese sdílený `provider_id`
   před `wrp_id` a průvodce jinak vrací cizí ID.

## Hub shim pro EUDIPLO (issue #101, varianta A)

EUDIPLO 11.3.0 umí přímo registrovat jen proti německému EUDI Hubu, ale
adresa hubu je konfigurovatelná (`EUDI_HUB_API_URL`). Backend proto pod
cestou `/hub` emuluje Organization API hubu a překládá ho na registrátor;
chart EUDIPLO nastavuje
`EUDI_HUB_API_URL=https://registrator.sandbox.walletmap.eu/hub`.
Outbound URL policy EUDIPLO veřejnou HTTPS adresu pouští (a v sandboxu je
navíc povolená privátní síť).

Tok: operátor se přihlásí PID v UI registrátoru, tlačítkem si zobrazí
token (je to jeho `hash_pid`, bearer tajemství) a vloží ho do EUDIPLO jako
token portálu hubu. Shim token ověří voláním registrátoru
(`POST /legal_entity/list`), nikdy ho neloguje ani nevrací. EUDIPLO pak
volá `GET /hub/v1/me` (jedna organizace Wallet Sandbox, pevné UUID, protože
DTO EUDIPLO UUID vyžaduje), detail organizace, credential requests,
credential issuances, registration certificates a access certificates.
Prostředí `sandbox` i `live` shim přijímá stejně.

Překlad:

- Credential request vytvoří registraci v registrátoru stejným průvodcem
  jako UI, ale s credentials, purpose a privacy policy z requestu EUDIPLO
  (claims cesty se spojí tečkou, například
  `eu.europa.ec.eudi.pid.1.given_name`) a s vlastním
  `intendedUseIdentifier` `hub-<id>`. Seznam credential requests shim drží
  v paměti, aby EUDIPLO našlo shodný request a znovu ho použilo.
  Průvodce nové intended use naváže na existující registraci přes
  `/wallet_rp/update_intended_use`; bez vazby registrátor
  `/intended_use/certificate` odmítá HTTP 400 ("doesn't have a Wallet
  Relying Party associated", živě 2026-12-30 u intended use 7 a
  registrace EUDIPLO `wrp_id` 3, shim tehdy důvod zahazoval).
- Registration certificate pro credential request (i credential issuance,
  best-effort přes šablonu PID Issueru) shim získá z registrátoru
  (`/intended_use/certificate`) a JWT drží v paměti pro stažení.
- Access certificate: registrátor CSR neumí, takže shim CSR z EUDIPLO
  podepíše přes interní access-ca (issue #162) na
  `POST http://access-ca:8080/v1/certificates` s bearer tokenem ze
  Secretu `access-ca-auth` (chart ho předává jako `ACCESS_CA_TOKEN`;
  bez něj endpoint vrací 501). CSR z EUDIPLO má subject jen
  `CN=<keyId>`, shim proto posílá parametry entity podle registrace:
  `CN=EUDIPLO sandbox`, `O=Wallet Sandbox`, `C=CZ` a
  `organizationIdentifier=EORCZ-CZ-SANDBOX-001`, aby DN sedělo s `sub`
  WRPRC, a SAN DNS i URI hostu `eudiplo.sandbox.walletmap.eu`, aby
  seděl `client_id` `x509_san_dns`. Vydavatel je podřízená
  `Wallet Sandbox Access CA` pod bootstrap WRPAC CA.
- Prázdné claims v credential issuance i credential requestu (EUDIPLO
  je u vydávání posílá, když doklad nemá definované claims) shim doplní
  z konfigurace dokladu v EUDIPLO: read-only klientem
  `registrar-shim-readonly` jen s rolí `issuance:read` stáhne
  `GET /api/issuer/credentials` z `https://eudiplo-api.sandbox.walletmap.eu`
  a claims vezme z `fields[].path` konfigurace shodné formátem a typem
  (`dc+sd-jwt` přes `vct`, `mso_mdoc` přes `config.docType`). Token
  client_credentials se cachuje do expirace; token ani secret se
  nelogují. Když credentials chybí, EUDIPLO je nedostupné nebo typ
  v konfiguracích není, shim zaloguje důvod bez secretů a použije
  dosavadní zástupný claim, aby WRPRC kryl aspoň typ dokladu.
  Klienta i jeho Kubernetes Secret `rp-registrar-ui-eudiplo` (klíče
  `CLIENT_ID`, `CLIENT_SECRET`) idempotentně zajišťuje provisioning
  `scripts/ci-rp-registrar-ui-eudiplo-client.py` v `helm-install.yaml`
  před helm upgradem chartu (jen namespace `edw-sbx`): přes tenant
  admina ze Secretu `eudiplo-sandbox-tenant` klienta vytvoří, při
  chybějícím Secretu rotuje jeho secret a ověří, že čtení konfigurací
  prochází a zápis vrací 403. Tenant admin do podu UI nepatří; chart
  předává jen read-only credentials (`hubShim.eudiploApiUrl`,
  `hubShim.eudiploClientSecret`, obojí optional).
- Chyby jsou problem JSON s `detail`, jak klient EUDIPLO čeká; chyba
  registrátoru se do `detail` i logu propíše včetně její zprávy a HTTP
  stavu, bez tokenu. Revokace
  přístupového certifikátu jde přes access-ca podle sériového čísla;
  revokace registračních certifikátů vrací 501, registrátor ji neumí.
  EUDIPLO revokaci volá jen best-effort při neuložení certifikátu.

Omezení: stav shimu (mapování credential requestů na intended uses,
seznamy, vydané certifikáty) je jen v paměti procesu. Restart ho ztrácí;
stažení certifikátů v EUDIPLO probíhá hned po vytvoření a credential
request se po restartu založí znovu, takže to pro sandbox stačí.
Předpokladem důvěry peněženky je access-ca v LoTE `WRPACProviders`
(krok 5 issue #162); bez něj peněženka přístupový certifikát odmítne,
i když registrace přes shim projde.

## Oprávnění a rizika

ServiceAccount `rp-registrar-ui` má Role jen na Secret
`eudiplo-rp-registration` v `edw-sbx` (get, create, update, patch,
`resourceNames`). Jiné Secrety ani objekty číst ani měnit nemůže. Zápis jde
vypnout hodnotou `secretWrite.enabled=false`.

Stránka je veřejná jako ostatní sandbox hosty, ale bez operátorského PID
z ní nejde nic registrovat ani zapisovat. Hlavní rizika: krádež session
cookie (mitigace HttpOnly, SameSite, krátká platnost, CSRF token) a chyba
backendu při zápisu Secretu (mitigace úzké RBAC a allowlist klíčů
`registration.jwt`, `registration-sdjwt.jwt`, `registration-issuer.jwt`,
`registration-eaa.jwt`). CSP povoluje jen vlastní origin.

## Nasazení a akceptace

Nasazení jen přes GitHub Actions po merge PR: `ghcr-publish.yaml` s image
`rp-registrar-ui`, pak `helm-install.yaml` s chartem `rp-registrar-ui`,
release `rp-registrar-ui`, namespace `edw-sbx`. Workflow po instalaci čeká
na rollout a ověří veřejné HTTPS `/health` a úvodní stránku. Databázový
bootstrap se pro tento chart nespouští, služba databázi nemá.

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh rp-registrar-ui rp-registrar-ui edw-sbx
python3 scripts/test-rp-registrar-ui.py
```

Akceptace na cíli až po nasazení: přihlášení operátorským mdoc PID,
registrace EUDIPLO a PID Issueru průvodcem, zápis Secretu, kontrola klíčů
v UI bez hodnot a následná etapa 06. Do nasazení se cíl z této revize
nemění a registrace se neprovádí.

## Dashboard databáze

Po přihlášení PID je v UI sekce Databáze: read-only prohlížečka
registrační databáze. Karty ukazují počty entit, tabulka registrací
trade name, supportURI, intended uses a entitlements, detail registrace
hlavičku, intended uses a veřejný záznam z `/wrp`. Prohlížečka entit
nabízí typy s počty, tabulku záznamů, detail klíč–hodnota, klikací
vazby přes `*_id` a vyhledávání. Backend endpoint `POST /api/dashboard`
jen čte list endpointy registrátoru s `hash_pid` ze session a veřejné
`/wrp`; nic nezapisuje a `hash_pid` neopouští backend.
