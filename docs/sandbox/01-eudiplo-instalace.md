# 01 Čistá instalace EUDIPLO na sandbox.walletmap.eu

## Výsledek

EUDIPLO 11.2.0 je čistě nasazené v namespace `edw-sbx` a dostupné na UI a API hostname z [plánu](../plan.md). Předchozí instalace na `*.apps2.r73.info` už neběží. Data, tenanty, PVC ani `MASTER_SECRET` ze starého nasazení se nemigrují. Nová instance začíná s čistým SQLite, novým PVC a novým Secret `eudiplo-env`. Instance na cíli zatím neběží.

## Práce

1. Kubernetes, namespace `edw-sbx`, SSH a bootstrap účty už ověřila [kontrola přístupů](../access-check.md). Veřejná DNS jména `*.sandbox.walletmap.eu` se překládají. HTTP vrací 404 a HTTPS zatím nemá certifikát. Zapsat plánovaný release, verze image, Ingress, PVC a umístění zálohy. Zálohu připravit až po prvním startu nové instance. Předchozí data, tenanty ani `MASTER_SECRET` ze staré instalace se neobnovují.
2. Ověřit, že DNS jména služeb v [plánu](../plan.md) směřují na Ingress clusteru. Nasadit TLS přes cert-manager a `letsencrypt-issuer`. Pokud se zvolí jeden wildcard certifikát, použít ACME DNS-01.
3. Ověřit, že `eudiplo/values.yaml` má `apiHost` `eudiplo-api.sandbox.walletmap.eu` a `webHost` `eudiplo.sandbox.walletmap.eu`. Chart propaguje API origin do `PUBLIC_URL` a `API_BASE_URL` a UI origin do `CORS_ORIGINS`. Nasazení patří do namespace `edw-sbx`. Release může zůstat `default`, pokud v tomto namespace nekoliduje. Před nasazením provést lint a render chartu. Instalaci na cíl spouští jen GitHub Actions (`helm-install.yaml`, chart `eudiplo`, release `default`, namespace `edw-sbx`).
4. Po prvním startu založit testovací tenant a administračního klienta. Issuer identifikátory, callbacky, QR odkazy a stavové seznamy nastavit na nové hostname. Staré adresy `*.apps2.r73.info` se nepoužívají.
5. Aktualizovat `eudiplo/readme.md` podle skutečného nasazení. Zálohu SQLite, nahraných souborů a `MASTER_SECRET` připravit až po prvním úspěšném startu nové instance.

## Plán před nasazením

| Položka | Hodnota |
| --- | --- |
| Release | `default` v namespace `edw-sbx` |
| Image | `ghcr.io/eudiplo/eudiplo:11.2.0`, `ghcr.io/eudiplo/eudiplo-client:11.2.0` |
| Ingress | `eudiplo`, class `nginx`, hosty z [plánu](../plan.md) |
| TLS | certifikát pro každý host přes cert-manager a `letsencrypt-issuer` (HTTP-01). Wildcard se nepoužívá. Secrets `eudiplo-web-tls` a `eudiplo-api-tls`. |
| PVC | `eudiplo-data`, 2Gi, `local-path` |
| Záloha | návrh `$HOME/wallet-sandbox/backups/eudiplo/` na cílovém serveru mimo cluster, v home účtu `TARGET_SERVER_USER`. Přihlašovací jméno v Gitu není, proto `$HOME`. Čeká na schválení. Vznikne až po prvním startu a jen přes GitHub Actions. |

DNS `eudiplo.sandbox.walletmap.eu` a `eudiplo-api.sandbox.walletmap.eu` jsou CNAME na `hamp.r73.info`. HTTP na těchto hostech vrací nginx 404. HTTPS zatím nemá certifikát. Workflow `helm-install.yaml` po instalaci počká na rollout a certifikáty a ověří DNS, HTTPS a přihlášení root klienta. Založení testovacího tenantu zůstává krokem po prvním startu.

## Akceptace

- UI, `/health`, `/api/docs` a `/docs` odpovídají přes `https://eudiplo.sandbox.walletmap.eu` a `https://eudiplo-api.sandbox.walletmap.eu`.
- Anonymní požadavek na správu tenantů je odmítnut. Root klient se přihlásí a lze založit testovací tenant.
- Po restartu gateway zůstávají tenant, klíče a přihlášení funkční. Záloha a postup obnovy nové instance jsou zdokumentované.

[Postup nasazení EUDIPLO](../../eudiplo/readme.md)
