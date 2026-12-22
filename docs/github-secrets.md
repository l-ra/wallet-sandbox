# GitHub secrets

Tajné hodnoty do tohoto souboru, do Gitu, do PR ani do logů nepatří. Níže jsou jen **názvy** secretů, které skripty a workflow očekávají.

Kontrola přístupů prošla. Hodnoty secrets se sem nezapisují.

Společné předání existujících secrets a databázových variables:
`python3 scripts/local-gh-secrets.py upload --repo OWNER/REPO`.
Výchozí vstupy jsou soukromé `~/.config/wallet-sandbox/all.env` (secrets) a
`~/.config/wallet-sandbox/bootstrap-config.json` (variables); oba s právy `0600`.
Nejprve přidejte `--dry-run` pro lokální validaci obou souborů a výpis pouze názvů.
Lze použít vlastní cesty přes `--env` a `--config`. Příkaz lokální hodnoty nemění,
v GitHubu přepisuje stejnojmenné položky, nic automaticky nemaže a nespouští workflow.
Při částečném selhání opakujte se stejnými soubory; zápis není atomický.
Podrobnosti jsou v [lokálním runbooku](local-bootstrap-runbook.md).

Ruční nastavení secretů: `scripts/gh-secrets-setup.sh` (všechny očekávané názvy secretů i variables) nebo `scripts/gh-secret-set.sh NÁZEV` (jeden secret). Nastavení jedné variable: `scripts/gh-variable-set.sh NÁZEV`. Hodnota se bere ze stejnojmenné proměnné prostředí, jinak z výzvy. Secret se čte bez echa. Skripty hodnotu nevypisují a nedávají ji na příkazovou řádku.

Před prvním zásahem na cíl požádejte uživatele o přístup k cílovému serveru. Souřadnice a přihlašovací údaje pak uložte jako GitHub secrets. Výjimkou je výslovně odsouhlasený lokální databázový bootstrap: dočasný soukromý env mimo checkout podle [database-bootstrap.md](database-bootstrap.md) a pravidel v `AGENTS.md`.

## Přístup k cíli

| Název | Význam |
| --- | --- |
| `KUBECONFIG` | Obsah kubeconfigu pro cílový cluster. Bez tohoto secretu workflow instalace cluster nemění. |
| `TARGET_SERVER_HOST` | Hostname nebo adresa cílového serveru. |
| `TARGET_SERVER_USER` | Uživatel pro přístup na cílový server. |
| `TARGET_SERVER_SSH_KEY` | Privátní SSH klíč k cílovému serveru, pokud se používá SSH. Veřejná polovina musí být v `authorized_keys` účtu `TARGET_SERVER_USER`. Postup je v [lokálním runbooku](local-bootstrap-runbook.md). |

## EUDIPLO

Workflow umí předat tyto hodnoty do Kubernetes Secretu `eudiplo-env` v namespace `edw-sbx`. Když v GitHub secrets chybí, instalace existující Secret v clusteru nemění; pokud Secret v namespace ještě není, běh skončí chybou.

| Název | Klíč v `eudiplo-env` |
| --- | --- |
| `EUDIPLO_MASTER_SECRET` | `MASTER_SECRET` |
| `EUDIPLO_AUTH_CLIENT_ID` | `AUTH_CLIENT_ID` |
| `EUDIPLO_AUTH_CLIENT_SECRET` | `AUTH_CLIENT_SECRET` |

## GitHub Actions variables pro databáze

Tyto názvy nejsou secrety. Workflow je čte jako repository variables. Hodnoty sem nepatří a skripty je nevymýšlejí: operátor je doplní z potvrzeného namespace, StatefulSetu a kontejneru.

