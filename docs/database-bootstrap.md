# Založení databázových deploy účtů

První krok založí pouze účty `wallet_sandbox_deploy` v existujícím PostgreSQL a
MariaDB. Nezakládá databáze aplikací ani nenasazuje servery. SQL je společné pro
ruční workflow `.github/workflows/db-deploy-bootstrap.yaml` i lokální nástroj
`scripts/local-bootstrap-db-deploy.py`, který volá `scripts/ci-bootstrap-db-deploy.sh`.

Lokální variantu upravuje výjimka v `AGENTS.md`; vyžaduje výslovný souhlas
uživatele a potvrzení konkrétního cíle před SQL. Workflow se bez pokynu nespouští.
Úplný [lokální runbook](local-bootstrap-runbook.md) navazuje přípravou `all.env`
a bezpečným předáním deploy přístupů do GitHub secrets.

## Předpoklady

Databáze už existují a běží jako StatefulSety. Správa najde Ready pod
pojmenovaného StatefulSetu a SQL spustí přes `kubectl exec` v tomto podu.
Pro Actions správce poskytne názvy namespace, StatefulSetů a kontejnerů.
Lokální varianta vypíše StatefulSety a jejich odvozené pody; výběr potvrzuje uživatel.
Kubernetes Secrets se nečtou ani v jedné variantě. V kontejneru
PostgreSQL musí být `sh` a `psql`, v MariaDB `sh` a `mariadb`. Obě databáze musí
přijímat TCP spojení na `127.0.0.1` na standardním portu. Administrátorské účty musí
mít příslušná oprávnění a možnost připojení touto cestou. Kubeconfig sám neposkytuje
SQL oprávnění; potřebuje čtení StatefulSetů a podů a `pods/exec`. GitHub runner musí mít
síťový přístup ke Kubernetes API. Skript neinstaluje žádné Kubernetes prostředky,
proto nevytváří Helm chart.

Pod vybere `scripts/resolve-statefulset-pod.py`. Když je Ready právě jeden pod
StatefulSetu, použije se ten. Když je Ready více podů, použije se `{StatefulSet}-0`,
pokud je Ready. Starší lokální env s hotovým názvem podu lze ještě použít k opakování.

### GitHub Actions variables

- `POSTGRES_NAMESPACE`, `POSTGRES_STATEFULSET`, `POSTGRES_CONTAINER`
- `MARIADB_NAMESPACE`, `MARIADB_STATEFULSET`, `MARIADB_CONTAINER`
- `MARIADB_ACCOUNT_HOST`: historický klíč konfigurace. Bootstrap účet MariaDB se
  zakládá jako `'wallet_sandbox_deploy'@'%'` a přijímá připojení ze všech adres,
  včetně TCP `127.0.0.1` v podu StatefulSetu. Hodnota `%` je očekávaná. Starší
  maska v tomto klíči už zdroj připojení neomezuje.

