# Plán EUDI Wallet sandboxu

## Cíl

Na clusteru používaném serverem `hamp.r73.info` poběží celý sandbox s veřejnými endpointy pod `*.sandbox.walletmap.eu`. Správce založí syntetickou osobu v Keycloaku. Tester nainstaluje vlastní podepsané APK referenční Android peněženky, získá mdoc PID a předloží zvolené údaje EUDIPLO jako registrovanému relying party (RP). Vydání i prezentace projdou se zapnutou kontrolou registračních certifikátů.

Druhá etapa přidá SD-JWT PID, správu životního cyklu testovacích dokladů a vydání vlastního atributového dokladu (EAA) přes EUDIPLO po ověření PID. Správa peněženky v prvním rozsahu zahrnuje instalaci, aktualizaci APK, inicializaci a místní reset. Centrální revokace konkrétní instance peněženky je rozšíření nad referenční Wallet Provider.

## Výchozí stav a rozhodnutí

- Stávající [Helm chart EUDIPLO](../eudiplo/) obsahuje gateway a webový klient verze 11.2.0, NGINX Ingress, cert-manager a SQLite s PVC. Při průzkumu vrátily UI, health endpoint i obě API dokumentace HTTP 200. Akceptace na telefonu patří do etap 04 až 06.
- Na `hamp.r73.info` už běží PostgreSQL a MariaDB. Sandbox využije obě stávající instance. PostgreSQL bude sloužit pro Keycloak, PID Issuer a Wallet Provider. MariaDB bude sloužit pro registrátor RP, EJBCA a případný Trusted List Manager. Pro každou službu vznikne samostatná sandboxová databáze a aplikační účet.
- Evidenci osob i jejich přihlášení zajistí Keycloak. Referenční PID Issuer vydává PID z uživatelských atributů. Referenční Wallet Provider vydává WIA a KA. Referenční Verifier Endpoint obsluhuje přihlášení do registrátoru. EUDIPLO obsluhuje prezentaci v cílovém scénáři.
- První build je Android, s kandidátem `2026.12.44-Demo` a vlastní variantou `sandbox`. Počítáme s fyzickým telefonem. Matice verzí se připne až po ověření kompatibility.
- Pro vlastní důvěru použijeme podepsané LoTE podle ETSI TS 119 602. XML LoTL se přidá při potřebě testovat agregaci národních TL nebo QEAA.
- Pracujeme se syntetickými osobami, sandboxovou PKI, jednou replikou na službu podle potřeby a vlastními testovacími přístupy. Privátní klíče a přístupové údaje patří do Kubernetes Secrets a do chráněné zálohy.

## Veřejné adresy

| Služba | Adresa |
| --- | --- |
| EUDIPLO UI | `https://eudiplo.sandbox.walletmap.eu` |
| EUDIPLO API a protokolové endpointy | `https://eudiplo-api.sandbox.walletmap.eu` |
| PID Issuer | `https://pid.sandbox.walletmap.eu` |
| Keycloak | `https://idp.sandbox.walletmap.eu` |
| Wallet Provider | `https://wallet-provider.sandbox.walletmap.eu` |
| Registrátor RP | `https://rp-registry.sandbox.walletmap.eu` |
| Verifier pro přihlášení do registrátoru | `https://rp-verifier.sandbox.walletmap.eu` |
| Veřejné stavové seznamy | `https://status.sandbox.walletmap.eu` |
| Podepsané LoTE a případné TL/LoTL | `https://trust.sandbox.walletmap.eu` |

Aplikace se připojí z Kubernetes ke stávajícím databázím na serveru přes interní síť. Helm values budou obsahovat parametry připojení a odkazy na Kubernetes Secrets. Správa EJBCA, Registration RC Signer a Trust Validator využijí interní Kubernetes Services. Správcovský přístup k veřejně adresovaným aplikacím omezíme na operátory.

## Etapy a závislosti

Závislosti v tabulce určují pořadí akceptace. Přípravu konfigurací a buildů lze dělat souběžně. Podrobnosti upravujeme v souborech níže a [stav sledujeme v issues](https://github.com/l-ra/wallet-sandbox/issues).

| Etapa | Předpoklad | Výsledek |
| --- | --- | --- |
| [01 Přesun EUDIPLO](sandbox/01-eudiplo-migrace.md) | — | Nové hosty, HTTPS a ověřené zachování dat a přístupu |
| [02 Build a nasazení služeb](sandbox/02-build-a-nasazeni.md) | — | Reprodukovatelný build APK, Helm struktura a ověřené připojení ke stávajícím DB |
| [03 PKI a LoTE](sandbox/03-pki-a-lote.md) | 01, 02 | Sandboxové certifikáty a publikované podepsané seznamy |
| [04 Evidence osob a první PID](sandbox/04-osoby-a-pid.md) | 03 | Dva syntetické účty a vydání mdoc PID na vlastním APK |
| [05 Registrátor a bootstrap](sandbox/05-registrator-rp.md) | 04 | Přihlášení PID a registrace vydavatele i EUDIPLO |
| [06 Ověření PID v EUDIPLO](sandbox/06-overeni-pid.md) | 05 | Registrovaná prezentace mdoc PID přes OpenID4VP |
| [07 Druhý formát, životní cyklus a EAA](sandbox/07-zivotni-cyklus-a-eaa.md) | 06 | SD-JWT PID, operace s vydanými doklady a vlastní EAA |
| [08 Opakovatelné nasazení a předání](sandbox/08-provozni-predani.md) | 07 | Ověřený runbook od nasazení po výsledky ověření |
| [09 Volitelná XML TL a LoTL](sandbox/09-xml-lotl.md) | 03 a potvrzený scénář | Agregace a ověření vlastního XML seznamu |

## Podmínka dokončení jádra

Na fyzickém telefonu z čisté instalace našeho APK získáme vlastní mdoc PID se zapnutou kontrolou registrací. Peněženka zpracuje QR z EUDIPLO, zobrazí registrovaného RP a rozsah, tester odsouhlasí vybrané atributy a EUDIPLO vrátí úspěšný výsledek. Doklad i důvěru v tomto průchodu zajišťují naše sandboxové služby. Veřejné endpointy našeho sandboxu jsou pod `*.sandbox.walletmap.eu`.

Největší integrační nejistotou je kompatibilita konkrétního APK, registračního JWT, přístupového certifikátu a stavových seznamů. Etapa 05 ověřuje artefakty registrátoru, etapa 06 jejich skutečné použití v peněžence.

[Referenční implementace EUDI Wallet](https://github.com/eu-digital-identity-wallet/.github/blob/main/profile/reference-implementation.md) · [Kompatibilita peněženek v EUDIPLO 11.2.0](https://github.com/EUDIPLO/eudiplo/blob/v11.2.0/apps/docs/docs/reference/wallet-compatibility.md)