| Název | Význam |
| --- | --- |
| `POSTGRES_NAMESPACE` | Namespace StatefulSetu PostgreSQL. |
| `POSTGRES_STATEFULSET` | Název StatefulSetu PostgreSQL. |
| `POSTGRES_CONTAINER` | Kontejner v podu PostgreSQL, ve kterém je `psql`. |
| `MARIADB_NAMESPACE` | Namespace StatefulSetu MariaDB. |
| `MARIADB_STATEFULSET` | Název StatefulSetu MariaDB. |
| `MARIADB_CONTAINER` | Kontejner v podu MariaDB, ve kterém je `mariadb`. |
| `MARIADB_ACCOUNT_HOST` | Host účtu MariaDB. Bootstrap zakládá účet s `%`, aby přijímal připojení ze všech adres. Starší maska v této variable účet už neomezuje. |

Společný `local-gh-secrets.py upload` nastaví všech sedm variables z potvrzené
konfigurace, bez ručního přepisování hodnot. Nepatří do `all.env`, aby se
neodesílaly jako secrets. Alternativní ruční nastavení:

```sh
scripts/gh-variable-set.sh POSTGRES_NAMESPACE
scripts/gh-variable-set.sh POSTGRES_STATEFULSET
scripts/gh-variable-set.sh POSTGRES_CONTAINER
scripts/gh-variable-set.sh MARIADB_NAMESPACE
scripts/gh-variable-set.sh MARIADB_STATEFULSET
scripts/gh-variable-set.sh MARIADB_CONTAINER
scripts/gh-variable-set.sh MARIADB_ACCOUNT_HOST
```

Nebo najednou přes `scripts/gh-secrets-setup.sh`, pokud jsou stejnojmenné proměnné prostředí nastavené. Bez nich a bez terminálu skript název přeskočí. Do Gitu hodnoty variables nepatří.

Bez těchto variables se Access check nespustí a bootstrap v Actions databáze nemění.

## Založení databázových deploy účtů

Ruční workflow `db-deploy-bootstrap.yaml` zakládá účty `wallet_sandbox_deploy`.
Vyžaduje navíc secrets `POSTGRES_ADMIN_USER`, `POSTGRES_ADMIN_PASSWORD`,
`MARIADB_ADMIN_USER`, `MARIADB_ADMIN_PASSWORD` a proměnné s namespace,
StatefulSetem a kontejnerem. Pod se najde z pojmenovaného StatefulSetu a SQL
proběhne přes `kubectl exec`.
Úplné předpoklady, oprávnění a postup jsou v [database-bootstrap.md](database-bootstrap.md).
Samotný kubeconfig nenahrazuje databázová správcovská oprávnění.

Alternativou prvního kroku je lokální `scripts/local-bootstrap-db-deploy.py`:
vypíše StatefulSety a jejich pody, připraví soukromý env s deploy přístupy a po
potvrzení operátorem zavolá stejné SQL. Administrátorské údaje se neukládají.
Předání deploy přístupů z lokálního env zajišťuje oddělený
`scripts/local-gh-secrets.py`: `prepare` vytvoří soukromý `all.env` včetně obsahu
kubeconfigu, `upload --repo OWNER/REPO --dry-run` ověří oba vstupy a názvy a
`upload --repo OWNER/REPO` předá secrets z `all.env` i variables z
`bootstrap-config.json` do `gh` přes stdin. Administrátorské klíče v `all.env`
odmítá a hodnoty obou lokálních souborů zachovává. Úplný postup, opakování a omezení popisuje
[lokální runbook](local-bootstrap-runbook.md). Nepoužívat `source all.env`.

## Podpis sandboxového APK

Podpis připraví uživatel na svém stroji skriptem `scripts/local-apk-signing-secrets.py`. Skript potřebuje `gh` přihlášené k GitHubu a `keytool` z JDK. Agent skript nespouští. Hodnoty se sem nezapisují a nevymýšlejí. Návrh názvů čeká na schválení v PR.

Lokální úložiště je `~/.config/wallet-sandbox/apk-signing/` v domově přihlášeného uživatele, adresář `0700`, soubory `sign` a `signing.env` s právy `0600`. První ostrý běh keystore vygeneruje. Další běh stejné soubory znovu použije a GitHub secrets přepíše stejnými hodnotami. Úložiště zálohujte; bez něj nejde sestavit aktualizace se stejným podpisem.

