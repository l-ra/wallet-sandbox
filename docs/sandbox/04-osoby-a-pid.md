# 04 Evidence osob a první mdoc PID

## Výsledek

Správce udržuje syntetické osoby v Keycloaku. Referenční PID Issuer z těchto údajů vydá PID do vlastního Android APK.

## Práce

- Nasadit PID Issuer, Keycloak s ABCA rozšířením, Wallet Provider, PostgreSQL, interní Trust Validator a stavovou službu. Připravit import realmu a oprávnění správce sandboxové evidence. Zajistit zálohu dat a perzistenci služeb, které ji potřebují.
- Připravit dvě syntetické osoby, z nichž jedna může být operátorem registrátoru. Popsat založení, změnu a deaktivaci účtu. Zmapovat povinné údaje PID, zejména jméno, příjmení a `birthdate`, a podle testovacího profilu státní příslušnost, adresu a další atributy. Údaje poskytuje přihlášený účet podle stabilní identity v Keycloaku.
- Nastavit OpenID4VCI Authorization Code, DPoP, odpovídající klientské ID a přesnou návratovou URI Android varianty. Ověřit metadata, nonce, WIA/KA a důvěru k Wallet Provideru na straně Keycloak ABCA i PID Issueru.
- Nejprve povolit wallet-initiated vydání `mso_mdoc` s `docType` `eu.europa.ec.eudi.pid.1`. Zkusit také issuer-initiated nabídku s Authorization Code, pokud je součástí ověřeného profilu. Pro první operátorský PID ponechat výchozí nastavení kontroly registrací v APK. Podepsaná metadata a důvěra v PID se ověřují už v bootstrapu.

## Akceptace

Oba účty získají na telefonu PID se svými údaji. Po deaktivaci účtu nelze získat nový PID. První operátorský PID lze použít k přihlášení do registrátoru v etapě 05.

[PID Issuer v0.11.3](https://github.com/eu-digital-identity-wallet/eudi-srv-pid-issuer/tree/v0.11.3) · [Mapování údajů z Keycloaku](https://github.com/eu-digital-identity-wallet/eudi-srv-pid-issuer/blob/v0.11.3/src/main/kotlin/eu/europa/ec/eudi/pidissuer/adapter/out/attestation/pid/GetPidDataFromKeyCloak.kt) · [Keycloak ABCA](https://github.com/eu-digital-identity-wallet/keycloak-client-attestation-auth-ext)
