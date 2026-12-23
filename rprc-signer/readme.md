# rprc-signer – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Služba nemá veřejný Ingress.

Upstream nemá release; image se sestaví z připnutého commitu `c0ab35cd21b59fe93567ed450e4582eb0918ed40` pro `linux/amd64` a `linux/arm64`.

Připnutá verze image je `ghcr.io/l-ra/wallet-sandbox/rprc-signer:c0ab35cd21b59fe93567ed450e4582eb0918ed40` podle [docs/versions.md](../docs/versions.md).

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh rprc-signer rprc-signer edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
