# Lehká CA pro přístupové certifikáty (access-ca)

Rozhodnutí Lu z 2026-12-29 (issue #162): EJBCA je pro lehký sandbox těžká
komponenta a má být úplně odstraněna. Přístupové certifikáty (WRPAC)
vydává vlastní služba `access-ca` (Python + `cryptography`), podřízená CA
pod bootstrap `Wallet Sandbox WRPAC CA`. Tahle stránka popisuje službu a její napojení podle plánu z issue #162:
krok 1 služba, krok 3 registrátor, krok 4 hub shim, krok 5 LoTE
přes access-ca a rozcestník, krok 6 odstranění EJBCA.

## Proč vlastní služba

- EJBCA CE nepodporuje `organizationIdentifier` (OID 2.5.4.97) jako DN
  pole end-entity profilu; registrátor to obcházel DN override z vlastního
  CSR a hub shim předával CSR od EUDIPLO jen s CN, takže vydaný certifikát
  `organizationIdentifier` neměl a EUDIPLO odmítalo uložit WRPRC
  s identitou `EORCZ-CZ-SANDBOX-001`.
- Vlastní služba má plnou kontrolu nad DN, SAN, EKU i CDP a DN doplní
  podle registrace, ne podle toho, co nese CSR.

## CA a klíč

- Podřízená CA `C=CZ, O=Wallet Sandbox, CN=Wallet Sandbox Access CA`,
  EC P-256, `basicConstraints CA:TRUE pathlen:0`, `keyUsage keyCertSign,
  cRLSign`, platnost 5 let, nejdéle však do dne před koncem platnosti
  bootstrap WRPAC CA.
- Materiál zakládá workflow `helm-install.yaml` krokem
  `scripts/ci-access-ca.py prepare`: přečte Secret `sandbox-pki`
  (`wrpac-ca.key`, `wrpac-ca.crt`, `root.crt`), podepíše novou CA a zapíše
  Secret `access-ca` (`ca.key`, `ca.crt`, `chain.pem` s WRPAC CA a kořenem)
  a Secret `access-ca-auth` (`token`). Existující Secrety se znovu použijí
  a nikdy nepřepíší novým klíčem, takže opakované nasazení je bezpečné.
  Klíč CA existuje jen v Secretu a v paměti podu; do Gitu, logů ani
  dokumentace nepatří. Workflow vypisuje jen subject, platnost a SHA256
  otisk veřejného certifikátu CA.
- Pod čte Secret jako soubory jen pro čtení (`defaultMode 0400`), běží
  jako neprivilegovaný uživatel s read-only root filesystemem.

## Evidence vydaných certifikátů

Evidence je SQLite soubor na PVC `access-ca-data` (1 Gi, `local-path`),
ne PostgreSQL. Důvod: služba běží v jedné replice (strategie `Recreate`
kvůli RWO PVC), evidence je malá (řádově desítky certifikátů), SQLite je
transakční a přežije restart podu bez aplikační databáze, bootstrap účtu
a dalších Secretů s hesly. Tabulka `certificates` drží sériové číslo,
subject, SAN, PEM certifikátu, platnost, stav a revokaci; tabulka `meta`
drží číslo CRL. Kdyby někdy bylo potřeba víc replik, evidence se přesune
do PostgreSQL a API se nemění.

## API

Interní adresa v clusteru: `http://access-ca:8080` (Service v namespace
`edw-sbx`). Veřejně přes `https://access-ca.sandbox.walletmap.eu` jde
jen health, certifikát CA a CRL; ingress cesty `/v1/...` ven nepouští,
veřejný dotaz na ně vrací 404. Vydávání, evidence a revokace vyžadují
hlavičku `Authorization: Bearer <token>` s tokenem ze Secretu
`access-ca-auth`; volající (registrátor, hub shim) si token přečtou
z téhož Secretu. Chyby mají tvar `application/problem+json`
(`title`, `detail`, `status`).

### Veřejné endpointy

| Metoda a cesta | Odpověď |
| --- | --- |
| `GET /health` | JSON: stav, verze, subject a platnost CA, URL a číslo CRL, počty platných a revokovaných certifikátů |
| `GET /ca.crt` | PEM certifikátu podřízené CA |
| `GET /chain.pem` | PEM řetězec: access-ca, WRPAC CA, kořen |
| `GET /crl/access-ca.crl` | CRL v DER (`application/pkix-crl`) |
| `GET /crl/access-ca.pem` | CRL v PEM |

### Vydání certifikátu

`POST /v1/certificates` (bearer token), tělo JSON. Klíč entity přijde
jedním ze tří způsobů:

- `csr_pem`: PEM CSR (PKCS#10). Podpis CSR se ověří. DN z CSR se použije
  jen tehdy, když požadavek nenese `subject`; parametry entity mají vždy
  přednost, takže CSR jen s CN (jako z EUDIPLO) dostane plné DN podle
  registrace.
- `public_key_pem`: PEM veřejný klíč (SPKI) a parametry entity.
- `generate_key: true`: klíč EC P-256 vygeneruje CA a vrátí
  `private_key_pem` v odpovědi. Preferujte CSR; soukromý klíč pak
  neopouští volajícího.

Povinné parametry:

```json
{
  "csr_pem": "-----BEGIN CERTIFICATE REQUEST-----\n...",
  "subject": {
    "common_name": "EUDIPLO sandbox",
    "organization": "Wallet Sandbox",
    "country": "CZ",
    "organization_identifier": "EORCZ-CZ-SANDBOX-001"
  },
  "san_dns": ["eudiplo.sandbox.walletmap.eu"],
  "san_uri": ["https://eudiplo.sandbox.walletmap.eu/"],
  "validity_days": 365
}
```

`subject` smí navíc nést `organizational_unit`, `locality`, `state`,
`serial_number` (DN `serialNumber`), `given_name` a `surname`.
`organization_identifier` je povinné a zapisuje se jako OID 2.5.4.97;
bez něj, bez CN, O nebo C a bez obou SAN seznamů CA certifikát nevydá
(HTTP 400). `validity_days` je 1–825, výchozí 365, platnost se ořízne
koncem platnosti CA.

Vydaný certifikát nese: plné DN včetně `organizationIdentifier`, SAN DNS
i URI, `basicConstraints CA:FALSE`, `keyUsage digitalSignature`,
`extendedKeyUsage clientAuth`, SKI, AKI a CDP na
`https://access-ca.sandbox.walletmap.eu/crl/access-ca.crl`.
AuthorityInformationAccess (caIssuers) od verze 0.1.1 nenese záměrně:
EUDIPLO přes AIA stáhlo CA a připojilo ji do `x5c` podepsaných metadat
(list + Access CA), což peněženka v sandboxu při issuance EAA membership
odmítala obecnou chybou. Přijímá leaf-only `x5c`, kde je Access CA
důvěryhodnou kotvou z LoTE, stejně jako u verifieru a PID Issueru.
Certifikát CA zůstává veřejně na `/ca.crt`. Sériové číslo je náhodných
127 bitů.

Odpověď `201`:

```json
{
  "serial_number": "1A2B... (hex)",
  "certificate_pem": "-----BEGIN CERTIFICATE-----\n...",
  "certificate_der_b64": "...",
  "chain_pem": "access-ca + WRPAC CA + kořen v PEM",
  "ca_certificate_pem": "...",
  "subject": "CN=...,organizationIdentifier=...,O=...,C=CZ",
  "issuer": "CN=Wallet Sandbox Access CA,O=Wallet Sandbox,C=CZ",
  "san_dns": ["..."],
  "san_uri": ["..."],
  "not_before": "2026-12-29T20:00:00Z",
  "not_after": "2027-12-29T20:00:00Z",
  "status": "valid",
  "crl_url": "https://access-ca.sandbox.walletmap.eu/crl/access-ca.crl"
}
```

### Evidence a revokace

| Metoda a cesta | Popis |
| --- | --- |
| `GET /v1/certificates?status=valid\|revoked&limit=100` | Seznam z evidence, nejnovější první |
| `GET /v1/certificates/{serial}` | Detail včetně `certificate_pem`; serial je hex z odpovědi vydání |
| `POST /v1/certificates/{serial}/revoke` | Tělo `{"reason": "cessation_of_operation"}`; důvod smí chybět (`unspecified`) |

Důvody revokace: `unspecified`, `key_compromise`, `ca_compromise`,
`affiliation_changed`, `superseded`, `cessation_of_operation`,
`certificate_hold`, `privilege_withdrawn`. Opakovaná revokace je
idempotentní a vrací `already_revoked: true`. Odpověď revokace nese stav,
čas, důvod a nové `crl_number`.

CRL se generuje při každém dotazu z evidence, takže revokace je v něm
vidět okamžitě. Číslo CRL roste s každou revokací a přežije restart
(tabulka `meta`). `nextUpdate` je 7 dní; prošlé certifikáty se z CRL
vynechávají.

## Nasazení a ověření

- Image `ghcr.io/l-ra/wallet-sandbox/access-ca:0.1.1` z `images/access-ca/`
  (Python 3.15.3 Alpine, `cryptography==51.0.1`) publikuje workflow
  `ghcr-publish.yaml` s `image=access-ca` pro `linux/amd64` i `linux/arm64`.
- Chart `access-ca/` (release `access-ca`, namespace `edw-sbx`) instaluje
  workflow `helm-install.yaml` s `chart=access-ca`: nejdřív
  `ci-access-ca.py prepare` založí Secrety, pak Helm, pak
  `ci-access-ca.py verify`.
- Ověření ve workflow: rollout, veřejné health, CA a CRL (vydavatel
  i podpis), veřejné `/v1/certificates` musí vracet 404 a interní test
  uvnitř podu: bez tokenu 401, vydání z CSR jen s CN a parametry entity,
  kontroly DN včetně `organizationIdentifier`, SAN, EKU, CDP a absence
  AIA, podpis CA,
  revokace a sériové číslo ve veřejném CRL. Testovací certifikát
  (`EORCZ-CZ-SANDBOX-TEST`) se hned revokuje, platný po ověření nezůstává;
  v evidenci a CRL zůstane jen jako revokovaný záznam.
- Lokální test bez clusteru: `python3 scripts/test-access-ca.py`
  (vyžaduje `cryptography` z `images/access-ca/requirements.txt`), běží
  i ve workflow `helm-lint.yaml`.

Stav po nasazení 0.1.1: služba běží v namespace `edw-sbx`, CA platí do
2031-12-20, veřejné health hlásí verzi 0.1.1 a ověření ve workflow
(helm-install běh 52844901725) prošlo včetně interního vydání
testovacího certifikátu bez AIA a jeho revokace do veřejného CRL
(CRL číslo 20); platný testovací certifikát nezůstává.

## Napojení registrátoru

Registrátor RP (image `rp-registrar:v0.2.2`) volá místo EJBCA REST
tohle API: patch v `images/rp-registrar/Dockerfile` nahradí upstream
funkce `getJsonBody`, `getTrustManagerOfCACertificate` a
`http_post_requests_with_custom_ssl_context` delegací na modul
`app.access_ca` a cestu `/wallet_rp/certificate` namíří na
`POST {ACCESS_CA_URL}/v1/certificates`. DN včetně
`organizationIdentifier` a SAN DNS+URI se berou z CSR, které registrátor
sestaví z registrace; token čte pod ze Secretu `access-ca-auth`.
Vydaný P12 nese jen listový certifikát jako dosud. Registrace fyzické
osoby bez `organizationIdentifier` a `O` access-ca odmítne; sandbox
registruje právnické osoby. Ověření po nasazení dělá
`scripts/ci-rp-registrar-access-ca.py` ve workflow `helm-install.yaml`:
v podu registrátoru patchovanými funkcemi vydá testovací certifikát,
zkontroluje DN, SAN, EKU a CDP a hned ho revokuje.

## Napojení hub shimu

Hub shim v UI registrátoru (`images/rp-registrar-ui/server.py`, verze
0.3.9) podepisuje CSR z EUDIPLO přes tohle API místo EJBCA REST. CSR
nese jen `CN=<keyId>`, shim posílá parametry entity podle registrace
(`CN=EUDIPLO sandbox`, `O=Wallet Sandbox`, `C=CZ`,
`organizationIdentifier=EORCZ-CZ-SANDBOX-001`) a SAN DNS i URI hostu
`eudiplo.sandbox.walletmap.eu`; token čte pod ze Secretu
`access-ca-auth`. Revokace přístupového certifikátu shimu jde přes
revoke endpoint access-ca podle sériového čísla. Ověření po nasazení
dělá `scripts/ci-rp-registrar-ui-access-ca.py` ve workflow
`helm-install.yaml`: v podu UI funkcemi shimu vydá testovací
certifikát z CSR jen s CN, zkontroluje DN, SAN, EKU a CDP a hned ho
revokuje. Plná HTTP cesta shimu vyžaduje operátorský `hash_pid`, tu
ověří až Lu z EUDIPLO.

## LoTE WRPACProviders

LoTE `WRPACProviders` nese access-ca jako samostatnou důvěryhodnou
entitu `Wallet Sandbox Access CA` (Issuance i Revocation, stejný
certifikát) vedle bootstrap WRPAC CA a EJBCA CA. Publikace
`pki-lote.yaml` bere veřejný certifikát z
`https://access-ca.sandbox.walletmap.eu/ca.crt`, ověří subject a řetěz
pod bootstrap WRPAC CA a bez něj selže. Ověření veřejného LoTE
kontroluje všechny tři entity a shodu certifikátu access-ca
s veřejným `/ca.crt`. EJBCA CA v LoTE zůstane, dokud Lu
nepřeregistruje verifier a PID Issuer na certifikáty z access-ca.

## Odstranění EJBCA

EJBCA je odstraněná z deploymentu, chartu, workflow i etapy 05
(issue #162, krok 6). Verifier i PID Issuer běží na certifikátech
z access-ca a entita EJBCA CA je odebraná z LoTE `WRPACProviders`
(sekvence 10). Ruční workflow `ejbca-remove.yaml` je idempotentní
a dělá i finální úklid pozůstatků: inventuru objektů s názvem
obsahujícím `ejbca`, pojistku, že žádný deployment neodkazuje na
mazané Secrets, a smazání Secretů `ejbca-db`, `ejbca-env`,
`rp-registrar-ejbca` a `rp-registrar-env`, ConfigMapu
`ejbca-ca-certs`, PVC `ejbca-data` a MariaDB databáze
`wallet_sandbox_ejbca` s aplikačním účtem. Na konci ověří, že
žádné EJBCA objekty nezůstaly a access-ca, registrátor, UI,
PID Issuer i verifier běží.

## Otevřené body

- Registrace EUDIPLO přes hub shim na certifikát z access-ca
  (vyžaduje operátorský PID na telefonu).
- Rotace tokenu a klíče CA zatím nemá automatiku; nový klíč CA znamená
  novou podřízenou CA a přeregistraci, token se rotuje smazáním Secretu
  `access-ca-auth` a opakovaným `prepare` plus restartem volajících.
