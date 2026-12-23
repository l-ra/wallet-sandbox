# 01 Čistá instalace EUDIPLO na sandbox.walletmap.eu

## Výsledek

Etapa 01 čistě nasadila EUDIPLO 11.2.0 v namespace `edw-sbx` na UI a API hostname z [plánu](../plan.md). Předchozí instalace na `*.apps2.r73.info` už neběží. Data, tenanty, PVC ani `MASTER_SECRET` ze starého nasazení se nemigrovaly. Nová instance začala s čistým SQLite, novým PVC a novým Secret `eudiplo-env`. Etapa 07 později tentýž release upgradovala na 11.3.0. Aktuální stav je v [shrnutí nasazení](nasazeni-shrnuti.md).

## Práce

1. Kubernetes, namespace `edw-sbx`, SSH a bootstrap účty už ověřila [kontrola přístupů](../access-check.md). Veřejná DNS jména `*.sandbox.walletmap.eu` se překládají na `hamp.r73.info`. Release, image, Ingress, PVC a navržené umístění zálohy jsou zapsané. Záloha vznikne až po schválení cesty a jen přes GitHub Actions. Předchozí data, tenanty ani `MASTER_SECRET` ze staré instalace se neobnovovaly.
2. Ověřit veřejná rozhraní přímými HTTPS requesty na hostname z [plánu](../plan.md). Na adresu Ingress ve `status.loadBalancer` se nečeká. Nasadit TLS přes cert-manager a `letsencrypt-issuer`. Wildcard se nepoužívá.
3. Ověřit, že `eudiplo/values.yaml` má `apiHost` `eudiplo-api.sandbox.walletmap.eu` a `webHost` `eudiplo.sandbox.walletmap.eu`. Chart propaguje API origin do `PUBLIC_URL` a `API_BASE_URL` a UI origin do `CORS_ORIGINS`. Nasazení patří do namespace `edw-sbx`. Release může zůstat `default`, pokud v tomto namespace nekoliduje. Před nasazením provést lint a render chartu. Instalaci na cíl spouští jen GitHub Actions (`helm-install.yaml`, chart `eudiplo`, release `default`, namespace `edw-sbx`).
4. Po prvním startu založit testovací tenant a administračního klienta. Issuer identifikátory, callbacky, QR odkazy a stavové seznamy nastavit na nové hostname. Staré adresy `*.apps2.r73.info` se nepoužívají.
5. Aktualizovat `eudiplo/readme.md` podle skutečného nasazení. Zálohu SQLite, nahraných souborů a `MASTER_SECRET` připravit až po prvním úspěšném startu nové instance.

## Skutečné nasazení

| Položka | Hodnota |
| --- | --- |
| Release | `default` v namespace `edw-sbx` |
| Image při první instalaci | `ghcr.io/eudiplo/eudiplo:11.2.0`, `ghcr.io/eudiplo/eudiplo-client:11.2.0` |
| Image po etapě 07 | `ghcr.io/eudiplo/eudiplo:11.3.0`, `ghcr.io/eudiplo/eudiplo-client:11.3.0` |
| Ingress | `eudiplo`, class `nginx`, hosty z [plánu](../plan.md) |
| TLS | certifikát pro každý host přes cert-manager a `letsencrypt-issuer` (HTTP-01). Wildcard se nepoužívá. Secrets `eudiplo-web-tls` a `eudiplo-api-tls`. |
| PVC | `eudiplo-data`, 2Gi, `local-path` |
| Záloha | `$HOME/wallet-sandbox/backups/eudiplo/` na cílovém serveru mimo cluster, v home účtu `TARGET_SERVER_USER`. Přihlašovací jméno v Gitu není, proto `$HOME`. Cesta je schválená. Vznikne jen přes GitHub Actions. |

DNS `eudiplo.sandbox.walletmap.eu` a `eudiplo-api.sandbox.walletmap.eu` jsou CNAME na `hamp.r73.info` (`188.245.185.250`). HTTP přesměruje na HTTPS. Veřejné HTTPS vrací 200 na UI, `/health`, `/api/docs` a `/docs`. Anonymní `GET /api/tenant` vrací 401. Certifikáty Let's Encrypt platí zvlášť pro každý host.

Workflow [Helm install 51093315142](https://github.com/l-ra/wallet-sandbox/actions/runs/51093315142) release `default` nainstalovalo. PVC bylo Bound, rollout obou Deploymentů prošel a certifikáty byly Ready. Ověření spadlo, protože čekalo na adresu Ingress `eudiplo`. Infrastruktura adresu ve `status.loadBalancer` nenastavuje. Kontrola proto ověřuje veřejné HTTPS requesty na hostname a na adresu Ingress nečeká. Access check potvrdil release `default` ve stavu `deployed`, revision 1.

Workflow [EUDIPLO accept 51111639082](https://github.com/l-ra/wallet-sandbox/actions/runs/51111639082) z `main` založilo tenant `sandbox` a klienta `sandbox-admin`. Client Secret je v Kubernetes Secretu `eudiplo-sandbox-tenant`; hodnota se nevypisuje. Restart gateway prošel. Po restartu HTTPS znovu vrátilo 200 a tenant zůstal dostupný. Záloha selhala, protože `/app/data/uploads` na PVC ještě neexistuje. SQLite a `MASTER_SECRET` se na cílový server nezkopírovaly.

Po opravě zálohy doběhlo workflow [EUDIPLO accept 51116348628](https://github.com/l-ra/wallet-sandbox/actions/runs/51116348628). Tenant `sandbox` zůstal, restart prošel. Adresář `uploads` na PVC zatím není. Záloha SQLite a `MASTER_SECRET` je v `$HOME/wallet-sandbox/backups/eudiplo/20261222T165851Z`. Tajné hodnoty se nevypsaly.

## Akceptace

- UI, `/health`, `/api/docs` a `/docs` odpovídají přes `https://eudiplo.sandbox.walletmap.eu` a `https://eudiplo-api.sandbox.walletmap.eu`.
- Anonymní požadavek na správu tenantů je odmítnut. Root klient se přihlásí a lze založit testovací tenant.
- Po restartu gateway zůstávají tenant, klíče a přihlášení funkční. Tenant `sandbox` a restart jsou ověřené. Záloha SQLite a `MASTER_SECRET` je v `$HOME/wallet-sandbox/backups/eudiplo/20261222T165851Z`. Adresář `uploads` na PVC zatím není. Postup obnovy nové instance je zdokumentovaný.

[Postup nasazení EUDIPLO](../../eudiplo/readme.md)
