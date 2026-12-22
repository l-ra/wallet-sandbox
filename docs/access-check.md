# Kontrola přístupů

Workflow `.github/workflows/access-check.yaml` ověřuje, že požadované přístupy jsou dosažitelné a mají odpovídající oprávnění. Nestačí existence názvu secretu. Kontrola používá GitHub secrets v Actions, nenasazuje služby a tajné hodnoty nevypisuje.

Skript: `scripts/ci-access-check.sh`.

## Co se ověřuje

- Povinné secrety z [github-secrets.md](github-secrets.md): `KUBECONFIG`, přístup k cílovému serveru, hodnoty EUDIPLO a bootstrapové účty PostgreSQL i MariaDB.
- Kubernetes API je dosažitelné. Účet smí vytvářet namespace a v `edw-sbx` Secrets, pody, Deploymenty, Services, PVC a Ingress. Existují `IngressClass` `nginx` a `ClusterIssuer` `letsencrypt-issuer`.
- SSH na cílový server s dodaným klíčem uspěje.
- Z namespace `edw-sbx` se bootstrapový účet PostgreSQL přihlásí na `POSTGRES_HOST`:`POSTGRES_PORT` a má `LOGIN`, `CREATEDB` a `CREATEROLE`, bez `SUPERUSER`, `REPLICATION` a `BYPASSRLS`.
- Z namespace `edw-sbx` se bootstrapový účet MariaDB přihlásí na `MARIADB_HOST`:`MARIADB_PORT` a má `CREATE USER`, `CREATE` pro sandboxové databáze a `GRANT OPTION`, bez `SUPER`.

Chybí-li secret, běh skončí chybou se seznamem názvů. Hodnoty se nevypisují.
Když se bootstrapový účet nepřihlásí, kontrolní pod vypíše řádek `FAIL` bez hostu, hesla a výstupu klienta. Když pod skončí bez řádku `OK` nebo `FAIL`, běh vypíše jen fázi, důvod a exit kód kontejneru.

Dočasný kontrolní Secret a pody v `edw-sbx` se po kontrole mažou. Pokud namespace `edw-sbx` ještě není, kontrola ho založí, aby šlo ověřit připojení z budoucího sandboxového namespace. Helm release se neinstaluje.

## Spuštění

Ručně: workflow `Access check` (`workflow_dispatch`) z připnuté revize. Na pull requestu běží stejná kontrola. Agent workflow spouští jen na výslovný pokyn; i pak jde o Actions.

Lokálně bez clusteru:

```sh
python3 scripts/test-access-check.py
bash -n scripts/ci-access-check.sh
```
