# trust-validator – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Služba nemá veřejný Ingress.

Služba zůstává interní. Veřejný Ingress se nevytváří. Kontrola důvěry je `POST /trust`. Keycloak ABCA, PID Issuer a RP Verifier proto používají `http://trust-validator:8080/trust`.

Připnutá verze zůstává `v0.1.0` podle [docs/versions.md](../docs/versions.md). Oficiální image je jen `linux/amd64`, proto chart používá sandboxový rebuild `ghcr.io/l-ra/wallet-sandbox/trust-validator:v0.1.0` z téhož zdroje pro `linux/amd64` a `linux/arm64`. Tato stabilní verze načítá důvěru z Java KeyStore, ne z LoTE JWT. Truststore s Wallet Provider CA vzniká ve workflow etapy 03 jako Secret `trust-validator-truststore`. Heslo se do Gitu nezapisuje.

Image `v0.1.0` vyžaduje `trust-validator.dss.cache-location`. Chart ho nastaví na `/tmp/dss-cache` přes `TRUST_VALIDATOR_DSS_CACHE_LOCATION`. Bez této hodnoty proces při startu skončí a rollout nedosáhne Ready. Sonda zůstává `GET /actuator/health`. Sandboxový rebuild spouští Spring Boot JAR na Eclipse Temurin 17; `/tmp` je zapisovatelný. Pokud rollout na cíli selže, workflow vypíše stav podů a ne-tajné logy.

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh trust-validator trust-validator edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
