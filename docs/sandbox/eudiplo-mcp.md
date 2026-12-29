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

## OAuth 2.1 a připojení do ChatGPT

Od verze 0.2.0 je MCP server zároveň OAuth 2.1 resource serverem i minimálním authorization serverem podle MCP authorization spec, aby šel připojit jako konektor do cloudového ChatGPT. Statický bearer token dál funguje pro klienty, kteří ho umí poslat.

- Protected Resource Metadata (RFC 9728): `GET /.well-known/oauth-protected-resource` (i varianta `/.well-known/oauth-protected-resource/mcp`) vrací `resource` `https://eudiplo-mcp.sandbox.walletmap.eu/mcp`, `authorization_servers` a scope `mcp`.
- Neautorizovaný požadavek na `/mcp` vrací 401 s hlavičkou `WWW-Authenticate: Bearer resource_metadata="https://eudiplo-mcp.sandbox.walletmap.eu/.well-known/oauth-protected-resource", scope="mcp"`.
- Authorization server metadata: `GET /.well-known/oauth-authorization-server` s endpointy `/oauth/authorize`, `/oauth/token` a `/oauth/register`.
- Dynamic client registration (RFC 7591): `POST /oauth/register` přijme `redirect_uris` (jen https, případně http://localhost) a vydá veřejného klienta bez secretu; registrace klientů a autorizační kódy žijí jen v paměti procesu, po restartu se klient registruje znovu.
- Authorization code flow s povinným PKCE S256 a resource indicatorem (RFC 8707): authorize stránka žádá operátorský token (stejná hodnota jako statický bearer token ze Secretu `eudiplo-mcp-auth`), po schválení přesměruje zpět s jednorázovým kódem (platnost 5 minut). Od verze 0.2.1 authorize (GET i POST) ověřuje, že `client_id` je v registru dynamické registrace a `redirect_uri` přesně odpovídá registrované adrese; při nesouladu vrací chybovou odpověď bez přesměrování (RFC 6749 §4.1.2.1) a formulář ukazuje jméno klienta a host redirect adresy, aby operátor poznal příjemce kódu.
- Token endpoint vydává JWT access token (HS256, platnost 1 hodina, `aud` je resource URL, scope `mcp`) a refresh token (platnost 30 dní). Podpisový klíč je odvozený z operátorského tokenu, takže tokeny přežijí restart služby; JWKS se nepublikuje, tokeny ověřuje jen samotná služba.
- Připojení v ChatGPT: přidat MCP konektor s URL `https://eudiplo-mcp.sandbox.walletmap.eu/mcp` a autentizací OAuth; ChatGPT si klienta zaregistruje samo, přesměruje na authorize stránku sandboxu, operátor zadá token ze Secretu a schválí. Žádný client id ani secret se ručně nevyplňuje.

Omezení: jeden scope `mcp` pro všechny nástroje včetně mazacích, žádní per-klient uživatelé ani revokace jednotlivých tokenů; zneplatnění všech OAuth tokenů i statického přístupu znamená rotaci tokenu v Secretu `eudiplo-mcp-auth` a restart služby.
