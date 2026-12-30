# rp-registrar-ui – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

UI registrátoru RP s backendem podle zadání v [docs/sandbox/registrator-ui.md](../docs/sandbox/registrator-ui.md) (issue #93). Veřejný host je `registrator.sandbox.walletmap.eu` s vlastním TLS secretem `registrator-sandbox-tls`.

Backend drží `hash_pid` v paměti session a výstupy registrace zapisuje do Secretu `eudiplo-rp-registration`, u šablony verifieru do `rp-verifier-registration`. ServiceAccount má RBAC jen na tyto dva Secrety. Vypnutí zápisu: `secretWrite.enabled=false`.

Pod cestou `/hub` běží hub-kompatibilní shim pro EUDIPLO (issue #101): EUDIPLO s `EUDI_HUB_API_URL=https://registrator.sandbox.walletmap.eu/hub` registruje přímo proti registrátoru, tokenem je `hash_pid` operátora z UI. CSR přístupového certifikátu shim podepisuje přes interní access-ca (issue #162): DN včetně `organizationIdentifier=EORCZ-CZ-SANDBOX-001` doplní access-ca podle registrace, SAN nese host EUDIPLO a revokace jde přes access-ca. Bearer token čte pod ze Secretu `access-ca-auth` (`hubShim.*` ve values), bez něj CSR endpoint vrací 501. Prázdné claims v credential issuance/requestu shim doplní z konfigurace dokladu v EUDIPLO (`GET /api/issuer/credentials`, `fields[].path`) read-only klientem `registrar-shim-readonly` jen s rolí `issuance:read`; jeho Secret `rp-registrar-ui-eudiplo` idempotentně zajišťuje provisioning v `helm-install.yaml` před helm upgradem (jen `edw-sbx`) a ověří čtení i odmítnutí zápisu (403). Bez credentials nebo při nedostupnosti EUDIPLO shim použije zástupný claim. Podrobnosti a omezení: [docs/sandbox/registrator-ui.md](../docs/sandbox/registrator-ui.md).

Image se sestaví z `images/rp-registrar-ui/` jako `ghcr.io/l-ra/wallet-sandbox/rp-registrar-ui:0.3.21` pro `linux/amd64` a `linux/arm64`. Před instalací musí image existovat v GHCR po ručním `ghcr-publish.yaml` s volbou `rp-registrar-ui`. Instalace na cíl je `helm-install.yaml` s chartem `rp-registrar-ui`, release `rp-registrar-ui` a namespace `edw-sbx`.

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh rp-registrar-ui rp-registrar-ui edw-sbx
python3 scripts/test-rp-registrar-ui.py
```
