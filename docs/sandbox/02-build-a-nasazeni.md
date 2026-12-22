# 02 Sandboxový Android build a Helm nasazení

## Výsledek

Monorepo umožní z připnutého zdroje zkompilovat a podepsat vlastní APK a sestavit stejné manifesty pro opakované nasazení služeb.

## Výchozí stav

Kontrola přístupů prošla. Bootstrap účty existují. Aplikační databáze zatím nejsou. Chart EUDIPLO v `eudiplo/` už je v repozitáři. Charty ostatních služeb, společné values a workflow aplikačních databází jsou v této větvi připravené k review. Na cíl se nenasazovalo. Navržené `applicationId` a názvy podpisových secretů čekají na schválení v PR. Podpis připraví uživatel skriptem `scripts/local-apk-signing-secrets.py` podle [github-secrets.md](../github-secrets.md#podpis-sandboxového-apk). Název APK, verze a telefon zatím určené nejsou.

## Práce

- Importovat připnutý upstream Android peněženky do `wallet/android/` se zachováním licence a identifikace původní revize. Kandidát je release `2026.12.44-Demo`. Vést vlastní úpravy v malé variantě `sandbox` a zapsat postup aktualizace upstreamu.
- Nastavit vlastní ID balíčku, název, verzi, stabilní podpis APK, manifest a návratová URI. Nastavení sandboxu zahrnuje přesná HTTPS issuer ID, Wallet Provider, LoTE a veřejný certifikát podepisovatele seznamů. Referenční demo endpointy odstranit z této varianty.
- V CI sestavit APK s verzí nebo SHA zdroje ve výstupu. Workflow `.github/workflows/android-apk.yaml` se spouští jen ručně (`workflow_dispatch`). Podpisový klíč uložit do chráněného úložiště CI. Ověřit instalaci, souběh s původní referenční aplikací a aktualizaci se stejným podpisem.
- Připravit charty ostatních služeb po vzoru `eudiplo/` a společné hodnoty pro adresy z [plánu](../plan.md). Chart EUDIPLO už existuje. Všechny sandboxové služby nasazovat do namespace `edw-sbx`. Veřejná rozhraní ověřovat přímými HTTPS requesty na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká. Zdroj upravovaných komponent a konfigurační soubory držet v monorepu. Externí image, závislosti a upstream revize zaznamenat v matici verzí a připnout před akceptací. Zahrnout Helm lint, render, health probes, PVC, odkazy na Secrets a ingress pouze pro potřebné veřejné trasy.
- Doplnit workflow, které při nasazení založí aplikační databáze a Kubernetes Secrets. Bez něj akceptace „Bootstrap z GitHub Actions založí databázi“ nejde splnit. Charty budou používat stávající PostgreSQL a MariaDB na `hamp.r73.info`. Připojení parametrizovat adresou dostupnou z podů, portem a názvem databáze. Přihlašovací údaje aplikací načítat z Kubernetes Secrets. Před Helm instalací služby spustit opakovatelný bootstrap: najít Ready pod pojmenovaného StatefulSetu databáze, přes `kubectl exec` načíst bootstrapový účet enginu, založit chybějící sandboxovou databázi a aplikační účet, vygenerované aplikační údaje zapsat do Kubernetes Secretu a tajné hodnoty nevypisovat. Bootstrapové účty, požadovaná privilegia a úložiště tajemství jsou v [plánu](../plan.md#databáze-a-bootstrap) a v [github-secrets.md](../github-secrets.md). Před nasazením ověřit podporované verze serverů a konektivitu z clusteru. Kontrola přístupů ověřila jen bootstrap účet v podu databáze, ne aplikační účet z `edw-sbx`.
- Pro první kompatibilní sestavu zkoušet PID Issuer `v0.11.3`, Wallet Provider `v0.2.2`, EUDIPLO `v11.2.0` a kompatibilní verzi Keycloak ABCA, registrátoru, signeru, verifieru, Trust Validatoru a Status List. Zaznamenat potvrzené verze a ověřené dvojice registrátor–signer a issuer–Keycloak.

## Akceptace

Z čistého checkoutu lze sestavit vlastní APK a vyrenderovat charty bez tajných hodnot. Bootstrap z GitHub Actions založí na stávajícím PostgreSQL i MariaDB databázi a aplikační účet a uloží údaje do Kubernetes Secretu, aniž by heslo vypsal. Opakované spuštění existující databázi, účet ani Secret nemění. Z podu v namespace `edw-sbx` lze ověřit připojení aplikačním účtem dané služby. APK jde nainstalovat na fyzickém Android telefonu a druhý build se stejným podpisem jde aktualizovat přes první.

[Android releases a zdrojové kódy](https://github.com/eu-digital-identity-wallet/eudi-app-android-wallet-ui/releases) · [Příklad Helm chartu](../../eudiplo/)
