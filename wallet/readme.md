# Android wallet sandbox

Import referenční Android peněženky pro sandbox. Pravidla: [AGENTS.md](../AGENTS.md).

## Původ

- Upstream: [eu-digital-identity-wallet/eudi-app-android-wallet-ui](https://github.com/eu-digital-identity-wallet/eudi-app-android-wallet-ui)
- Připnutý release: `2026.12.44-Demo`
- Commit: `267e08b9a32ccaa69b60fce26d29c7dd1722db31`
- Licence: EUPL-1.2, soubor `android/LICENSE.txt`

Zdroj je v `wallet/android/`. Vlastní úpravy jsou ve variantě `sandbox`.

## Identita APK

- Zobrazovaný název: `Wallet Sandbox`
- `applicationId`: `eu.walletmap.sandbox`
- `versionName`: `2026.12.1`
- Cílový telefon: fyzický Android telefon pro předávací test podle [docs/sandbox/08-predavaci-test.md](../docs/sandbox/08-predavaci-test.md)

Referenční aplikace používá `eu.europa.ec.euidi` (Dev má suffix `.dev`). Odlišné ID umožní souběh s referenční aplikací na stejném telefonu. CI ukládá každé APK jako samostatný artefakt `app-sandbox-debug.apk` a `app-sandbox-release.apk`.

## Varianta sandbox

Veřejné endpointy živého sandboxu pod `*.sandbox.walletmap.eu`:

- Issuer PID: `https://pid.sandbox.walletmap.eu`
- Issuer EAA: `https://eudiplo-api.sandbox.walletmap.eu/issuers/sandbox`
- Wallet Provider: `https://wallet-provider.sandbox.walletmap.eu`
- LoTE: `https://trust.sandbox.walletmap.eu/{PID,WRPAC,WRPRC,PubEAA}Providers.jwt`
- Podepisovatel LoTE: veřejný certifikát `https://trust.sandbox.walletmap.eu/lote-signer.pem` (`CN=Wallet Sandbox LoTE Signer`), vložený jako `resources-logic/src/sandbox/res/raw/lote_signer.pem`
- EUDIPLO UI: `https://eudiplo.sandbox.walletmap.eu` (prezentace přes QR a návratová URI)
- Registrátor RP: `https://rp-registry.sandbox.walletmap.eu` (přihlášení PID přes OpenID4VP)
- Verifier registrátoru: `https://rp-verifier.sandbox.walletmap.eu`
- Keycloak: `https://idp.sandbox.walletmap.eu`
- Referenční demo endpointy `*.eudiw.dev` ve variantě `sandbox` nejsou.

Etapa 09 je přeskočená a důvěra zůstává na podepsaných LoTE. Návratová URI zůstávají schémata z upstream BuildConfig. Credential offer navíc přijímá `eu-eaa-offer`, protože PID Issuer sandboxu vydává nabídky s tímto schématem. Stávající `openid-credential-offer` a `haip-vci` zůstávají.

## Podpis

Podpis připraví uživatel skriptem [`scripts/local-apk-signing-secrets.py`](../scripts/local-apk-signing-secrets.py) na stroji s `gh` a `keytool`. Agent skript nespouští. Keystore zůstává v `~/.config/wallet-sandbox/apk-signing/` a do Gitu nepatří. Podrobnosti jsou v [github-secrets.md](../docs/github-secrets.md#podpis-sandboxového-apk).

Navržené názvy secretů:

| Název | Význam |
| --- | --- |
| `ANDROID_KEYSTORE_BASE64` | Soubor keystore kódovaný Base64. Upstream Gradle očekává soubor `sign` v kořeni Android projektu. |
| `ANDROID_KEY_ALIAS` | Alias klíče v keystore. |
| `ANDROID_KEY_PASSWORD` | Heslo keystore i klíče; upstream používá stejnou hodnotu pro obojí. |

Skript spusťte po schválení názvů secretů a před prvním podepsaným `sandboxRelease` v CI. Bez těchto secretů CI sestaví `sandboxDebug` a podepsané `sandboxRelease` přeskočí. Hodnoty secretů se nevypisují.

## Sestavení

Z čistého checkoutu, pokud je k dispozici Android SDK a JDK 17:

```sh
cd wallet/android
./gradlew :app:assembleSandboxDebug
```

Podepsané release v CI připraví workflow z GitHub secrets. Lokální Gradle čte soubor `wallet/android/sign` a proměnné `ANDROID_KEY_ALIAS` a `ANDROID_KEY_PASSWORD`. Keystore a heslo zůstávají v `~/.config/wallet-sandbox/apk-signing/`; do checkoutu se kopíruje jen soubor `sign`, který je v `.gitignore`. Hodnoty se nevypisují.

Workflow `.github/workflows/android-apk.yaml` se spouští jen ručně (`workflow_dispatch`). Používá JDK 17, `setup-android@v4` s balíkem `platform-tools` a nahrává `app-sandbox-debug.apk` a podepsané `app-sandbox-release.apk` jako samostatné artefakty bez společného zipu. `upload-artifact@v7` s `archive: false` umožní stáhnout každý soubor APK přímo. Balík SDK `tools` se neinstaluje; Google ho už nenabízí. Agent workflow sám nespouští, pokud o to uživatel výslovně nepožádá.

Po merge PR [#75](https://github.com/l-ra/wallet-sandbox/pull/75) běh [51426389929](https://github.com/l-ra/wallet-sandbox/actions/runs/51426389929) na `main` `dd5aa296135b6f74e8826c2a9d2a9a5a708d3827` doběhl úspěšně. Tehdejší artefakt [`wallet-sandbox-dd5aa296135b6f74e8826c2a9d2a9a5a708d3827`](https://github.com/l-ra/wallet-sandbox/actions/runs/51426389929/artifacts/17702943321) byl jeden zip se `sandbox/debug/app-sandbox-debug.apk` a `sandbox/release/app-sandbox-release.apk`. Obě APK mají `applicationId` `eu.walletmap.sandbox`, `versionName` `2026.12.1`, název `Wallet Sandbox`, certifikát shodný s `https://trust.sandbox.walletmap.eu/lote-signer.pem` a hosty `*.sandbox.walletmap.eu`. APK je nainstalované na fyzickém telefonu, aktualizace přes předchozí instalaci proběhla několikrát a operátorský PID je v peněžence v obou formátech (mdoc i SD-JWT); použití PID zatím zkoušené nebylo.

## Aktualizace upstreamu

1. Stáhnout nový připnutý tag nebo commit upstreamu.
2. Nahradit `wallet/android/` novým stromem bez `.git`.
3. Znovu zanést variantu `sandbox`: `AppFlavor.Sandbox`, source sety `src/sandbox`, `applicationId`, název, `versionName` a sandboxový certifikát podepisovatele LoTE.
4. Znovu odstranit demo endpointy ze sandbox konfigurace a zapsat nový commit do tohoto readme a [docs/versions.md](../docs/versions.md).
5. Sestavit APK a lintovat; podpisový klíč zůstává jen v GitHub secrets.
