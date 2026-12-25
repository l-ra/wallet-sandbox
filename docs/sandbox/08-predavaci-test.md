# Předávací test na fyzickém Androidu

Test patří k [runbooku](08-runbook.md). Používejte syntetické osoby `sandbox-tester` a `sandbox-operator`. Do záznamu pište jen ID relace, verzi APK a výsledek. Hodnoty PID nezapisujte.

Všechny veřejné adresy v tomto postupu jsou pod `*.sandbox.walletmap.eu`.

## Kroky

1. Čistá instalace podepsaného APK varianty `sandbox`. Ověřit, že vedle referenční aplikace může běžet díky jinému `applicationId`.
2. Inicializace peněženky proti `https://wallet-provider.sandbox.walletmap.eu`.
3. Vydání mdoc PID z `https://pid.sandbox.walletmap.eu` přes `https://idp.sandbox.walletmap.eu`.
4. Aktualizace APK druhou sestavou se stejným podpisem. Doklady mají zůstat, pokud aktualizace data nemaže; jinak znovu vydat PID a výsledek zapsat.
5. Vydání SD-JWT PID se stejným účtem.
6. Přihlášení `sandbox-operator` do `https://rp-registry.sandbox.walletmap.eu` operátorským PID.
7. Ověření mdoc PID přes QR z `https://eudiplo.sandbox.walletmap.eu`. EUDIPLO vrátí jen `given_name` a `family_name`.
8. Vydání testovacího EAA z `https://eudiplo-api.sandbox.walletmap.eu/issuers/sandbox` po ověření PID a jeho prezentace.
9. Místní reset peněženky. Účet v Keycloaku zůstane. Po resetu znovu inicializovat a vydat PID.
10. Ověřit LoTE na `https://trust.sandbox.walletmap.eu/` a čtení stavu na `https://status.sandbox.walletmap.eu`.
11. Otevřít rozcestník na `https://rozcestnik.sandbox.walletmap.eu/` a ověřit záložky Rozcestník a Architektura.

## Očekávaný záznam

- verze APK a SHA zdroje,
- verze služeb podle [docs/versions.md](../versions.md),
- ID relací prezentace,
- výsledek každého kroku,
- odkaz na zálohu a na zkoušku obnovy v `edw-sbx-restore`, až workflow etapy 08 výslovně doběhne.
