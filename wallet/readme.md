# Android wallet sandbox

Import referenční Android peněženky pro sandbox. Pravidla: [AGENTS.md](../AGENTS.md).

## Původ

- Upstream: [eu-digital-identity-wallet/eudi-app-android-wallet-ui](https://github.com/eu-digital-identity-wallet/eudi-app-android-wallet-ui)
- Kandidátní release: `2026.12.44-Demo`
- Commit: `267e08b9a32ccaa69b60fce26d29c7dd1722db31`
- Licence: EUPL-1.2, soubor `android/LICENSE.txt`

Zdroj je v `wallet/android/`. Vlastní úpravy jsou ve variantě `sandbox`.

## Navržené applicationId

Ke schválení v PR: `eu.walletmap.sandbox`.

Referenční aplikace používá `eu.europa.ec.euidi` (Dev má suffix `.dev`). Odlišné ID umožní souběh s referenční aplikací na stejném telefonu.

Název APK, `versionName` a cílový telefon zatím nejsou určené. `version.properties` zůstává upstream zástupný `yyyy.mm.v`. Výstup CI nese SHA zdroje v názvu artefaktu.

## Varianta sandbox

- Issuer: `https://pid.sandbox.walletmap.eu`
- Wallet Provider: `https://wallet-provider.sandbox.walletmap.eu`
- LoTE: `https://trust.sandbox.walletmap.eu/{PID,WRPAC,WRPRC,PubEAA}Providers.jwt`
- Referenční demo endpointy `*.eudiw.dev` ve variantě `sandbox` nejsou.
- Veřejný certifikát podepisovatele LoTE doplní etapa 03. Do té doby konfigurace odkazuje na upstream raw resource, aby šel strom zkompilovat.

Návratová URI zůstávají schémata z upstream BuildConfig.

## Podpis

Uživatel vygeneruje podpisový klíč a uloží ho do GitHub secrets. Klíč se v této revizi nevytváří a do Gitu nepatří.

Navržené názvy secretů:

| Název | Význam |
| --- | --- |
| `ANDROID_KEYSTORE_BASE64` | Soubor keystore kódovaný Base64. Upstream Gradle očekává soubor `sign` v kořeni Android projektu. |
| `ANDROID_KEY_ALIAS` | Alias klíče v keystore. |
| `ANDROID_KEY_PASSWORD` | Heslo keystore i klíče; upstream používá stejnou hodnotu pro obojí. |

Bez těchto secretů CI sestaví `sandboxDebug` a podepsané `sandboxRelease` přeskočí. Hodnoty secretů se nevymýšlejí.

## Sestavení

Z čistého checkoutu, pokud je k dispozici Android SDK a JDK 21:

```sh
cd wallet/android
./gradlew :app:assembleSandboxDebug
```

Podepsané release:

```sh
# soubor sign a proměnné ANDROID_KEY_ALIAS, ANDROID_KEY_PASSWORD připraví operátor mimo Git
./gradlew :app:assembleSandboxRelease
```

Workflow `.github/workflows/android-apk.yaml` používá JDK 17, `setup-android@v4` s balíkem `platform-tools` a ukládá APK jako `wallet-sandbox-<SHA>`. Balík SDK `tools` se neinstaluje; Google ho už nenabízí.

## Aktualizace upstreamu

1. Stáhnout nový připnutý tag nebo commit upstreamu.
2. Nahradit `wallet/android/` novým stromem bez `.git`.
3. Znovu zanést variantu `sandbox`: `AppFlavor.Sandbox`, source sety `src/sandbox`, navržené `applicationId`.
4. Znovu odstranit demo endpointy ze sandbox konfigurace a zapsat nový commit do tohoto readme a [docs/versions.md](../docs/versions.md).
5. Sestavit APK a lintovat; podpisový klíč zůstává jen v GitHub secrets.
