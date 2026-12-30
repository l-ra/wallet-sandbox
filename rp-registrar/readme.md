# rp-registrar – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Veřejný host je `rp-registry.sandbox.walletmap.eu` s vlastním TLS secretem `rp-registry-sandbox-tls`. Služba je nasazená; `https://rp-registry.sandbox.walletmap.eu/` vrací 200. Dostupnost se ověřuje přímým HTTPS requestem na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká. Databáze `wallet_sandbox_rp_registrar` a aplikační účet vznikají workflow `app-db-bootstrap.yaml`; heslo je jen v Kubernetes Secretu `rp-registrar-db`. Přihlášení vyžaduje PID z peněženky. Aktuální mezery jsou v [shrnutí nasazení](../docs/sandbox/nasazeni-shrnuti.md).

Oficiální verzovaný image není; chart čeká image sestavený z připnutého zdroje `v0.2.2` do GHCR tohoto repozitáře pro `linux/amd64` a `linux/arm64`. Upstream `GET /authentication` žádá `intended_use_id` `TEST-01`. Sandboxový image při sestavení nastaví `intended_use_id` na `rp-verifier-1`, stejně jako Secret verifieru a bootstrap WRPRC, a do CSR přístupového certifikátu přidá DNS SAN z hostu supportURI (upstream dává jen URI SAN). `imagePullPolicy` je `Always`, protože tag image zůstává `v0.2.2`. Schéma je v `schema/relying_party_reg.sql` a jde spustit opakovaně. Přístupové certifikáty vydává interní access-ca (issue #162): image při sestavení nahradí upstream EJBCA funkce delegací na `app.access_ca`, cesta `/wallet_rp/certificate` volá `POST http://access-ca:8080/v1/certificates` s DN včetně `organizationIdentifier` a SAN z CSR registrace. Bearer token čte pod ze Secretu `access-ca-auth` (klíč `token`); klientský P12 ani EJBCA údaje už registrátor nepotřebuje. Stav WRPRC bere registrátor ze země `RC` Status Listu podepisované listem pod WRPRC Status CA z revokační služby LoTE `WRPRCProviders` (upstream země `FC`, dřív sandboxová `CZ` pod PID Status CA, kterou peněženka pro stav WRPRC neověří); existující WRPRC s odkazem na zemi `CZ` zůstávají funkční. Sandboxový endpoint `POST /wallet_rp/update_support_uri` nahrazuje supportURI registrace po ověření vlastnictví podle `hash_pid`, protože upstream update supportURI neumí a záznam vzniklý s cizím supportURI by nešel opravit ani nahradit (intended use patří jemu); volá ho průvodce UI registrátoru. Nasazení je `helm-install.yaml` s chartem `rp-registrar` (po upgradu workflow v podu registrátoru vydá a hned revokuje testovací certifikát přes access-ca) nebo etapa 05, která registrátor nasadí, když Secret `access-ca-auth` existuje.

Připnutá verze image je `ghcr.io/l-ra/wallet-sandbox/rp-registrar:v0.2.2` podle [docs/versions.md](../docs/versions.md).

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh rp-registrar rp-registrar edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
