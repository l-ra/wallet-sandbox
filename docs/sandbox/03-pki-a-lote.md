# 03 Sandboxová PKI a podepsané LoTE

## Výsledek

Peněženka a backendové služby používají důvěru řízenou naší sandboxovou PKI. Mobilní a serverové komponenty si stáhnou odpovídající veřejné seznamy přes HTTPS.

## Stav této revize

Git obsahuje OpenSSL bootstrap PKI, generátor LoTE nad `@owf/eudi-lote@0.9.0`, chart `trust` s publikací JWT a interní Trust Validator `v0.2.1-alpha`. Chart Trust Validatoru používá sandboxový multiplatformní rebuild `ghcr.io/l-ra/wallet-sandbox/trust-validator:v0.2.1-alpha`, protože oficiální image je jen `linux/amd64`. Tato verze přijímá ABCA kontexty `WalletProviderAttestation` a `WalletOrKeyStorageStatus`. Chart nastaví povinné `trust-validator.dss.cache-location` na `/tmp/dss-cache` a `trust-validator.lote.cache-location` na `/tmp/lote-cache` a načte publikovaný `WalletProviders.jwt`. LoTE už uvádí Wallet Status CA jako revokační kotvu Wallet Provideru. Truststore obsahuje Wallet Provider CA i Wallet Status CA, aby KeyStore záloha přijala list Wallet Status pro `WalletOrKeyStorageStatus`. Existující Secret `sandbox-pki` workflow doplní o list `wallet-status`; existující klíče znovu negeneruje. Workflow `.github/workflows/pki-lote.yaml` se spouští jen ručně. Při selhání rolloutu Trust Validatoru vypíše stav podů a ne-tajné logy. Veřejné ověření LoTE kontroluje podpis proti veřejnému klíči z certifikátu podepisovatele. Workflow [51300842326](https://github.com/l-ra/wallet-sandbox/actions/runs/51300842326) PKI ponechalo, LoTE publikovalo a Trust Validator nasadilo. Veřejné `https://trust.sandbox.walletmap.eu/` i pět JWT seznamů vracejí 200. Varianta `sandbox` vkládá veřejný certifikát `lote-signer.pem` jako LoTE signer. Workflow `android-apk.yaml` [51426389929](https://github.com/l-ra/wallet-sandbox/actions/runs/51426389929) APK s tímto certifikátem sestavilo. Peněženka na fyzickém telefonu sandboxovou důvěru přijala a získala operátorský PID v obou formátech; nekompatibility certifikátů a validace odstranily PR #82, #84, #85, #86 a #87.

## Práce

- Připravit profily a řetězce pro podepisování PID, přístupové certifikáty, registrační certifikáty, podpis LoTE, atestace Wallet Provideru a podepisování stavových seznamů. Udržovat mapu účelů, vydavatelů, platnosti a míst uložení. TLS Ingressu dál obsluhuje cert-manager.
- Z připnutého generátoru nad `@owf/eudi-lote` nebo ověřeného ekvivalentu publikovat `PIDProviders`, `WRPACProviders`, `WRPRCProviders` a `WalletProviders` na `trust.sandbox.walletmap.eu`. Udržovat číslo vydání a `NextUpdate`. Ověřit obsah proti profilu a podpis při načtení.
- Do sandboxového APK vložit veřejný certifikát podepisovatele LoTE. `PIDProviders` propojit s důvěrou v PID doklad, `WRPACProviders` s podepsanými issuer metadaty a žádostmi verifierů a `WRPRCProviders` s registračními certifikáty. U EUDIPLO při připojení externího LoTE připnout certifikát podepisovatele.
- Připravit interní Trust Validator s truststore pro Wallet Provider, který použije Keycloak ABCA i PID Issuer. Připnutý image `v0.2.1-alpha` přijímá ABCA dotaz a důvěru Wallet Provideru bere z publikovaného LoTE i z Java KeyStore. Služby PKI a publikace LoTE se nasazují do existujícího namespace `edw-sbx` přes Actions. Veřejná adresa `trust.sandbox.walletmap.eu` po etapě 03 odpovídá. Závislost na etapě 01 zůstává kvůli DNS/TLS a běžícímu EUDIPLO. Stabilní HTTPS stavové adresy propojit s příslušnými signery. Veřejné mají být čtecí trasy stavových seznamů. TLS a Ingress předpoklady (`nginx`, `letsencrypt-issuer`) už kontrola přístupů ověřila.
- Umožnit bootstrap přístupových certifikátů PID Issueru a přihlašovacího verifieru přímo z naší CA ještě před prvním přihlášením do registrátoru. Identifikátor testovacího subjektu a certifikační profil sladit s pozdější registrací.

## Akceptace

Seznamy mají použitelné podpisy, platnost a očekávané certifikáty. Android přijme podepsaná metadata místního vydavatele a EUDIPLO načte důvěru pro jeho PID. Interní validace přijme atestaci našeho Wallet Provideru a odmítne atestaci od jiného testovacího podepisovatele.

[Android konfigurace důvěry](https://github.com/eu-digital-identity-wallet/eudi-app-android-wallet-ui/blob/Wallet/Demo_Version%3D2026.12.44-Demo_Build%3D44/wiki/CONFIGURATION.md) · [EUDIPLO Trust Lists v11.3.0](https://github.com/EUDIPLO/eudiplo/blob/v11.3.0/apps/docs/docs/trust/trust-lists.md) · [LoTE SDK](https://github.com/openwallet-foundation-labs/identity-common-ts/tree/main/packages/eudi-lote)