```sh
python3 scripts/local-apk-signing-secrets.py --repo OWNER/REPO --dry-run
python3 scripts/local-apk-signing-secrets.py --repo OWNER/REPO
```

`--dry-run` nic negeneruje, GitHub nemění a vypíše jen cestu a názvy secretů. Ostrý běh předá hodnoty přes stdin `gh secret set`. Heslo ani keystore se nevypisují a na příkazovou řádku nejdou. Stejné tři názvy lze nastavit i ručně přes `scripts/gh-secret-set.sh`; pro nový podpis je určený tento skript.

| Název | Význam |
| --- | --- |
| `ANDROID_KEYSTORE_BASE64` | Keystore soubor kódovaný Base64. Workflow ho zapíše jako `wallet/android/sign`. |
| `ANDROID_KEY_ALIAS` | Alias klíče. Gradle čte `ANDROID_KEY_ALIAS`. |
| `ANDROID_KEY_PASSWORD` | Heslo keystore i klíče. Upstream používá stejnou hodnotu pro obojí. |

Skript spusťte až po schválení těchto názvů a před prvním během CI, který má sestavit podepsané `sandboxRelease`. Workflow `android-apk.yaml` se spouští jen ručně (`workflow_dispatch`). Bez secretů sestaví jen `sandboxDebug` a podepsané release přeskočí.

## Databáze na cílovém serveru

GitHub secrets drží jen údaje pro připojení a bootstrapové účty, které smějí zakládat sandboxové databáze a aplikační účty. Aplikační hesla služeb vznikají při nasazení a workflow je zapisuje do Kubernetes Secrets, ne sem. Bootstrap a požadovaná privilegia popisuje [plán](plan.md#databáze-a-bootstrap). Aplikační databáze zakládá workflow `.github/workflows/app-db-bootstrap.yaml` a před instalací služby také `helm-install.yaml`. Workflow pro založení deploy účtů používá pouze bootstrapová hesla z této tabulky. Správa najde pod pojmenovaného StatefulSetu a SQL spustí přes `kubectl exec`. Host a port v této tabulce slouží k připojení aplikací.

| Název | Význam |
| --- | --- |
| `POSTGRES_HOST` | Host PostgreSQL dostupný z clusteru. |
| `POSTGRES_PORT` | Port PostgreSQL. |
| `POSTGRES_BOOTSTRAP_USER` | Bootstrapový účet PostgreSQL s `LOGIN`, `CREATEDB` a `CREATEROLE`, bez `SUPERUSER`. |
| `POSTGRES_BOOTSTRAP_PASSWORD` | Heslo bootstrapového účtu PostgreSQL. |
| `MARIADB_HOST` | Host MariaDB dostupný z clusteru. |
| `MARIADB_PORT` | Port MariaDB. |
| `MARIADB_BOOTSTRAP_USER` | Bootstrapový účet MariaDB `wallet_sandbox_deploy` s hostitelem `%`. Má globální `CREATE USER` bez globálního `GRANT OPTION`. Databázová privilegia s `GRANT OPTION` jen pro názvy s prefixem `wallet_sandbox_`. Privilegium `SUPER` není potřeba. Podrobnosti jsou v [database-bootstrap.md](database-bootstrap.md). |
| `MARIADB_BOOTSTRAP_PASSWORD` | Heslo bootstrapového účtu MariaDB. |

Dřívější názvy `POSTGRES_USER`, `POSTGRES_PASSWORD`, `MARIADB_USER` a `MARIADB_PASSWORD` se už nepoužívají.

Skutečné hodnoty sem nepatří. Požádejte o ně uživatele a uložte je přes skripty výše.

Dosažitelnost a oprávnění těchto přístupů ověřuje workflow `.github/workflows/access-check.yaml` podle [access-check.md](access-check.md). Kontrola nestačí jen podle názvu secretu. Bootstrapové účty ověří přes `kubectl exec` v podu StatefulSetu uvedeného ve variables `POSTGRES_STATEFULSET` a `MARIADB_STATEFULSET`.
