# rp-verifier – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Veřejný host je `rp-verifier.sandbox.walletmap.eu` s vlastním TLS secretem `rp-verifier-sandbox-tls`. Dostupnost se ověřuje přímým HTTPS requestem na `GET /actuator/health`; kořen `/` přesměruje na Swagger UI. Na adresu Ingress ve `status.loadBalancer` se nečeká.

Přístupový keystore patří do Secretu `rp-verifier-keys`, hesla do `rp-verifier-env`. Client ID prefix je `x509_san_dns`. Verifier `v0.12.3` při startu vyžaduje `verifier.intendedUses`. Etapa 05 proto do `rp-verifier-env` uloží intended use `rp-verifier-1` a WRPRC: registrovaný ze Secretu `rp-verifier-registration`, pokud existuje (keystore pak vznikne z registrovaného přístupového certifikátu EJBCA, jen listový, s kontrolou SAN DNS), jinak bootstrap WRPRC podepsaný `wrprc-signer` ze `sandbox-pki`.

Připnutá verze zůstává `v0.12.3` podle [docs/versions.md](../docs/versions.md). Oficiální image je jen `linux/amd64`, proto chart používá sandboxový rebuild `ghcr.io/l-ra/wallet-sandbox/rp-verifier:v0.12.3` z téhož zdroje pro `linux/amd64` a `linux/arm64`.

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh rp-verifier rp-verifier edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
