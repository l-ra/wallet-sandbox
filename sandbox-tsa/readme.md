# sandbox-tsa – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Služba nemá veřejný Ingress. RC signer ji volá interně jako `http://sandbox-tsa:3161`. Certifikát a klíč TSA patří do Secretu `sandbox-tsa`.

Image je `ghcr.io/l-ra/wallet-sandbox/sandbox-tsa:0.1.0` pro `linux/amd64` a `linux/arm64`.

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh sandbox-tsa sandbox-tsa edw-sbx
```
