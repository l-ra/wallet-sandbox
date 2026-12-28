# MCP server EUDIPLO

MCP server pro management API EUDIPLO 11.3.0 na `https://eudiplo-mcp.sandbox.walletmap.eu/mcp`. Nástroje se generují z připnutého OpenAPI snapshotu v `images/eudiplo-mcp/openapi.json`, popisy jsou anglicky. Podrobnosti, autentizace a postup nasazení jsou v `docs/sandbox/eudiplo-mcp.md`.

Image se sestaví z `images/eudiplo-mcp/` jako `ghcr.io/l-ra/wallet-sandbox/eudiplo-mcp:0.1.0` pro `linux/amd64` a `linux/arm64`. Instalace na cíl je `helm-install.yaml` s chartem `eudiplo-mcp`, release `eudiplo-mcp` a namespace `edw-sbx`.
