# 01 Přesun EUDIPLO na sandbox.walletmap.eu

## Výsledek

Stávající instance EUDIPLO 11.2.0 se stejnými tenanty je dostupná na novém UI a API hostname. Nadále používá existující cluster, release a datové úložiště.

## Práce

1. Ověřit přístup ke správě DNS a k aktuálnímu Kubernetes kontextu. Zapsat aktuální release, verze image, Ingress, PVC a umístění zálohy. Zálohovat SQLite konzistentní metodou, nahrané soubory a `MASTER_SECRET`.
2. Připravit DNS pro služby v [plánu](../plan.md). Nasadit TLS přes stávající cert-manager a `letsencrypt-issuer`. Pokud se zvolí jeden wildcard certifikát, použít ACME DNS-01.
3. Upravit hodnoty v `eudiplo/` pro nové `apiHost` a `webHost`. Propagovat API origin do `PUBLIC_URL` a `API_BASE_URL` a UI origin do `CORS_ORIGINS`. Podle aktuálních hodnot ověřit, že přechod zachová namespace `eudiplo`, release `default`, PVC a secret. Před nasazením provést lint a render chartu.
4. Prověřit uložené konfigurace, issuer identifikátory, callbacky, QR odkazy a stavové seznamy s původním hostname. Aktivní relace nechat doběhnout nebo obnovit na novém hostname. Zkušební doklady závislé na původní URL podle potřeby vydat znovu.
5. Ponechat původní DNS a TLS po přechodnou dobu. Při chybě obnovit předchozí hodnoty Ingressu a veřejných URL. Původní adresy vyřadit po ověření nové konfigurace a potřebných odkazů. Aktualizovat `eudiplo/readme.md` podle skutečného nasazení.

## Akceptace

- UI, `/health`, `/api/docs` a `/docs` odpovídají přes nové HTTPS adresy.
- Anonymní požadavek na správu tenantů je odmítnut. Root a klient stávajícího tenantu se přihlásí a vidí očekávaná data.
- Po restartu gateway zůstávají tenant, klíče a přihlášení funkční. Záloha a postup návratu jsou zdokumentované.

[Stávající postup nasazení EUDIPLO](../../eudiplo/readme.md)
