# rprc-signer – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Služba nemá veřejný Ingress.

RC signer při startu načte certifikát TSA z cesty `TIMESTAMP_AUTHORITY_CERTIFICATE_FILEPATH`. Chart proto mountuje `tsa.crt` ze Secretu `sandbox-tsa` a nastaví `TIMESTAMP_AUTHORITY_URL=http://sandbox-tsa:3161` a `TIMESTAMP_AUTHORITY_SUPPORTED_DIGEST_ALGS=2.16.840.1.101.3.4.2.1`. Interní TSA nasazuje chart `sandbox-tsa`.

Upstream nemá release; image se sestaví z připnutého commitu `c0ab35cd21b59fe93567ed450e4582eb0918ed40` pro `linux/amd64` a `linux/arm64`.

Připnutá verze image je `ghcr.io/l-ra/wallet-sandbox/rprc-signer:c0ab35cd21b59fe93567ed450e4582eb0918ed40` podle [docs/versions.md](../docs/versions.md).

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh rprc-signer rprc-signer edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
