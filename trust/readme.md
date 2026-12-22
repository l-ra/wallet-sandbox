# trust – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Veřejný host je `trust.sandbox.walletmap.eu` s vlastním TLS secretem `trust-sandbox-tls`. Dostupnost se ověřuje přímým HTTPS requestem na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká.

Obsah LoTE doplní etapa 03 na PVC. Chart jen publikuje host `trust.sandbox.walletmap.eu`.

Připnutá verze image je `nginxinc/nginx-unprivileged:1.30.6-alpine` podle [docs/versions.md](../docs/versions.md).

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh trust trust edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
