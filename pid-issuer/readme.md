# pid-issuer – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Veřejný host je `pid.sandbox.walletmap.eu` s vlastním TLS secretem `pid-sandbox-tls`. Dostupnost se ověřuje přímým HTTPS requestem na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká. Databáze `wallet_sandbox_pid_issuer` a aplikační účet vznikají workflow `app-db-bootstrap.yaml`; heslo je jen v Kubernetes Secretu `pid-issuer-db`.

Veřejné issuer ID je `https://pid.sandbox.walletmap.eu`. `ISSUER_TRUST_SERVICE_URL` je `http://trust-validator:8080/trust`, protože PID Issuer `v0.11.3` posílá POST na tuto URL beze změny cesty. Chart nastavuje `ISSUER_PID_SD_JWT_VC_NOTUSEBEFORE=PT0S`. Upstream `v0.11.3` má výchozí `issuer.pid.sd_jwt_vc.notUseBefore=PT20S` a do SD-JWT zapíše `nbf` jen pro kladnou dobu. `PT0S` proto `nbf` vynechá a Wallet Core může doklad přijmout hned při vydání. Po upgradu `helm-install.yaml` ověří živou hodnotu `ISSUER_PID_SD_JWT_VC_NOTUSEBEFORE`. Tajné hodnoty se nevypisují. Keystore patří do Secretu `pid-issuer-keys`, hesla, klientské údaje a `ISSUER_WRPRC` do `pid-issuer-env`. Schéma je v `schema/V1.sql`. Demo keystore z upstream compose do Gitu nepatří. PID Issuer `v0.11.3` bez `ISSUER_WRPRC` nenastartuje. Etapa 04 uloží bootstrap WRPRC; etapa 05 ho nahradí po registraci. Aliasy `access-certificate` a `issuance` obsahují jen listový certifikát, bez vydávající CA, aby podepsaná metadata `x5c` a doklady `x5chain` publikovaly jeden certifikát. Peněženka ověřuje ten list PKIX proti CA v LoTE. Šifrovací aliasy v keystore musí mít KeyUsage `keyAgreement`. Veřejná metadata issueru jsou výchozí podepsaný JWT; JSON vrátí požadavek s `Accept: application/json`. Pokud existující keystore ještě nese vydávající CA, další běh `stage-04.yaml` Secret `pid-issuer-keys` založí znovu a PID Issuer restartuje.

Připnutá verze zůstává `v0.11.3` podle [docs/versions.md](../docs/versions.md). Oficiální image je jen `linux/amd64`, proto chart používá sandboxový rebuild `ghcr.io/l-ra/wallet-sandbox/pid-issuer:v0.11.3` z téhož zdroje pro `linux/amd64` a `linux/arm64`.

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh pid-issuer pid-issuer edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
