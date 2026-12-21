# 02 Sandboxový Android build a Helm nasazení

## Výsledek

Monorepo umožní z připnutého zdroje zkompilovat a podepsat vlastní APK a sestavit stejné manifesty pro opakované nasazení služeb.

## Práce

- Importovat připnutý upstream Android peněženky do `wallet/android/` se zachováním licence a identifikace původní revize. Kandidát je release `2026.12.44-Demo`. Vést vlastní úpravy v malé variantě `sandbox` a zapsat postup aktualizace upstreamu.
- Nastavit vlastní ID balíčku, název, verzi, stabilní podpis APK, manifest a návratová URI. Nastavení sandboxu zahrnuje přesná HTTPS issuer ID, Wallet Provider, LoTE a veřejný certifikát podepisovatele seznamů. Referenční demo endpointy odstranit z této varianty.
- V CI sestavit APK s verzí nebo SHA zdroje ve výstupu. Podpisový klíč uložit do chráněného úložiště CI. Ověřit instalaci, souběh s původní referenční aplikací a aktualizaci se stejným podpisem.
- Připravit charty po vzoru `eudiplo/` a společné hodnoty pro adresy z [plánu](../plan.md). Zdroj upravovaných komponent a konfigurační soubory držet v monorepu. Externí image, závislosti a upstream revize zaznamenat v matici verzí a připnout před akceptací. Zahrnout Helm lint, render, health probes, PVC, odkazy na Secrets a ingress pouze pro potřebné veřejné trasy.
- Charty budou používat stávající PostgreSQL a MariaDB na `hamp.r73.info`. Připojení parametrizovat adresou dostupnou z podů, portem a názvem databáze. Přihlašovací údaje načítat z Kubernetes Secrets. Databáze a účty připravit na stávajících instancích mimo Helm release aplikací. Před nasazením ověřit podporované verze serverů a konektivitu z clusteru.
- Pro první kompatibilní sestavu zkoušet PID Issuer `v0.11.3`, Wallet Provider `v0.2.2`, EUDIPLO `v11.2.0` a kompatibilní verzi Keycloak ABCA, registrátoru, signeru, verifieru, Trust Validatoru a Status List. Zaznamenat potvrzené verze a ověřené dvojice registrátor–signer a issuer–Keycloak.

## Akceptace

Z čistého checkoutu lze sestavit vlastní APK a vyrenderovat charty bez tajných hodnot. Z podu v sandboxovém namespace lze ověřit připojení ke stávajícímu PostgreSQL i MariaDB s vyhrazeným účtem. APK jde nainstalovat na fyzickém Android telefonu a druhý build se stejným podpisem jde aktualizovat přes první.

[Android releases a zdrojové kódy](https://github.com/eu-digital-identity-wallet/eudi-app-android-wallet-ui/releases) · [Příklad Helm chartu](../../eudiplo/)
