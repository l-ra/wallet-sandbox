# status-list – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Veřejný host je `status.sandbox.walletmap.eu` s vlastním TLS secretem `status-sandbox-tls`. Dostupnost se ověřuje přímým HTTPS requestem na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká.

Připnutý image tag je `0.10.0` (bez prefixu `v`). Compose PID Issueru `v0.11.3` stále staví status list `v0.9.0`. API klíč a konfigurace patří do Secretu `status-list-config`, podpisové klíče do `status-list-keys`. Země `CZ` podepisuje `pid-status` pro PID Issuer. Země `WS` podepisuje list `wallet-status` vydaný Wallet Status CA; Wallet Provider bere stav z této země. Země `RC` podepisuje list `wrprc-status` vydaný WRPRC Status CA; registrátor z ní bere stav WRPRC, protože revokační služba LoTE `WRPRCProviders` nese WRPRC Status CA. Status List `0.10.0` podepisuje podle země, ne podle doctype, proto PID a stav peněženky nesdílejí jeden podpis. Veřejný Ingress zveřejňuje jen čtecí cesty. Zápis `/take` a `/set` vyžaduje `X-Api-Key` a zůstává uvnitř clusteru. `helm-install.yaml` s chartem `status-list` doplní chybějící Wallet Status i WRPRC Status list do `sandbox-pki`, zapíše klíče `CZ`, `WS` i `RC`, doplní země `WS` a `RC` do existující konfigurace bez změny API klíče, restartuje Deployment a ověří živé JWT všech tří zemí včetně vydavatele listu země `RC`.

Připnutá verze image je `ghcr.io/eu-digital-identity-wallet/eudi-srv-statuslist-py:0.10.0` podle [docs/versions.md](../docs/versions.md).

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh status-list status-list edw-sbx
```

Host a port databáze se při instalaci doplní z GitHub secrets `POSTGRES_HOST`/`POSTGRES_PORT` nebo `MARIADB_HOST`/`MARIADB_PORT`. Tajné hodnoty do values nepatří.
