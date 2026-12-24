# wallet-provider – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Veřejný host je `wallet-provider.sandbox.walletmap.eu` s vlastním TLS secretem `wallet-provider-sandbox-tls`. Dostupnost se ověřuje přímým HTTPS requestem na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká. Databáze `wallet_sandbox_wallet_provider` a aplikační účet vznikají workflow `app-db-bootstrap.yaml`; heslo je jen v Kubernetes Secretu `wallet-provider-db`.

Veřejná adresa je `https://wallet-provider.sandbox.walletmap.eu`. Podpisový keystore patří do Secretu `wallet-provider-keys`, hesla do `wallet-provider-env`. Alias `wallet-provider` se importuje jen s listovým certifikátem, bez vydávající CA, aby Wallet Instance Attestation publikovala `x5c` délky 1. Trust Validator a Keycloak ABCA ověřují ten list PKIX proti Wallet Provider CA; řetězec, který CA obsahuje, Java PKIX proti téže kotvě odmítne. Pokud už Secret `wallet-provider-keys` existuje a alias ještě nese vydávající CA, `helm-install.yaml` s chartem `wallet-provider` keystore založí znovu, Deployment restartuje a ověří list. Klientské ID je `eudiw-abca`. Schéma je v `schema/V1.sql` a jde ho použít opakovaně.

Wallet Provider `v0.2.2` načítá konfiguraci přes Hoplite jen z prostředí. Povinné jsou `WALLETINSTANCEATTESTATION_WALLETNAME`, `WALLETINSTANCEATTESTATION_WALLETVERSION`, `WALLETINSTANCEATTESTATION_WALLETSOLUTIONCERTIFICATIONINFORMATION` a `KEYATTESTATION_CERTIFICATION`. Chart je nastaví na sandboxové hodnoty; certifikace klíčového úložiště odkazuje na veřejnou adresu Wallet Provideru. Stav klientské atestace a key attestation bere ze Status Listu země `WS`, kterou podepisuje Wallet Status list. PID Issuer zůstává na zemi `CZ` a podpisu `pid-status`.

Připnutá verze zůstává `v0.2.2` podle [docs/versions.md](../docs/versions.md). Oficiální image je jen `linux/amd64`, proto chart používá sandboxový rebuild `ghcr.io/l-ra/wallet-sandbox/wallet-provider:v0.2.2` z téhož zdroje pro `linux/amd64` a `linux/arm64`.

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh wallet-provider wallet-provider edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
