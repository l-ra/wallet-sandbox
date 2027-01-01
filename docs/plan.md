# Plán EUDI Wallet sandboxu

## Cíl

Na clusteru používaném serverem `hamp.r73.info` poběží celý sandbox s veřejnými endpointy pod `*.sandbox.walletmap.eu`. Správce založí syntetickou osobu v Keycloaku. Tester nainstaluje vlastní podepsané APK referenční Android peněženky, získá mdoc PID a předloží zvolené údaje EUDIPLO jako registrovanému relying party (RP). Vydání i prezentace projdou se zapnutou kontrolou registračních certifikátů.

Druhá etapa přidá SD-JWT PID, správu životního cyklu testovacích dokladů a vydání vlastního atributového dokladu (EAA) přes EUDIPLO po ověření PID. Správa peněženky v prvním rozsahu zahrnuje instalaci, aktualizaci APK, inicializaci a místní reset. Centrální revokace konkrétní instance peněženky je rozšíření nad referenční Wallet Provider.

## Výchozí stav a rozhodnutí

- Předchozí instalace EUDIPLO na `*.apps2.r73.info` už neběží. [Helm chart EUDIPLO](../eudiplo/) v repozitáři je připnutý na verzi 11.3.0: gateway, webový klient, NGINX Ingress, cert-manager a SQLite s PVC. Etapa 01 nasadila 11.2.0; etapa 07 release `default` upgradovala na 11.3.0. Nasazení patří do namespace `edw-sbx` a na hosty z tabulky veřejných adres. Akceptace vydání PID na telefonu proběhla (operátorský PID v obou formátech); použití PID a registrovaná prezentace patří do etap 05 a 06 a zatím neproběhly.
- Kontrola přístupů prošla: Kubernetes API, namespace `edw-sbx` (existuje), oprávnění v tomto namespace, IngressClass `nginx`, ClusterIssuer `letsencrypt-issuer`, SSH na cílový server, bootstrap účty PostgreSQL a MariaDB. Doložený běh a rozsah kontroly popisuje [access-check.md](access-check.md).
- Bootstrap účty `wallet_sandbox_deploy` existují. Aplikační databáze a aplikační účty služeb založil bootstrap při nasazení. Skutečný stav komponent popisuje [shrnutí nasazení](sandbox/nasazeni-shrnuti.md).
- EUDIPLO 11.3.0 běží v namespace `edw-sbx` jako release `default`. Veřejné HTTPS na `eudiplo.sandbox.walletmap.eu` a `eudiplo-api.sandbox.walletmap.eu` odpovídá. Ostatní sandboxové služby jádra jsou nasazené, včetně registrátoru na `rp-registry.sandbox.walletmap.eu`. Chart a values v Gitu samy o sobě nejsou důkazem běžící instance; důkazem jsou worklogy a přímé HTTPS.
- Veřejná DNS jména `*.sandbox.walletmap.eu` se překládají na `hamp.r73.info`. EUDIPLO má certifikát pro každý host přes cert-manager a `letsencrypt-issuer`, bez wildcardu. Kontrola přístupů DNS ani TLS sama neověřuje.
- Veřejná rozhraní se ověřují přímými HTTPS requesty na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká; infrastruktura ji nenastavuje.
- Na `hamp.r73.info` už běží PostgreSQL a MariaDB. Sandbox využije obě stávající instance. PostgreSQL bude sloužit pro Keycloak, PID Issuer a Wallet Provider. MariaDB bude sloužit pro registrátor RP a případný Trusted List Manager. Pro každou službu vznikne samostatná sandboxová databáze a aplikační účet. Databáze a aplikační účty při nasazení založí bootstrapový účet daného enginu; podrobnosti jsou v oddílu [Databáze a bootstrap](#databáze-a-bootstrap).
- Evidenci osob i jejich přihlášení zajistí Keycloak. Referenční PID Issuer vydává PID z uživatelských atributů. Referenční Wallet Provider vydává WIA a KA. Referenční Verifier Endpoint obsluhuje přihlášení do registrátoru. EUDIPLO obsluhuje prezentaci v cílovém scénáři.
- První build je Android, s připnutým release `2026.12.44-Demo` a vlastní variantou `sandbox`. Počítáme s fyzickým telefonem. Matice verzí je v [docs/versions.md](versions.md) podle pravidla nejnovější stabilní, jinak nejnovější vydaná verze; úkol eviduje [#18](https://github.com/l-ra/wallet-sandbox/issues/18). Služby na cíli běží na připnutých verzích. Kompatibilita APK na telefonu zatím ověřená není.
- Pro vlastní důvěru použijeme podepsané LoTE podle ETSI TS 119 602. Etapa 09 je přeskočená: XML TL a LoTL se nepřidávají a jádro zůstává na podepsaných LoTE. Etapa 03 PKI založila a LoTE publikovala na `trust.sandbox.walletmap.eu`. EUDIPLO při ověření PID připíná certifikát podepisovatele LoTE k `PIDProviders.jwt`. Testovací EAA používá `PubEAAProviders.jwt` a atestaci peněženky `WalletProviders.jwt`.
- Pracujeme se syntetickými osobami, sandboxovou PKI, jednou replikou na službu podle potřeby a vlastními testovacími přístupy. Privátní klíče a přístupové údaje patří do Kubernetes Secrets a do chráněné zálohy.
- Všechny sandboxové služby se nasazují do Kubernetes namespace `edw-sbx`. Veřejné adresy jsou výhradně pod `*.sandbox.walletmap.eu`.
- Pravidla práce, včetně Helm, GHCR, secrets, Actions, větví a PR, jsou v [AGENTS.md](../AGENTS.md).

## Veřejné adresy

| Služba | Adresa |
| --- | --- |
| EUDIPLO UI | `https://eudiplo.sandbox.walletmap.eu` |
| EUDIPLO API a protokolové endpointy | `https://eudiplo-api.sandbox.walletmap.eu` |
| PID Issuer | `https://pid.sandbox.walletmap.eu` |
| Keycloak | `https://idp.sandbox.walletmap.eu` |
| Wallet Provider | `https://wallet-provider.sandbox.walletmap.eu` |
| Registrátor RP | `https://rp-registry.sandbox.walletmap.eu` |
| UI registrátoru RP | `https://registrator.sandbox.walletmap.eu` |
| Verifier pro přihlášení do registrátoru | `https://rp-verifier.sandbox.walletmap.eu` |
| Veřejné stavové seznamy | `https://status.sandbox.walletmap.eu` |
| Podepsané LoTE | `https://trust.sandbox.walletmap.eu` |
| Rozcestník a architektura | `https://rozcestnik.sandbox.walletmap.eu` |
| Profile manager (návrh) | `https://profile.sandbox.walletmap.eu` |
| Access CA (veřejně jen health, CA a CRL) | `https://access-ca.sandbox.walletmap.eu` |

Aplikace se připojí z Kubernetes ke stávajícím databázím na serveru přes interní síť. Helm values budou obsahovat parametry připojení a odkazy na Kubernetes Secrets. Vydávací API access-ca, Registration RC Signer a Trust Validator využijí interní Kubernetes Services. Správcovský přístup k veřejně adresovaným aplikacím omezíme na operátory.

## Databáze a bootstrap

Jeden účet na engine stačí k založení všech potřebných sandboxových databází a aplikačních účtů. Superuser v PostgreSQL ani privilegium `SUPER` v MariaDB k tomu nejsou potřeba. Bootstrapový účet nesmí být aplikačním účtem služby.

### PostgreSQL

PostgreSQL odděluje atributy role od privilegií na objektech. `CREATEDB` dovolí `CREATE DATABASE`. `CREATEROLE` dovolí `CREATE ROLE` / `CREATE USER` a správu rolí, které bootstrap sám založil (od PostgreSQL 16 jen s `ADMIN OPTION` na dané roli). Superuser obchází kontroly oprávnění, ale pro tento postup není nutný.

Bootstrapový účet proto potřebuje `LOGIN`, `CREATEDB` a `CREATEROLE`, bez `SUPERUSER`, `REPLICATION` a `BYPASSRLS`. `CREATEDB` samo o sobě nestačí: bez `CREATEROLE` účet databázi založí, ale nezaloží aplikační roli. `CREATEROLE` samo o sobě nestačí: bez `CREATEDB` účet roli založí, ale nezaloží databázi, pokud není superuser.

`CREATE DATABASE … OWNER aplikační_role` vyžaduje možnost `SET ROLE` na vlastníka. Účet s `CREATEROLE` po založení role `SET ROLE` ve výchozím stavu nemá; může si členství s `SET` udělit, protože má `ADMIN OPTION`. Alternativa bez změny vlastníka: bootstrap databázi vlastní, aplikační roli udělí `CONNECT`, `CREATE` a `TEMPORARY` na databázi a `CREATE` i `USAGE` na schéma `public`. Vlastník objektu má grant option na svá privilegia, takže další superuser k `GRANT` není potřeba. Aplikační role dostane `NOSUPERUSER`, `NOCREATEDB` a `NOCREATEROLE` při `CREATE ROLE`. Opakovaný běh použije `ALTER ROLE` bez `NOSUPERUSER`, protože PostgreSQL 16 změnu atributu `SUPERUSER` dovolí jen superuserovi. Stejné omezení platí pro deploy účet `wallet_sandbox_deploy`: opakovaný `ALTER ROLE` uvádí `LOGIN CREATEDB CREATEROLE` a heslo, bez `NOSUPERUSER`, `NOREPLICATION` a `NOBYPASSRLS`. `ALTER ROLE` navíc vyžaduje `ADMIN OPTION` na této roli. Když správce `ADMIN OPTION` nemá a existující účet už má požadovaná oprávnění, bootstrap roli ponechá.

### MariaDB

MariaDB nemá atributy `CREATEDB` ani `CREATEROLE`. `CREATE DATABASE` vyžaduje privilegium `CREATE` na dané databázi; `CREATE` lze udělit i na databázi, která ještě neexistuje. `CREATE USER` vyžaduje globální privilegium `CREATE USER` (nebo `INSERT` na databázi `mysql`). `GRANT` vyžaduje `GRANT OPTION` a zároveň privilegia, která se předávají. `ALL PRIVILEGES` udělí všechna privilegia dané úrovně, ale samo o sobě neudělí `GRANT OPTION`. Privilegium `SUPER` slouží k jiným správcovským příkazům (`CHANGE MASTER TO`, `KILL` cizích vláken, globální `SET`, …) a k zakládání databází ani účtů není potřeba.

Založený bootstrap účet je `wallet_sandbox_deploy`. Má globálně `CREATE USER` bez globálního `GRANT OPTION`. Databázová privilegia s `GRANT OPTION` má na vzor `wallet_sandbox_%`. MariaDB v tomto názvu bere `_` jako zástupný znak jednoho znaku; escapovaný zápis `wallet\_sandbox\_%` `GRANT` na databáze `wallet_sandbox_*` nepovolí. Zahrnují `CREATE` pro nové databáze a aplikační DDL/DML, nikoli globální `SUPER`. Budoucí sandboxové databáze musí prefix `wallet_sandbox_` používat. Po změně grantu se nejdřív znovu spustí bootstrap deploy účtů a teprve potom aplikační bootstrap databází. Minimální sada pro aplikaci na `název_db.*` je `SELECT`, `INSERT`, `UPDATE`, `DELETE`, `CREATE`, `DROP`, `INDEX`, `ALTER`, `REFERENCES`, `LOCK TABLES` a podle potřeby služby `CREATE VIEW`, `SHOW VIEW`, `TRIGGER`, `CREATE ROUTINE`, `ALTER ROUTINE`, `EXECUTE`, `EVENT` a `CREATE TEMPORARY TABLES`. Aplikační účet nedostane `CREATE USER`, globální `CREATE` ani `GRANT OPTION`. `ALL PRIVILEGES ON *.* WITH GRANT OPTION` by postup umožnil, je ale širší než založený účet a může zahrnout i `SUPER`. Podrobnosti modelu jsou v [database-bootstrap.md](database-bootstrap.md).

Účet MariaDB je dvojice jméno a host. Bootstrap účet MariaDB je `wallet_sandbox_deploy` s hostitelem `%`. Hostitel `%` není tajná hodnota. Aplikační účty musí dovolit připojení z podů v `edw-sbx`; jejich hostitele určí až bootstrap při nasazení.

### Úložiště tajemství a průběh nasazení

GitHub secrets drží vstup pro Actions: host a port obou enginů a bootstrapové účty `POSTGRES_BOOTSTRAP_USER`, `POSTGRES_BOOTSTRAP_PASSWORD`, `MARIADB_BOOTSTRAP_USER` a `MARIADB_BOOTSTRAP_PASSWORD`. Názvy popisuje [github-secrets.md](github-secrets.md). GitHub secrets a databázové variables pro kontrolu přístupů existují.

Vygenerované přihlašovací údaje aplikačních účtů workflow zapíše jen do Kubernetes Secrets v namespace `edw-sbx`. Aplikace čtou tyto Kubernetes Secrets. Do GitHub secrets se vygenerovaná aplikační hesla nezapisují: vznikají až při nasazení na cíli, Helm na ně odkazuje názvem Kubernetes Secretu a zápis zpět do GitHub secrets by vyžadoval další oprávnění, které současný model Actions nemá. Bootstrapové účty zůstávají jen v GitHub secrets a do aplikačních Kubernetes Secretů se nekopírují.

Správa existujících databází najde Ready pod pojmenovaného StatefulSetu a SQL spustí přes `kubectl exec` v tomto podu. Host a port slouží k připojení aplikací.

Cílový postup při nasazení, před Helm instalací služby:

1. Načte bootstrapové údaje z GitHub secrets. Chybí-li, databáze se nezakládají a instalace služby, která databázi potřebuje, se přeskočí, stejně jako při chybějícím `KUBECONFIG`.
2. Pro každou službu ověří Kubernetes Secret s aplikačními údaji. Existuje-li, heslo z něj znovu použije jako zdroj pravdy. Chybí-li, vygeneruje heslo.
3. Bootstrapovým účtem založí chybějící databázi a aplikační účet. Existující účet srovná s heslem z Kubernetes Secretu, pokud Secret existuje. Privilegia udělí jen na databázi dané služby.
4. Chybějící Kubernetes Secret vytvoří s hostem, portem, názvem databáze, aplikačním uživatelem a heslem. Existující Secret ponechá.
5. Do logu, dokumentace ani worklogu nevypíše hesla, connection string s heslem ani obsah Secretu.

Postup je opakovatelný: druhé spuštění existující databáze, účty ani Kubernetes Secrets nemění, pokud Secret i účet existují a heslo sedí. Když účet existuje a bootstrap ho podle modelu enginu spravovat nemůže, běh skončí chybou bez vypsání tajných hodnot. Zkouška obnovy v etapě 08 použije stejný bootstrap s `NAMESPACE=edw-sbx-restore` a databázemi `wallet_sandbox_restore_*`. Názvy Secretů zůstanou stejné, protože leží v jiném namespace.

Aplikační databáze a aplikační Kubernetes Secrets zakládá workflow `.github/workflows/app-db-bootstrap.yaml`. Stejný bootstrap běží před Helm instalací služby, která databázi potřebuje. Provozní databáze Keycloak, PID Issuer, Wallet Provider a registrátor RP už na cíli existují.

Bootstrap účty jsou založené a kontrola přístupů je ověřila. Další práce na cíli jde jen přes GitHub Actions.

## Etapy a závislosti

Příprava přístupu (kontrola přístupů, bootstrap účty, secrets) je hotová a není samostatnou etapou nasazení. Etapy 01 až 08 na cíli doběhly v rozsahu workflow; zbývající mezery jsou v [shrnutí nasazení](sandbox/nasazeni-shrnuti.md). Stav úkolů zůstává v issues [#1](https://github.com/l-ra/wallet-sandbox/issues/1) až [#8](https://github.com/l-ra/wallet-sandbox/issues/8).

Závislosti v tabulce určují pořadí akceptace. Přípravu konfigurací a buildů lze dělat souběžně. Podrobnosti upravujeme v souborech níže a [stav sledujeme v issues](https://github.com/l-ra/wallet-sandbox/issues).

| Etapa | Issue | Předpoklad | Výsledek |
| --- | --- | --- | --- |
| [01 Čistá instalace EUDIPLO](sandbox/01-eudiplo-instalace.md) | [#1](https://github.com/l-ra/wallet-sandbox/issues/1) | — | Čistá instalace na `*.sandbox.walletmap.eu` v namespace `edw-sbx`, bez migrace starých dat |
| [02 Build a nasazení služeb](sandbox/02-build-a-nasazeni.md) | [#2](https://github.com/l-ra/wallet-sandbox/issues/2) | — | Reprodukovatelný build APK, Helm struktura a ověřené připojení ke stávajícím DB |
| [03 PKI a LoTE](sandbox/03-pki-a-lote.md) | [#3](https://github.com/l-ra/wallet-sandbox/issues/3) | 01, 02 | Sandboxové certifikáty a publikované podepsané seznamy |
| [04 Evidence osob a první PID](sandbox/04-osoby-a-pid.md) | [#4](https://github.com/l-ra/wallet-sandbox/issues/4) | 03 | Dva syntetické účty a vydání mdoc PID na vlastním APK |
| [05 Registrátor a bootstrap](sandbox/05-registrator-rp.md) | [#5](https://github.com/l-ra/wallet-sandbox/issues/5) | 04 | Přihlášení PID a registrace vydavatele i EUDIPLO |
| [06 Ověření PID v EUDIPLO](sandbox/06-overeni-pid.md) | [#6](https://github.com/l-ra/wallet-sandbox/issues/6) | 05 | Registrovaná prezentace mdoc PID přes OpenID4VP |
| [07 Druhý formát, životní cyklus a EAA](sandbox/07-zivotni-cyklus-a-eaa.md) | [#7](https://github.com/l-ra/wallet-sandbox/issues/7) | 06 | SD-JWT PID, operace s vydanými doklady a vlastní EAA |
| [08 Opakovatelné nasazení a předání](sandbox/08-provozni-predani.md) | [#8](https://github.com/l-ra/wallet-sandbox/issues/8) | 07 | Runbook, předávací test a izolovaná zkouška obnovy; obnova doběhla, test vydání PID na telefonu proběhl, celý předávací scénář zatím ne |
| [09 Volitelná XML TL a LoTL](sandbox/09-xml-lotl.md) | [#9](https://github.com/l-ra/wallet-sandbox/issues/9) | přeskočeno | Etapa se nespouští; jádro zůstává na podepsaných LoTE |

Související úkoly mimo tabulku etap: [#14](https://github.com/l-ra/wallet-sandbox/issues/14) je uzavřené (lokální bootstrap a předání secrets; runbook zůstává v `main`) a [#18](https://github.com/l-ra/wallet-sandbox/issues/18) (připnutá matice verzí v [docs/versions.md](versions.md); služby na cíli běží na připnutých verzích, kompatibilita APK na telefonu zatím ověřená není).

## Podmínka dokončení jádra

Na fyzickém telefonu z čisté instalace našeho APK získáme vlastní mdoc PID se zapnutou kontrolou registrací. Peněženka zpracuje QR z EUDIPLO, zobrazí registrovaného RP a rozsah, tester odsouhlasí vybrané atributy a EUDIPLO vrátí úspěšný výsledek. Doklad i důvěru v tomto průchodu zajišťují naše sandboxové služby. Veřejné endpointy našeho sandboxu jsou pod `*.sandbox.walletmap.eu`.

Největší integrační nejistotou je kompatibilita konkrétního APK, registračního JWT, přístupového certifikátu a stavových seznamů. Etapa 05 ověřuje artefakty registrátoru, etapa 06 jejich skutečné použití v peněžence.

[Referenční implementace EUDI Wallet](https://github.com/eu-digital-identity-wallet/.github/blob/main/profile/reference-implementation.md) · [Kompatibilita peněženek v EUDIPLO 11.3.0](https://github.com/EUDIPLO/eudiplo/blob/v11.3.0/apps/docs/docs/reference/wallet-compatibility.md)
