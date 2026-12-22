# ejbca – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Služba nemá veřejný Ingress. Databáze `wallet_sandbox_ejbca` a aplikační účet vznikají workflow `app-db-bootstrap.yaml`; heslo je jen v Kubernetes Secretu `ejbca-db`.

Správa EJBCA zůstává interní. Veřejný Ingress se nevytváří.

Kandidátní verze image `keyfactor/ejbca-ce:9.6.3` není připnutá matice [#18](https://github.com/l-ra/wallet-sandbox/issues/18).

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh ejbca ejbca edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
