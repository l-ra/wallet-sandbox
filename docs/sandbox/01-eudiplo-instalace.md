# 01 Čistá instalace EUDIPLO na sandbox.walletmap.eu

## Výsledek

EUDIPLO 11.2.0 je čistě nasazené v namespace `edw-sbx` a veřejně dostupné na UI a API hostname z [plánu](../plan.md). Předchozí instalace na `*.apps2.r73.info` už neběží. Data, tenanty, PVC ani `MASTER_SECRET` ze starého nasazení se nemigrovaly. Nová instance začala s čistým SQLite, novým PVC a novým Secret `eudiplo-env`.

## Práce

1. Kubernetes, namespace `edw-sbx`, SSH a bootstrap účty už ověřila [kontrola přístupů](../access-check.md). Veřejná DNS jména `*.sandbox.walletmap.eu` se překládají na `hamp.r73.info`. Release, image, Ingress, PVC a navržené umístění zálohy jsou zapsané. Záloha vznikne až po schválení cesty a jen přes GitHub Actions. Předchozí data, tenanty ani `MASTER_SECRET` ze staré instalace se neobnovovaly.
2. Ověřit, že DNS jména služeb v [plánu](../plan.md) směřují na Ingress clusteru. Nasadit TLS přes cert-manager a `letsencrypt-issuer`. Pokud se zvolí jeden wildcard certifikát, použít ACME DNS-01.
3. Ověřit, že `eudiplo/values.yaml` má `apiHost` `eudiplo-api.sandbox.walletmap.eu` a `webHost` `eudiplo.sandbox.walletmap.eu`. Chart propaguje API origin do `PUBLIC_URL` a `API_BASE_URL` a UI origin do `CORS_ORIGINS`. Nasazení patří do namespace `edw-sbx`. Release může zůstat `default`, pokud v tomto namespace nekoliduje. Před nasazením provést lint a render chartu. Instalaci na cíl spouští jen GitHub Actions (`helm-install.yaml`, chart `eudiplo`, release `default`, namespace `edw-sbx`).
4. Po prvním startu založit testovací tenant a administračního klienta. Issuer identifikátory, callbacky, QR odkazy a stavové seznamy nastavit na nové hostname. Staré adresy `*.apps2.r73.info` se nepoužívají.
5. Aktualizovat `eudiplo/readme.md` podle skutečného nasazení. Zálohu SQLite, nahraných souborů a `MASTER_SECRET` připravit až po prvním úspěšném startu nové instance.

## Skutečné nasazení

| Položka | Hodnota |
| --- | --- |
| Release | `default` v namespace `edw-sbx` |
| Image | `ghcr.io/eudiplo/eudiplo:11.2.0`, `ghcr.io/eudiplo/eudiplo-client:11.2.0` |
| Ingress | `eudiplo`, class `nginx`, hosty z [plánu](../plan.md) |
| TLS | certifikát pro každý host přes cert-manager a `letsencrypt-issuer` (HTTP-01). Wildcard se nepoužívá. Secrets `eudiplo-web-tls` a `eudiplo-api-tls`. |
| PVC | `eudiplo-data`, 2Gi, `local-path` |
| Záloha | návrh `$HOME/wallet-sandbox/backups/eudiplo/` na cílovém serveru mimo cluster, v home účtu `TARGET_SERVER_USER`. Přihlašovací jméno v Gitu není, proto `$HOME`. Čeká na schválení. Vznikne až po prvním startu a jen přes GitHub Actions. |

DNS `eudiplo.sandbox.walletmap.eu` a `eudiplo-api.sandbox.walletmap.eu` jsou CNAME na `hamp.r73.info` (`188.245.185.250`). HTTP přesměruje na HTTPS. Veřejné HTTPS vrací 200 na UI, `/health`, `/api/docs` a `/docs`. Anonymní `GET /api/tenant` vrací 401. Certifikáty Let's Encrypt platí zvlášť pro každý host.

Workflow [Helm install 51093315142](https://github.com/l-ra/wallet-sandbox/actions/runs/51093315142) release `default` nainstalovalo. PVC bylo Bound, rollout obou Deploymentů prošel a certifikáty byly Ready. Ověření spadlo, protože Ingress `eudiplo` ještě neměl adresu. Workflow proto nedokončilo kontrolu DNS vůči Ingress, HTTPS ani přihlášení root klienta. Access check později potvrdil release `default` ve stavu `deployed`, revision 1. Ingress `eudiplo` adresu ve `status.loadBalancer` stále nemá. Kontrola v `scripts/ci-eudiplo-verify.sh` na adresu Ingress čeká až 5 minut. Když adresa ani potom není, ověří překlad veřejných hostů a pokračuje HTTPS. Založení testovacího tenantu, restart gateway a záloha zůstávají otevřené, dokud k nim není rozhodnutí.

## Akceptace

- UI, `/health`, `/api/docs` a `/docs` odpovídají přes `https://eudiplo.sandbox.walletmap.eu` a `https://eudiplo-api.sandbox.walletmap.eu`.
- Anonymní požadavek na správu tenantů je odmítnut. Root klient se přihlásí a lze založit testovací tenant.
- Po restartu gateway zůstávají tenant, klíče a přihlášení funkční. Záloha a postup obnovy nové instance jsou zdokumentované.

[Postup nasazení EUDIPLO](../../eudiplo/readme.md)
