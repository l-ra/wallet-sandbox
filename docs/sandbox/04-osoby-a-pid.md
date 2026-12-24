# 04 Evidence osob a první mdoc PID

## Výsledek

Správce udržuje syntetické osoby v Keycloaku. Referenční PID Issuer z těchto údajů vydá PID do vlastního Android APK.

## Stav této revize

Git obsahuje sanitizovaný import realmu `pid-issuer-realm`, dvě syntetické osoby bez hesel, doplněné charty Keycloak, PID Issuer, Wallet Provider, Status List a Trust Validator, SQL schémata a ruční workflow `.github/workflows/stage-04.yaml`. Charty PID Issueru, Wallet Provideru a Trust Validatoru používají sandboxové multiplatformní rebuildy připnutých verzí, protože oficiální image jsou jen `linux/amd64`. Workflow se spouští jen `workflow_dispatch` a bez `KUBECONFIG` cluster nemění. Před během musí existovat Secret `sandbox-pki` a `trust-validator-truststore` z etapy 03. Běh [51318937687](https://github.com/l-ra/wallet-sandbox/actions/runs/51318937687) služby nasadil. Veřejné `idp`, metadata PID Issueru a Wallet Provider odpovídají. PID Issuer běží na bootstrap WRPAC a bootstrap WRPRC. Akceptace PID na telefonu zatím neproběhla.

## Práce

- Nasadit PID Issuer, Keycloak s ABCA rozšířením, Wallet Provider, interní Trust Validator a stavovou službu do namespace `edw-sbx` na adresách z [plánu](../plan.md). Aplikační databáze a Kubernetes Secrets založí bootstrap. Schéma PID Issueru a Wallet Provideru je v `pid-issuer/schema/V1.sql` a `wallet-provider/schema/V1.sql`; `spring.sql.init.mode` zůstává `never`. Schéma Wallet Provideru jde spustit opakovaně: unikátní omezení `challenges_value_unique_idx` se přidá jen když ještě chybí.
- Import realmu je v `keycloak/realms/pid-issuer-realm-realm.json`. Keycloak vyžaduje název `{realm}-realm.json`. Demo uživatelé, klientské secrety a importované privátní klíče v něm nejsou. Klient `eudiw-abca` používá návratovou URI `eu.europa.ec.euidi://authorization`, DPoP a Trust Validator `http://trust-validator:8080`. Image se staví s `--health-enabled=true --db=postgres --features=dpop,passkeys`. Kontejner startuje s `--optimized --import-realm`. Probe na management portu čtou `/health/started`, `/health/ready` a `/health/live`.
- Dvě syntetické osoby jsou v `keycloak/persons.json`: `sandbox-operator` (Jana Novakova, může být operátorem registrátoru) a `sandbox-tester` (Petr Svoboda). Povinné údaje PID jsou jméno, příjmení a `birthdate`; dále státní příslušnost, adresa a místo narození. Hesla vznikají až ve workflow a patří jen do Secretu `sandbox-persons`.
- Založení: workflow založí účet a nastaví heslo. Změna: upravit atributy v Keycloak Admin Console nebo znovu spustit workflow po změně `persons.json`. Deaktivace: v Admin Console nastavit účet na disabled; deaktivovaný účet nesmí získat nový PID.
- OpenID4VCI Authorization Code, DPoP, klient `eudiw-abca`. První vydání je wallet-initiated `mso_mdoc` s `docType` `eu.europa.ec.eudi.pid.1`. Kontrola registrací v APK zůstává ve výchozím nastavení. PID Issuer `v0.11.3` při startu vyžaduje `ISSUER_WRPRC`. Etapa 04 proto do Secretu `pid-issuer-env` uloží bootstrap WRPRC podepsaný `wrprc-signer` ze `sandbox-pki`, typ `rc-wrp+jwt`. Etapa 05 ho nahradí certifikátem z registrátoru.
- Keystore PID Issueru a Wallet Provideru i podpisové klíče stavových seznamů vznikají ve workflow z `sandbox-pki`. Alias `request-encryption` a `nonce-encryption` mají KeyUsage `keyAgreement`, aby JWK mělo `use=enc`. Heslo keystore se hned uloží do Secretu `pid-issuer-keystore` nebo `wallet-provider-keystore`, aby opakovaný běh po částečném selhání heslo neztratil. Do Gitu nepatří. Veřejný Ingress stavových seznamů zveřejňuje jen čtecí cesty `/token_status_list` a `/identifier_list`. Zápis `/take` a `/set` zůstává uvnitř clusteru a vyžaduje `X-Api-Key`.
- Wallet Provider `v0.2.2` vyžaduje v prostředí `WALLETINSTANCEATTESTATION_WALLETNAME`, `WALLETINSTANCEATTESTATION_WALLETVERSION`, `WALLETINSTANCEATTESTATION_WALLETSOLUTIONCERTIFICATIONINFORMATION` a `KEYATTESTATION_CERTIFICATION`. Chart tyto hodnoty nastaví. Při selhání rolloutu etapa 04 vypíše diagnostiku Wallet Provideru i PID Issueru.
- Veřejná metadata PID Issueru na `/.well-known/openid-credential-issuer` jsou bez `Accept: application/json` podepsaný JWT. Ověření etapy 04 proto žádá JSON a umí přečíst i payload JWT.

## Akceptace

Oba účty získají na telefonu PID se svými údaji. Po deaktivaci účtu nelze získat nový PID. První operátorský PID lze použít k přihlášení do registrátoru v etapě 05. Služby etapy 04 na cíli běží. Akceptace na telefonu zatím neproběhla: APK z commitu `dd5aa29` je sestavené během [51426389929](https://github.com/l-ra/wallet-sandbox/actions/runs/51426389929) a vydání PID na fyzickém zařízení není doložené.

[PID Issuer v0.11.3](https://github.com/eu-digital-identity-wallet/eudi-srv-pid-issuer/tree/v0.11.3) · [Mapování údajů z Keycloaku](https://github.com/eu-digital-identity-wallet/eudi-srv-pid-issuer/blob/v0.11.3/src/main/kotlin/eu/europa/ec/eudi/pidissuer/adapter/out/attestation/pid/GetPidDataFromKeyCloak.kt) · [Keycloak ABCA](https://github.com/eu-digital-identity-wallet/keycloak-client-attestation-auth-ext)