Názvy a postup nastavení jsou v [github-secrets.md](github-secrets.md#github-actions-variables-pro-databáze).
Hodnoty doplní operátor přes `scripts/gh-variable-set.sh` nebo
`scripts/gh-secrets-setup.sh`. Skript názvy StatefulSetů neodhaduje.
Opakovaný běh v Actions používá tyto variables, najde aktuální Ready pod a SQL
spustí přes `kubectl exec`. Starší `POSTGRES_POD` a `MARIADB_POD` slouží jen
k opakování dřívějšího lokálního env.

### GitHub secrets

- `KUBECONFIG`: obsah kubeconfigu, nikoliv cesta.
- `POSTGRES_ADMIN_USER`, `POSTGRES_ADMIN_PASSWORD`
- `MARIADB_ADMIN_USER`, `MARIADB_ADMIN_PASSWORD`
- `POSTGRES_BOOTSTRAP_PASSWORD`, `MARIADB_BOOTSTRAP_PASSWORD`: zvolit předem a
  bezpečně uložit. Každé musí mít 24–128 znaků z abecedy `A-Z a-z 0-9 _ -`.
  Skript hesla negeneruje ani neukládá zpět do GitHubu.

Administrátorská hesla nesmějí obsahovat nový řádek. Hodnoty secretů se vkládají
`scripts/gh-secret-set.sh NÁZEV`, variables přes `scripts/gh-variable-set.sh NÁZEV`,
ne na příkazové řádce. Pro pozdější aplikační
nasazení nastavte také `POSTGRES_BOOTSTRAP_USER` a `MARIADB_BOOTSTRAP_USER` na
`wallet_sandbox_deploy` a připojovací hosty/porty podle
[github-secrets.md](github-secrets.md). Variables a secrets už jsou nastavené.
Hodnoty do Gitu nepatří.

## Oprávnění a opakování

PostgreSQL: `LOGIN CREATEDB CREATEROLE`, bez `SUPERUSER`, `REPLICATION` a `BYPASSRLS`.
Postup následného zakládání databází a rolí popisuje [plán](plan.md#databáze-a-bootstrap).
`CREATEROLE` je silné oprávnění, nikoliv izolace pouze na sandboxové názvy.

MariaDB: globální `CREATE USER` bez globálního `GRANT OPTION`. Databázová privilegia
s `GRANT OPTION` jsou na vzor `wallet_sandbox_%`. MariaDB v názvu databázového
grantu bere `_` jako zástupný znak jednoho znaku. Escapovaný zápis
`wallet\_sandbox\_%` se uloží, ale `GRANT` na skutečné databáze `wallet_sandbox_*`
skončí chybou 1044. Zahrnují `CREATE` pro nové databáze a aplikační DDL/DML,
nikoliv globální `SUPER`. Všechny budoucí databáze sandboxu proto musí používat
prefix `wallet_sandbox_`. `CREATE USER` je nevyhnutelně globální oprávnění.
Účty aplikací nemají dostávat `GRANT OPTION`.

Jméno `wallet_sandbox_deploy` musí být vyhrazeno tomuto účelu. Skript existujícímu
účtu nastaví heslo ze stejného secretu a doplní oprávnění, pokud má správce
`SUPERUSER` nebo `CREATEROLE` s `ADMIN OPTION` na této roli. Starší MariaDB grant
s escapovaným vzorem odstraní, pokud existuje. Počet backslashů v `mysql.db`
není pevný: uložený vzor může být `wallet\_sandbox\_%` i `wallet\\_sandbox\\_%`.
Kontrola proto porovná `HEX(Db)` až po odstranění `5C` a `REVOKE` sestaví
z přesné uložené hodnoty. Pevný identifikátor `REVOKE` skončí chybou 1141,
když uložený počet backslashů nesedí. Cílový grant `wallet_sandbox_%` ponechá.
Jiné dřívější
granty ani členství v rolích neodstraňuje; existující účty proto musí před prvním
použitím zkontrolovat správce. PostgreSQL odmítne existující roli s uvedenými
nebezpečnými atributy. Opakovaný `ALTER ROLE` nastaví `LOGIN`, `CREATEDB`,
`CREATEROLE` a heslo a neuvádí `NOSUPERUSER`, `NOREPLICATION` ani `NOBYPASSRLS`:
PostgreSQL 16 změnu těchto atributů dovolí jen roli, která je sama má. Účet
s `CREATEROLE` smí `ALTER ROLE` jen s `ADMIN OPTION` na dané roli. Když roli
založil jiný správce a existující účet už má `LOGIN CREATEDB CREATEROLE` bez
nebezpečných atributů, bootstrap heslo ani atributy nemění a pokračuje. Změna
hesla pak vyžaduje správce s `ADMIN OPTION` nebo `SUPERUSER`. Nová role dostane
výchozí bezpečné atributy. Nejde o univerzální nástroj pro odebírání starých
oprávnění.

Po změně MariaDB grantu je potřeba znovu spustit bootstrap deploy účtů
(`db-deploy-bootstrap.yaml` nebo schválený lokální bootstrap) dřív, než poběží
aplikační bootstrap databází. Samotná změna v Gitu grant na serveru nesrovná.

MariaDB účet se vždy srovná na hostitele `%`. Kontrola přístupů i bootstrap se
z podu připojují přes TCP na `127.0.0.1`, proto účet s omezenou maskou, například
`172.16.0.0/255.240.0.0`, přihlášení z localhostu odmítne chybou 1045.

### Převod existujícího MariaDB účtu na `%`

Postup je opakovatelný a heslo zůstává v secretu nebo v soukromém env, ne v Gitu.

1. Použít reviewovanou revizi, která zakládá `'wallet_sandbox_deploy'@'%'`.
2. Heslo bootstrapu neměnit: vzít stejné `MARIADB_BOOTSTRAP_PASSWORD` z GitHub
   secretu nebo ze zachovaného `bootstrap.env`.
3. Spustit stejný bootstrap znovu: workflow `db-deploy-bootstrap.yaml` z připnuté
   revize, nebo lokální `apply` se stejným env. Operátor potvrdí cíl a skrytě
   zadá administrátorské údaje.
4. Skript založí nebo srovná `'wallet_sandbox_deploy'@'%'`, nastaví heslo ze
   secretu, doplní granty a odstraní ostatní hostitele téhož jména.
5. Ověřit, že účet přijímá TCP `127.0.0.1` v podu MariaDB. Access check to
   provede bez výpisu hesla.

Samotná změna Git variable bez nového běhu bootstrapu účet na serveru nepřevede.

Oba enginy se nemění atomicky. PostgreSQL používá transakci; MariaDB DDL může při
chybě zůstat částečně provedené. Opakování se stejnými secrety doplní chybějící stav.
Změna secretu při dalším spuštění znamená změnu hesla. Chybějící vstup znamená
přeskočení bez zásahu; chyba připojení nebo SQL znamená neúspěšný běh. Úplný výstup
SQL klientů je potlačen, protože může obsahovat heslo. Při selhání se vypíšou jen
redigované řádky `ERROR`, `DETAIL` a `FATAL`, bez SQL a bez hesel. Nezapínat ladicí
výpisy.

## Provedení a akceptace

1. Založit issue a propojit je s PR; po review sloučit připravenou větev.
2. Správce doplní výše uvedené secrets a variables.
3. Na výslovný pokyn spustit workflow z konkrétní připnuté revize. Zapsat revizi,
   odkaz na běh a výsledek do `database-bootstrap/worklogu.txt`, bez tajných hodnot.
4. Zkontrolovat granty a připojení ze skutečného aplikačního podu. V odděleném testu
   ověřit založení a odstranění testovací databáze a aplikačního účtu pro oba enginy.
   Tento skript zatím funkční akceptaci z podů automaticky neprovádí.

Historický průběh lokálního discovery, přípravy env a operátorem hlášeného
bootstrapu zaznamenává `database-bootstrap/worklogu.txt`. Přihlášení a privilegia
bootstrap účtů ověřila kontrola přístupů
([běh 51056960470](https://github.com/l-ra/wallet-sandbox/actions/runs/51056960470)).
Aplikační databáze a aplikační účty později založil
`app-db-bootstrap.yaml` a služby etapy 04 a 05 se k nim připojily.
Oddělený test založení a odstranění testovací databáze zůstal mimo tento
první krok. Lokální testy používají náhradu `kubectl`; neověřují
SQL proti skutečným databázím.

## Lokální pi agent: první krok bez GitHub Actions

### 1. Přístup a dohledání

Operátor poskytne lokální kubeconfig a odsouhlasí konkrétní kontext a rozsah čtení.
Přístup musí umožnit čtení StatefulSetů, jejich podů a Services a následně
`pods/exec` pouze v potřebném rozsahu. Agent nesmí číst Secrets, logy ani
proměnné prostředí podů. Správcovská SQL hesla nejsou součástí kubeconfigu a
dodá je operátor samostatně.

```sh
python3 scripts/local-bootstrap-db-deploy.py discover \
  --kubeconfig /bezpecna/cesta/config --context POTVRZENY_KONTEXT \
  --namespace DATABAZOVY_NAMESPACE
```

Bez `--namespace` se čtou metadata všech namespace; i tento rozsah musí uživatel
odsouhlasit. Nástroj vypíše StatefulSety, jejich odvozené pody a metadata Services.
Uživatel potvrdí namespace a název StatefulSetu, správný kontejner a připojovací
Service podle selectorů a znalosti provozu. Port a host pro aplikace se z IP
podu neodvozují. Nejasný výběr znamená zastavení.

### 2. Konfigurace a vytvoření soukromého env

Mimo checkout vytvořte JSON s přesně následujícími klíči (všechny hodnoty jsou
řetězce). Ukázka používá pouze zástupné hodnoty, nikoliv skutečné souřadnice:

```json
{
  "KUBECONFIG": "/bezpecna/cesta/config",
  "BOOTSTRAP_CONTEXT": "POTVRZENY_KONTEXT",
  "POSTGRES_NAMESPACE": "POSTGRES_NAMESPACE",
  "POSTGRES_STATEFULSET": "POSTGRES_STATEFULSET",
  "POSTGRES_CONTAINER": "POSTGRES_CONTAINER",
  "POSTGRES_HOST": "POSTGRES_SERVICE.POSTGRES_NAMESPACE.svc",
  "POSTGRES_PORT": "5432",
  "MARIADB_NAMESPACE": "MARIADB_NAMESPACE",
  "MARIADB_STATEFULSET": "MARIADB_STATEFULSET",
  "MARIADB_CONTAINER": "MARIADB_CONTAINER",
  "MARIADB_HOST": "MARIADB_SERVICE.MARIADB_NAMESPACE.svc",
  "MARIADB_PORT": "3306",
  "MARIADB_ACCOUNT_HOST": "%"
}
```

`MARIADB_ACCOUNT_HOST` není host databázového serveru. Bootstrap účet se zakládá
s hostitelem `%`, aby šlo připojení ze všech adres včetně TCP localhostu v podu.
Starší env s maskou lze dál použít k opakování; SQL hostitele `%` použije vždy a
ostatní hostitele jména `wallet_sandbox_deploy` odstraní. Exec používá uvnitř obou
kontejnerů TCP localhost na standardním portu; jiná konfigurace vyžaduje úpravu
skriptu a review, nikoli odhadování.

```sh
python3 scripts/local-bootstrap-db-deploy.py prepare \
  --config /bezpecna/cesta/bootstrap-config.json
```

Výchozí soubor je `~/.config/wallet-sandbox/bootstrap.env`; cestu lze nastavit
pomocí `--env` (stejnou pro `prepare` i `apply`). Musí ležet mimo checkout.
Vznikne s `0600`, existující soubor ani symlink se nepřepíše. Obsahuje výběr
prostředků, kontext, cestu ke kubeconfigu, hosty/porty a oba deploy účty s nově
vygenerovanými hesly. Administrátorská hesla ani obsah kubeconfigu neobsahuje.
Env vzniká před první SQL změnou: při přerušení jej zachovejte, negenerujte nový.
Zápis není šifrovaný; používejte důvěryhodný lokální stroj, soukromý adresář a
bezpečné úložiště. Env není určen ke sdílení, čtení modelem, `source`, `cat` ani
přikládání do issue. Skript ho parsuje jako data, nespouští jeho obsah.

### 3. Potvrzení a SQL

```sh
python3 scripts/local-bootstrap-db-deploy.py apply
```

Nástroj ukáže kontext, StatefulSet, nalezený pod a kontejner. Operátor sám zadá `ANO`; agent potvrzení
nesmí simulovat. Poté operátor zadá skrytě správcovská jména a hesla. Alternativou
je bezpečně předané prostředí `POSTGRES_ADMIN_USER`, `POSTGRES_ADMIN_PASSWORD`,
`MARIADB_ADMIN_USER`, `MARIADB_ADMIN_PASSWORD`; nikdy hodnoty na příkazové řádce
ani v chatu. Nezapínat shell tracing nebo záznam terminálu se vstupy. Pokud agent
nemá bezpečný způsob předání interaktivního vstupu operátorovi, `apply` spustí
operátor ve vlastním terminálu; agent potvrzení ani hesla nepřebírá přes chat.

Všechny operace používají explicitní uložený kontext, ne aktuální kontext kubectl.
Společný skript nejprve najde Ready pod každého StatefulSetu, ověří jeho
dostupnost a pak přes `kubectl exec` provede PostgreSQL a MariaDB SQL.
Nemění Kubernetes Secrets, Services ani aplikace. Existující účty
musí být předem správcem zkontrolovány dle oddílu o oprávněních. Při částečném
selhání opakujte `apply` se stejným env. Přístupové údaje do aplikací a síťovou
dostupnost z jejich podů tento krok ještě neověřuje.

### 4. Předání a evidence

Do `database-bootstrap/worklogu.txt` zapište revizi, odsouhlasený rozsah, výsledek
a neprovedené kontroly, bez hesel. Po ověření lze hosty/porty a deploy přístupy
předat do odpovídajících GitHub secrets podle
[lokálního runbooku](local-bootstrap-runbook.md): `scripts/local-gh-secrets.py`
připraví soukromý `all.env` a příkazem `upload --repo OWNER/REPO` společně předá
secrets z `all.env` i sedm databázových variables z `bootstrap-config.json`
přes stdin do `gh`. Před prvním zápisem ověří oba vstupy; pro lokální kontrolu
bez zápisu slouží stejný příkaz s `--dry-run`.
Samotný `local-bootstrap-db-deploy.py` do GitHubu nic nenahrává. O uchování nebo bezpečném odstranění env
rozhodne operátor až po předání přístupů; automaticky se nemaže.

Následné zakládání databází a aplikačních účtů provádí
`.github/workflows/app-db-bootstrap.yaml` a bootstrap uvnitř etapových workflow.
Provozní databáze služeb už na cíli existují.

Lokální kontrola bez clusteru:

```sh
python3 scripts/test-db-deploy-bootstrap.py
python3 scripts/test-local-db-deploy-bootstrap.py
python3 scripts/test-resolve-statefulset-pod.py
bash -n scripts/ci-bootstrap-db-deploy.sh
```
