# rp-verifier – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Veřejný host je `rp-verifier.sandbox.walletmap.eu` s vlastním TLS secretem `rp-verifier-sandbox-tls`. Dostupnost se ověřuje přímým HTTPS requestem na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká.

Přístupový keystore patří do Secretu `rp-verifier-env`.

Kandidátní verze image `ghcr.io/eu-digital-identity-wallet/eudi-srv-verifier-endpoint:v0.12.3` není připnutá matice [#18](https://github.com/l-ra/wallet-sandbox/issues/18).

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh rp-verifier rp-verifier edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
