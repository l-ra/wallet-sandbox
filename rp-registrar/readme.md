# rp-registrar – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Veřejný host je `rp-registry.sandbox.walletmap.eu` s vlastním TLS secretem `rp-registry-sandbox-tls`. Dostupnost se ověřuje přímým HTTPS requestem na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká. Databáze `wallet_sandbox_rp_registrar` a aplikační účet vznikají workflow `app-db-bootstrap.yaml`; heslo je jen v Kubernetes Secretu `rp-registrar-db`.

Oficiální verzovaný image není; chart čeká image sestavený z připnutého zdroje `v0.2.2` do GHCR tohoto repozitáře.

Kandidátní verze image `ghcr.io/l-ra/wallet-sandbox/rp-registrar:v0.2.2` není připnutá matice [#18](https://github.com/l-ra/wallet-sandbox/issues/18).

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh rp-registrar rp-registrar edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
