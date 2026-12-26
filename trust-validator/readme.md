# trust-validator – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Služba nemá veřejný Ingress.

Služba zůstává interní. Veřejný Ingress se nevytváří. Kontrola důvěry je `POST /trust`. Keycloak ABCA, PID Issuer a RP Verifier proto používají `http://trust-validator:8080/trust`.

Připnutá verze je `v0.2.1-alpha` podle [docs/versions.md](../docs/versions.md). Je to nejmenší vydání, které přijímá `verificationContext` `WalletProviderAttestation` a `WalletOrKeyStorageStatus` z Keycloak ABCA `0.2.3` a PID Issueru `v0.11.3`. `v0.1.0` i `v0.2.0-alpha` tato jména odmítnou jako nečitelné tělo. `v0.2.2-alpha` a novější už vyžadují Java 25. Oficiální image je jen `linux/amd64`, proto chart používá sandboxový rebuild `ghcr.io/l-ra/wallet-sandbox/trust-validator:v0.2.1-alpha` z téhož zdroje pro `linux/amd64` a `linux/arm64`.

`v0.2.1-alpha` zapne kontexty peněženky v KeyStore jen tehdy, když je nastavený LoTE nebo LoTL Wallet Providerů. Chart proto načítá už publikované seznamy `WalletProviders.jwt`, `PIDProviders.jwt`, `WRPACProviders.jwt`, `WRPRCProviders.jwt` a `PubEAAProviders.jwt` z `https://trust.sandbox.walletmap.eu/`. Bez PIDProviders LoTE trust validator kontext PID vůbec nepodporuje a verifier registrátoru odmítne prezentaci PID s chybou `X5CNotTrusted` (ověřeno živě 26. 12. 2026). Kontext `WalletOrKeyStorageStatus` bere revokační kotvu Wallet Status CA z tohoto LoTE. Truststore v Secretu `trust-validator-truststore` obsahuje Wallet Provider CA i Wallet Status CA. Heslo se do Gitu nezapisuje. Tato alpha při načtení LoTE podpis JWT neověřuje; KeyStore zůstává záložním zdrojem. `helm-install.yaml` s chartem `trust-validator` doplní Wallet Status CA do existujícího truststore, restartuje Deployment a ověří, že list Wallet Status je pro `WalletOrKeyStorageStatus` důvěryhodný. Etapa 09 se nespouští.

Image vyžaduje `trust-validator.dss.cache-location` i `trust-validator.lote.cache-location`. Chart je nastaví na `/tmp/dss-cache` a `/tmp/lote-cache`. Bez těchto hodnot proces při startu skončí. Sonda zůstává `GET /actuator/health`. Sandboxový rebuild spouští Spring Boot JAR na Eclipse Temurin 17; `/tmp` je zapisovatelný. Po Helm upgradu `helm-install.yaml` počká na rollout a ověří ABCA tvar dotazu. Pokud rollout na cíli selže, workflow vypíše stav podů a ne-tajné logy.

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh trust-validator trust-validator edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
