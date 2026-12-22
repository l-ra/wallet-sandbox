# 08 Opakovatelné nasazení a provozní předání

## Výsledek

Provozovatel dokáže z monorepa sandbox nasadit, obnovit a zopakovat jeho hlavní scénáře. Runbook odpovídá ověřeným verzím a skutečnému provozu.

## Práce

- Zapsat pořadí instalace Helm releasů v namespace `edw-sbx`, DNS a TLS na `*.sandbox.walletmap.eu`, bootstrap databází, vytvoření Kubernetes Secrets, importy realmu a konfigurací, publikaci LoTE, bootstrap registrací a dostupnost APK. Zapsat, která služba používá kterou databázi, postup bootstrapu podle [plánu](../plan.md#databáze-a-bootstrap), připojení ke stávajícím instancím na `hamp.r73.info` a způsob zálohy jednotlivých sandboxových databází i Kubernetes Secretů s aplikačními údaji.
- Provozní sandbox zůstává v `edw-sbx`. Běžný provoz do jiného namespace nepatří. Izolovaný namespace je jen výslovná výjimka pro zkoušku obnovy, s vlastními názvy databází. Stejný bootstrap založí vlastní testovací databáze a oddělené aplikační účty na stávajících instancích a zapíše údaje do Kubernetes Secretů tohoto testovacího namespace. Zálohu obnovit do těchto testovacích databází a ověřit obnovu klíčů a provozu po restartu. Udržovat tabulku ověřených verzí v Gitu.
- Zapsat provozní kroky pro založení osoby, změnu údajů a deaktivaci, vydání a revokaci dokladu, registraci RP, obnovu certifikátů a LoTE a distribuci či aktualizaci APK. Pro logy a záznamy testů používat identifikátory relací a syntetická data.
- Připravit krátký předávací test pro fyzický Android. Zahrnout čistou instalaci, aktualizaci, vydávání obou formátů, přihlášení do registrátoru, ověření PID přes EUDIPLO, vydání EAA a místní reset. Ověřit, že všechny veřejné sandboxové adresy v postupu jsou pod `*.sandbox.walletmap.eu`.

## Akceptace

Celý postup projde podle runbooku z připnuté revize. Výsledek obsahuje verzi APK, verze služeb, očekávané výsledky scénářů a doloženou obnovu dat. Běžný provoz zůstává v `edw-sbx`. Obnova se ověří v izolovaném testovacím namespace jen jako výjimka pro tuto zkoušku.
