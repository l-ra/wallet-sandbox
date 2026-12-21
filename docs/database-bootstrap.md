# Založení databázových deploy účtů

Skript `scripts/ci-bootstrap-db-deploy.sh` spouští pouze ruční workflow
`.github/workflows/db-deploy-bootstrap.yaml`. Agent workflow nespouští bez výslovného
pokynu. Z relace agenta se cluster neprohlíží ani nemění.

## Předpoklady

Správce poskytne názvy namespace, podů a kontejnerů sdílených databází. Automatické
hledání databází ani čtení jejich Kubernetes Secrets se neprovádí. V kontejneru
PostgreSQL musí být `sh` a `psql`, v MariaDB `sh` a `mariadb`. Obě databáze musí
přijímat TCP spojení na `127.0.0.1` na standardním portu. Administrátorské účty musí
mít příslušná oprávnění a možnost připojení touto cestou. Kubeconfig sám neposkytuje
SQL oprávnění; potřebuje přístup na oba pody a `pods/exec`. GitHub runner musí mít
síťový přístup ke Kubernetes API. Skript neinstaluje žádné Kubernetes prostředky,
proto nevytváří Helm chart.

### GitHub Actions variables

- `POSTGRES_NAMESPACE`, `POSTGRES_POD`, `POSTGRES_CONTAINER`
- `MARIADB_NAMESPACE`, `MARIADB_POD`, `MARIADB_CONTAINER`
- `MARIADB_ACCOUNT_HOST`: host účtu povolený pro připojení z podů sandboxu, například
  správcem potvrzená IP/maska. Nepoužívat `%` bez posouzení síťového omezení.

### GitHub secrets

- `KUBECONFIG`: obsah kubeconfigu, nikoliv cesta.
- `POSTGRES_ADMIN_USER`, `POSTGRES_ADMIN_PASSWORD`
- `MARIADB_ADMIN_USER`, `MARIADB_ADMIN_PASSWORD`
- `POSTGRES_BOOTSTRAP_PASSWORD`, `MARIADB_BOOTSTRAP_PASSWORD`: zvolit předem a
  bezpečně uložit. Každé musí mít 24–128 znaků z abecedy `A-Z a-z 0-9 _ -`.
  Skript hesla negeneruje ani neukládá zpět do GitHubu.

Administrátorská hesla nesmějí obsahovat nový řádek. Hodnoty se vkládají existujícím
`scripts/gh-secret-set.sh NÁZEV`, ne na příkazové řádce. Pro pozdější aplikační
nasazení nastavte také `POSTGRES_BOOTSTRAP_USER` a `MARIADB_BOOTSTRAP_USER` na
`wallet_sandbox_deploy` a připojovací hosty/porty podle
[github-secrets.md](github-secrets.md). Tyto připojovací adresy nelze bez znalosti
clusteru odhadovat.

## Oprávnění a opakování

PostgreSQL: `LOGIN CREATEDB CREATEROLE`, bez `SUPERUSER`, `REPLICATION` a `BYPASSRLS`.
Postup následného zakládání databází a rolí popisuje [plán](plan.md#databáze-a-bootstrap).
`CREATEROLE` je silné oprávnění, nikoliv izolace pouze na sandboxové názvy.

MariaDB: globální `CREATE USER` bez globálního `GRANT OPTION`. Databázová privilegia
s `GRANT OPTION` pouze pro názvy s doslovným prefixem `wallet_sandbox_`. Zahrnují
`CREATE` pro nové databáze a aplikační DDL/DML, nikoliv globální `SUPER`. Všechny
budoucí databáze sandboxu proto musí tento prefix používat. `CREATE USER` je
nevyhnutelně globální oprávnění. Účty aplikací nemají dostávat `GRANT OPTION`.

Jméno `wallet_sandbox_deploy` musí být vyhrazeno tomuto účelu. Skript existujícímu
účtu nastaví heslo ze stejného secretu a doplní oprávnění. Neodstraňuje dřívější
granty ani členství v rolích; existující účty proto musí před prvním použitím
zkontrolovat správce. PostgreSQL odmítne existující roli s uvedenými nebezpečnými
atributy. Nejde o univerzální nástroj pro odebírání starých oprávnění.

Oba enginy se nemění atomicky. PostgreSQL používá transakci; MariaDB DDL může při
chybě zůstat částečně provedené. Opakování se stejnými secrety doplní chybějící stav.
Změna secretu při dalším spuštění znamená změnu hesla. Chybějící vstup znamená
přeskočení bez zásahu; chyba připojení nebo SQL znamená neúspěšný běh. Výstup SQL
klientů je potlačen, protože může obsahovat heslo. Nezapínat ladicí výpisy.

## Provedení a akceptace

1. Založit issue a propojit je s PR; po review sloučit připravenou větev.
2. Správce doplní výše uvedené secrets a variables.
3. Na výslovný pokyn spustit workflow z konkrétní připnuté revize. Zapsat revizi,
   odkaz na běh a výsledek do `database-bootstrap/worklogu.txt`, bez tajných hodnot.
4. Zkontrolovat granty a připojení ze skutečného aplikačního podu. V odděleném testu
   ověřit založení a odstranění testovací databáze a aplikačního účtu pro oba enginy.
   Tento skript zatím funkční akceptaci z podů automaticky neprovádí.

Dosud nebyl cluster prohlédnut, workflow spuštěn ani účet založen. Lokální testy
používají náhradu `kubectl`; neověřují SQL proti skutečným databázím.
