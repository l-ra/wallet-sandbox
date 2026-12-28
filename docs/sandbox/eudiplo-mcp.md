# MCP server pro EUDIPLO

MCP server zpřístupňuje celé management API EUDIPLO 11.3.0 modelům jako nástroje protokolu Model Context Protocol. Běží na `https://eudiplo-mcp.sandbox.walletmap.eu/mcp` (streamable HTTP, JSON-RPC POST), zdravotní kontrola je na `/health`.

## Nástroje

Nástroje se generují z připnutého OpenAPI snapshotu `images/eudiplo-mcp/openapi.json` (stažený z `https://eudiplo-api.sandbox.walletmap.eu/api/docs-json`). Každá ze 180 operací je jeden nástroj: anglický popis s oblastí (Issuer, Verifier, Session, Key Chain, Tenant, Client, Secrets, Trust, EUDI Hub, status listy a další), HTTP operace, vstupní schéma odvozené z parametrů a těla požadavku, příklad argumentů a MCP anotace `readOnlyHint`, `destructiveHint`, `idempotentHint`. Mazací a revokační operace jsou v popisu označené jako DESTRUCTIVE. Při aktualizaci EUDIPLO se snapshot obnoví a verze image zvýší.

## Autentizace

MCP endpoint vyžaduje hlavičku `Authorization: Bearer <token>`. Token je v Kubernetes Secretu `eudiplo-mcp-auth` (klíč `token`) v namespace `edw-sbx`; workflow `helm-install.yaml` ho při prvním nasazení založí, hodnotu nikde nevypisuje. Operátor si ho přečte vlastním kubectl přístupem. Vůči EUDIPLO se server přihlašuje OAuth2 client credentials klientem tenantu `sandbox` ze Secretu `eudiplo-sandbox-tenant` (klíče `CLIENT_ID`, `CLIENT_SECRET`). Tajné hodnoty nepatří do Gitu, chatu ani logů; server loguje jen metodu a cestu bez query.

Nástroje umí i zápisové a mazací operace včetně správy secretů a klíčů. Token proto patří jen důvěryhodným modelům a klientům; výsledky nástrojů mohou obsahovat osobní údaje a citlivý materiál a nesmí se logovat.

## Připojení klienta

MCP klient se připojí na URL `https://eudiplo-mcp.sandbox.walletmap.eu/mcp` transportem streamable HTTP a bearer tokenem ze Secretu. Server podporuje `initialize`, `ping`, `tools/list` a `tools/call` bez session stavu.

## Nasazení a ověření

Image se publikuje workflow `ghcr-publish.yaml` s volbou `eudiplo-mcp`, nasazení workflow `helm-install.yaml` s chartem `eudiplo-mcp`, release `eudiplo-mcp`, namespace `edw-sbx`. Workflow před instalací připraví Secret s tokenem a po rolloutu ověří živé MCP: initialize, počet nástrojů 180 a read-only volání `app_controller_get_version`, aniž by vypsalo token. Lokální mock test je `scripts/test-eudiplo-mcp.py`.
