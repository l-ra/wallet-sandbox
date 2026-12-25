# rp-registrar-ui – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

UI registrátoru RP s backendem podle zadání v [docs/sandbox/registrator-ui.md](../docs/sandbox/registrator-ui.md) (issue #93). Veřejný host je `registrator.sandbox.walletmap.eu` s vlastním TLS secretem `registrator-sandbox-tls`.

Backend drží `hash_pid` jen v paměti session a výstupy registrace zapisuje do Secretu `eudiplo-rp-registration`. ServiceAccount má RBAC jen na tento Secret. Vypnutí zápisu: `secretWrite.enabled=false`.

Image se sestaví z `images/rp-registrar-ui/` jako `ghcr.io/l-ra/wallet-sandbox/rp-registrar-ui:0.1.0` pro `linux/amd64` a `linux/arm64`. Před instalací musí image existovat v GHCR po ručním `ghcr-publish.yaml` s volbou `rp-registrar-ui`. Instalace na cíl je `helm-install.yaml` s chartem `rp-registrar-ui`, release `rp-registrar-ui` a namespace `edw-sbx`.

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh rp-registrar-ui rp-registrar-ui edw-sbx
python3 scripts/test-rp-registrar-ui.py
```
