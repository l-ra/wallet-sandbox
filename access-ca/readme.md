# access-ca

Lehká CA pro přístupové certifikáty (WRPAC), podřízená pod bootstrap
Wallet Sandbox WRPAC CA. Veřejně na
`https://access-ca.sandbox.walletmap.eu` běží jen health, certifikát CA
a CRL; vydávání a revokace jsou interní API `http://access-ca:8080/v1/...`
s bearer tokenem ze Secretu `access-ca-auth`. Podrobnosti, tvar API
a postup nasazení jsou v `docs/sandbox/access-ca.md`.

Image se sestaví z `images/access-ca/` jako
`ghcr.io/l-ra/wallet-sandbox/access-ca:0.1.0` pro `linux/amd64`
a `linux/arm64`. Instalace na cíl je `helm-install.yaml` s chartem
`access-ca`, release `access-ca` a namespace `edw-sbx`; workflow před
Helmem založí Secrety `access-ca` a `access-ca-auth` a po nasazení
ověří health, CRL i vydání a revokaci testovacího certifikátu.
