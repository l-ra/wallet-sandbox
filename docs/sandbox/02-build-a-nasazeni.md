# 02 Sandboxový Android build a Helm nasazení

## Výsledek

Monorepo umožní z připnutého zdroje zkompilovat a podepsat vlastní APK a sestavit stejné manifesty pro opakované nasazení služeb.

## Výchozí stav

Kontrola přístupů prošla. Bootstrap účty existují. Aplikační databáze a Kubernetes Secrets služeb založil `app-db-bootstrap.yaml` a navazující etapy. Charty ostatních služeb jsou v repozitáři a na cíli nasazené. Varianta `sandbox` vkládá veřejný certifikát podepisovatele LoTE z `trust.sandbox.walletmap.eu`. Název APK, `applicationId`, `versionName` a cílový telefon jsou v [wallet/readme.md](../../wallet/readme.md). Po merge PR [#75](https://github.com/l-ra/wallet-sandbox/pull/75) workflow `android-apk.yaml` [51426389929](https://github.com/l-ra/wallet-sandbox/actions/runs/51426389929) sestavilo sandbox debug i podepsané release z commitu `dd5aa29`. Tehdejší artefakt byl jeden zip se `sandbox/debug/app-sandbox-debug.apk` a `sandbox/release/app-sandbox-release.apk`. Další běhy mají nahrát každé APK jako samostatný artefakt `app-sandbox-debug.apk` a `app-sandbox-release.apk`. Test na fyzickém telefonu proběhl: operátorský PID je v peněžence v obou formátech (mdoc i SD-JWT), aktualizace APK přes předchozí instalaci proběhla několikrát a použití PID zatím zkoušené nebylo. Nekompati­bility z testu postupně odstranily PR #80 až #90. Aktuální stav je v [shrnutí nasazení](nasazeni-shrnuti.md).

## Práce

- Importovat připnutý upstream Android peněženky do `wallet/android/` se zachováním licence a identifikace původní revize. Připnutý je release `2026.12.44-Demo`. Vést vlastní úpravy v malé variantě `sandbox` a zapsat postup aktualizace upstreamu.
- Nastavit vlastní ID balíčku, název, verzi, stabilní podpis APK, manifest a návratová URI. Nastavení sandboxu zahrnuje přesná HTTPS issuer ID, Wallet Provider, LoTE a veřejný certifikát podepisovatele seznamů. Referenční demo endpointy odstranit z této varianty.
- V CI sestavit APK s verzí nebo SHA zdroje ve výstupu. Workflow `.github/workflows/android-apk.yaml` se spouští jen ručně (`workflow_dispatch`). Podpisový klíč uložit do chráněného úložiště CI. Ověřit instalaci, souběh s původní referenční aplikací a aktualizaci se stejným podpisem.
- Připravit charty ostatních služeb po vzoru `eudiplo/` a společné hodnoty pro adresy z [plánu](../plan.md). Chart EUDIPLO už existuje. Všechny sandboxové služby nasazovat do namespace `edw-sbx`. Veřejná rozhraní ověřovat přímými HTTPS requesty na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká. Zdroj upravovaných komponent a konfigurační soubory držet v monorepu. Externí image, závislosti a upstream revize zaznamenat v matici verzí a připnout před akceptací. Zahrnout Helm lint, render, health probes, PVC, odkazy na Secrets a ingress pouze pro potřebné veřejné trasy.
- Doplnit workflow, které při nasazení založí aplikační databáze a Kubernetes Secrets. Bez něj akceptace „Bootstrap z GitHub Actions založí databázi“ nejde splnit. Charty budou používat stávající PostgreSQL a MariaDB na `hamp.r73.info`. Připojení parametrizovat adresou dostupnou z podů, portem a názvem databáze. Přihlašovací údaje aplikací načítat z Kubernetes Secrets. Před Helm instalací služby spustit opakovatelný bootstrap: najít Ready pod pojmenovaného StatefulSetu databáze, přes `kubectl exec` načíst bootstrapový účet enginu, založit chybějící sandboxovou databázi a aplikační účet, vygenerované aplikační údaje zapsat do Kubernetes Secretu a tajné hodnoty nevypisovat. Bootstrapové účty, požadovaná privilegia a úložiště tajemství jsou v [plánu](../plan.md#databáze-a-bootstrap) a v [github-secrets.md](../github-secrets.md). Před nasazením ověřit podporované verze serverů a konektivitu z clusteru. Kontrola přístupů ověřila jen bootstrap účet v podu databáze, ne aplikační účet z `edw-sbx`.
- Sestavu brát z připnuté matice v [docs/versions.md](../versions.md): PID Issuer `v0.11.3`, Wallet Provider `v0.2.2`, EUDIPLO `11.3.0` a další připnuté komponenty. Zaznamenat ověřené dvojice registrátor–signer a issuer–Keycloak až po běhu na cíli.

## Akceptace

Z čistého checkoutu lze sestavit vlastní APK a vyrenderovat charty bez tajných hodnot. Bootstrap z GitHub Actions založí na stávajícím PostgreSQL i MariaDB databázi a aplikační účet a uloží údaje do Kubernetes Secretu, aniž by heslo vypsal. Opakované spuštění existující databázi, účet ani Secret nemění. Z podu v namespace `edw-sbx` lze ověřit připojení aplikačním účtem dané služby. APK jde nainstalovat na fyzickém Android telefonu a druhý build se stejným podpisem jde aktualizovat přes první.

[Android releases a zdrojové kódy](https://github.com/eu-digital-identity-wallet/eudi-app-android-wallet-ui/releases) · [Příklad Helm chartu](../../eudiplo/)
