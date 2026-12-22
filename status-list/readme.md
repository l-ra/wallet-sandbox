# status-list – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Veřejný host je `status.sandbox.walletmap.eu` s vlastním TLS secretem `status-sandbox-tls`. Dostupnost se ověřuje přímým HTTPS requestem na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká.

Kandidát image je tag `0.10.0` (bez prefixu `v`). Compose PID Issueru `v0.11.3` stále staví status list `v0.9.0`. API klíč a podpisové klíče patří do Secretu; zápisové cesty `/take` a `/set` vyžadují `X-Api-Key`.

Kandidátní verze image `ghcr.io/eu-digital-identity-wallet/eudi-srv-statuslist-py:0.10.0` není připnutá matice [#18](https://github.com/l-ra/wallet-sandbox/issues/18).

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh status-list status-list edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
