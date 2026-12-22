# trust-validator – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Služba nemá veřejný Ingress.

Služba zůstává interní. Veřejný Ingress se nevytváří.

Připnutá verze image je `ghcr.io/eu-digital-identity-wallet/eudi-srv-trust-validator:v0.1.0` podle [docs/versions.md](../docs/versions.md). Tato stabilní verze načítá důvěru z Java KeyStore, ne z LoTE JWT. Truststore s Wallet Provider CA vzniká ve workflow etapy 03 jako Secret `trust-validator-truststore`. Heslo se do Gitu nezapisuje.

Image `v0.1.0` vyžaduje `trust-validator.dss.cache-location`. Chart ho nastaví na `/tmp/dss-cache` přes `TRUST_VALIDATOR_DSS_CACHE_LOCATION`. Bez této hodnoty proces při startu skončí a rollout nedosáhne Ready. Sonda zůstává `GET /actuator/health`. Image běží jako uživatel `1002:1001`, `/tmp` je v image zapisovatelný a lokální běh se stejnou konfigurací chartu vrátí na `/actuator/health` stav `UP`. Pokud rollout na cíli přesto selže, workflow vypíše stav podů a ne-tajné logy.

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh trust-validator trust-validator edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
