# keycloak – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Veřejný host je `idp.sandbox.walletmap.eu` s vlastním TLS secretem `idp-sandbox-tls`. Dostupnost se ověřuje přímým HTTPS requestem na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká. Databáze `wallet_sandbox_keycloak` a aplikační účet vznikají workflow `app-db-bootstrap.yaml`; heslo je jen v Kubernetes Secretu `keycloak-db`.

Image se sestaví z `images/keycloak-abca/` (Keycloak 26.8.4-1 a ABCA 0.2.3) pro `linux/amd64` a `linux/arm64`. Sestavení image zapíná `--health-enabled=true --db=postgres --features=dpop,passkeys`, aby runtime start s `--optimized` znovu nepřestavoval image. Probe chartu čtou `/health/started`, `/health/ready` a `/health/live` na management portu 9000. Limit paměti je 1Gi, protože Keycloak počítá heap jako podíl limitu a minimum uvádí 750 MB. `imagePullPolicy` je `Always`, protože tag image zůstává stejný. Správcovské heslo patří do Secretu `keycloak-admin`. Import realmu je v `realms/pid-issuer-realm-realm.json` bez uživatelů a bez klientských secretů. Klient `eudiw-abca` má `trustValidator.serviceUrl` `http://trust-validator:8080/trust`. `--import-realm` existující realm nepřepisuje; po upgradu chartu `helm-install.yaml` srovná živý atribut klienta. Syntetické osoby popisuje `persons.json`; hesla vznikají až ve workflow etapy 04.

Připnutá verze image je `ghcr.io/l-ra/wallet-sandbox/keycloak-abca:0.2.3-kc26.8.4-1` podle [docs/versions.md](../docs/versions.md).

Hesla správce a syntetických osob operátor na svém stroji vypíše skriptem `scripts/local-print-keycloak-passwords.py`. Potřebuje `kubectl` a vlastní kubeconfig; výchozí soubor je `$HOME/.kube/config`, případně cesta v `KUBECONFIG`. Namespace je `edw-sbx`. Výstup je tajný: hodnoty nepatří do chatu, issues, PR ani logů. Agent skript proti clusteru nespouští.

```sh
python3 scripts/local-print-keycloak-passwords.py
```

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh keycloak keycloak edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
