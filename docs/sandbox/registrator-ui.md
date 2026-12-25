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
image `ghcr.io/l-ra/wallet-sandbox/rp-registrar-ui:0.1.0` z
`images/rp-registrar-ui/` (základ `python:3.15.3-alpine3.25`, jediná
závislost `segno==1.6.6` pro QR kód, stejně jako upstream registrátor).

Backend je Python jen se standardní knihovnou. Volá veřejné API registrátoru
`https://rp-registry.sandbox.walletmap.eu` a Kubernetes API v clusteru.

Tok:

1. Bez přihlášení UI ukazuje veřejné registrace z `GET /wrp` (dekódovaný
   payload podepsaného seznamu; podpis UI neověřuje).
2. Přihlášení: backend zavolá `GET /authentication`, prohlížeči dá QR kód a
   deep link `eudi-openid4vp://`, operátor předloží mdoc PID. Backend pak
   přes `/pid_authorization` a `/getpidoid4vp` získá `hash_pid`.
3. `hash_pid` drží jen backend v paměti session (30 minut). Prohlížeč má
   HttpOnly, Secure, SameSite=Strict cookie a CSRF token; `hash_pid` se
   nedostane do prohlížeče, URL ani logů. Loguje se jen metoda a cesta bez
   query stringu.
4. Po přihlášení jde prohlížet entity registrátoru (`list_full_info` a
   seznamy jednotlivých entit přes allowlist proxy; `hash_pid` doplňuje
   backend, klient ho poslat nemůže).
5. Průvodce registrací se šablonami EUDIPLO (RP, PID mdoc jen `given_name`
   a `family_name`, intended use `1`) a PID Issuer (entitlement
   PID_Provider, poskytovaná atestace PID) vytvoří chybějící entity
   (law, legal person, identifier, legal entity, policy, provider,
   credential, intended use, supervisory authority, wallet RP) a existující
   znovu použije, takže pokračování po chybě nevytváří duplicity.
   Hodnoty šablony jdou v UI upravit; výchozí identifikátor a kontakty jsou
   sandboxové zástupné hodnoty.
6. Certifikáty: backend zavolá `/wallet_rp/certificate` (WRPAC jako
   PKCS#12) a `/intended_use/certificate` (WRPRC; registrátor vrací
   base64url kompaktního JWT, backend dekóduje) a zapíše klíče
   `access.p12`, `access.p12.password` a zvolený `registration*.jwt` do
   Secretu `eudiplo-rp-registration`. Heslo PKCS#12 buď zadá operátor
   (aspoň 12 znaků), nebo ho backend vygeneruje a uloží jen do Secretu.
   UI vidí jen názvy zapsaných klíčů a veřejné údaje certifikátu.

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
