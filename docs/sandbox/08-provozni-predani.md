# 08 Opakovatelné nasazení a provozní předání

## Výsledek

Provozovatel dokáže z monorepa sandbox nasadit, obnovit a zopakovat jeho hlavní scénáře. Runbook odpovídá ověřeným verzím a skutečnému provozu.

## Práce

- Zapsat pořadí instalace Helm releasů, DNS a TLS, vytvoření Secrets, importy realmu a konfigurací, publikaci LoTE, bootstrap a dostupnost APK. Zapsat, která služba používá kterou databázi, postup připojení ke stávajícím instancím na `hamp.r73.info` a způsob zálohy jednotlivých sandboxových databází.
- Ověřit nové nasazení v izolovaném namespace s vlastními testovacími databázemi na stávajících instancích a oddělenými účty. Zálohu obnovit do těchto testovacích databází a ověřit obnovu klíčů a provozu po restartu. Udržovat tabulku ověřených verzí v Gitu.
- Zapsat provozní kroky pro založení osoby, změnu údajů a deaktivaci, vydání a revokaci dokladu, registraci RP, obnovu certifikátů a LoTE a distribuci či aktualizaci APK. Pro logy a záznamy testů používat identifikátory relací a syntetická data.
- Připravit krátký předávací test pro fyzický Android. Zahrnout čistou instalaci, aktualizaci, vydávání obou formátů, přihlášení do registrátoru, ověření PID přes EUDIPLO, vydání EAA a místní reset. Ověřit, že všechny veřejné sandboxové adresy v postupu jsou pod `*.sandbox.walletmap.eu`.

## Akceptace

Celý postup projde podle runbooku z připnuté revize. Výsledek obsahuje verzi APK, verze služeb, očekávané výsledky scénářů a doloženou obnovu dat v odděleném testovacím nasazení.
