# rp-registrar – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Veřejný host je `rp-registry.sandbox.walletmap.eu` s vlastním TLS secretem `rp-registry-sandbox-tls`. Služba je nasazená; `https://rp-registry.sandbox.walletmap.eu/` vrací 200. Dostupnost se ověřuje přímým HTTPS requestem na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká. Databáze `wallet_sandbox_rp_registrar` a aplikační účet vznikají workflow `app-db-bootstrap.yaml`; heslo je jen v Kubernetes Secretu `rp-registrar-db`. Přihlášení vyžaduje PID z peněženky. Aktuální mezery jsou v [shrnutí nasazení](../docs/sandbox/nasazeni-shrnuti.md).

Oficiální verzovaný image není; chart čeká image sestavený z připnutého zdroje `v0.2.2` do GHCR tohoto repozitáře pro `linux/amd64` a `linux/arm64`. Upstream `GET /authentication` žádá `intended_use_id` `TEST-01`. Sandboxový image při sestavení nastaví `intended_use_id` na `rp-verifier-1`, stejně jako Secret verifieru a bootstrap WRPRC, a do CSR přístupového certifikátu přidá DNS SAN z hostu supportURI (upstream dává jen URI SAN). `imagePullPolicy` je `Always`, protože tag image zůstává `v0.2.2`. Schéma je v `schema/relying_party_reg.sql` a jde spustit opakovaně. EJBCA REST volá přes `CA_HOST=ejbca:8443`. Klientský P12 patří do Secretu `rp-registrar-ejbca` (`client.p12`, `management-ca.pem`). Heslo P12 a údaje EJBCA uživatele patří do Secretu `rp-registrar-env`. Tyto Secrets umí zapsat ruční workflow `ejbca-registrar-p12.yaml`; registrátor se nasadí až následným během `stage-05.yaml`.

Připnutá verze image je `ghcr.io/l-ra/wallet-sandbox/rp-registrar:v0.2.2` podle [docs/versions.md](../docs/versions.md).

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh rp-registrar rp-registrar edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
