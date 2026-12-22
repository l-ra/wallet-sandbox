# wallet-provider – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Veřejný host je `wallet-provider.sandbox.walletmap.eu` s vlastním TLS secretem `wallet-provider-sandbox-tls`. Dostupnost se ověřuje přímým HTTPS requestem na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká. Databáze `wallet_sandbox_wallet_provider` a aplikační účet vznikají workflow `app-db-bootstrap.yaml`; heslo je jen v Kubernetes Secretu `wallet-provider-db`.

Veřejná adresa je `https://wallet-provider.sandbox.walletmap.eu`. Podpisový keystore patří do Secretu `wallet-provider-keys`, hesla do `wallet-provider-env`. Klientské ID je `eudiw-abca`. Schéma je v `schema/V1.sql`.

Připnutá verze image je `ghcr.io/eu-digital-identity-wallet/eudi-srv-wallet-provider:v0.2.2` podle [docs/versions.md](../docs/versions.md).

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh wallet-provider wallet-provider edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
