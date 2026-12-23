# ejbca – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Služba nemá veřejný Ingress. Databáze `wallet_sandbox_ejbca` a aplikační účet vznikají workflow `app-db-bootstrap.yaml`; heslo je jen v Kubernetes Secretu `ejbca-db`.

Správa EJBCA zůstává interní. Veřejný Ingress se nevytváří. Služba poslouchá HTTP 8080 a HTTPS 8443; registrátor používá HTTPS 8443. Chart drží `TLS_SETUP_ENABLED=simple`, aby první start nevypsal SuperAdmin P12 do logu. REST, CA `PID Issuer CA - CZ 02` a profily `WRPAC` nastaví ruční workflow `ejbca-registrar-p12.yaml` přes CLI v podu.

Připnutá verze image je `keyfactor/ejbca-ce:9.6.3` podle [docs/versions.md](../docs/versions.md).

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh ejbca ejbca edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
