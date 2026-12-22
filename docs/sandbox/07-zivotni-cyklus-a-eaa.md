# 07 SD-JWT PID, životní cyklus a EAA

## Výsledek

Sandbox vydá a ověří oba formáty PID. Správce umí změnit evidované údaje a obsloužit opětovné vydání a stav dokladů. EUDIPLO vydá jeden vlastní testovací EAA po ověření PID.

Etapa 07 používá stejnou instanci EUDIPLO v namespace `edw-sbx` na `https://eudiplo.sandbox.walletmap.eu` a `https://eudiplo-api.sandbox.walletmap.eu`.

## Práce

- Do registrace vydavatele a EUDIPLO přidat správné oprávnění pro `dc+sd-jwt` PID s `vct` `urn:eudi:pid:1`. Připravit druhý DCQL dotaz a ověřit vydání, uložení a prezentaci SD-JWT PID na stejném APK.
- Popsat změnu údajů v Keycloaku, nové vydání, expiraci a revokaci dokladu v rozsahu podporovaném příslušným formátem a připnutou verzí. V runbooku vést samostatně deaktivaci účtu, revokaci dokladu a místní reset peněženky. U případné mezery v podpůrných API zaznamenat testovatelný rozsah a potřebné rozšíření.
- Připravit pro EUDIPLO roli vydavatele testovacího EAA, včetně podpisových klíčů, registračního certifikátu, podepsaných metadat a LoTE podle zvoleného profilu. Připojit důvěru k Wallet Provideru v konfiguraci EUDIPLO pro atestaci klienta a holder klíče podle ověřeného profilu. Přidat EUDIPLO jako povoleného vydavatele v APK.
- Sestavit tok předložení PID, odvození nezbytných atributů z ověřeného PID, vydání testovacího EAA přes EUDIPLO a jeho prezentace. Propojit výsledky přes ověřené identifikátory a OpenID4VCI/OID4VP relace.

## Akceptace

SD-JWT PID projde úplným tokem a změněný údaj se objeví po novém vydání. Expirace a podporovaná revokace mají doložený výsledek ve verifieru. Z ověřeného PID vznikne EAA, které lze uložit do peněženky a předložit.

[PID Issuer v0.11.3](https://github.com/eu-digital-identity-wallet/eudi-srv-pid-issuer/tree/v0.11.3) · [EUDIPLO Wallet Attestation](https://github.com/EUDIPLO/eudiplo/blob/v11.2.0/apps/docs/docs/trust/attestation.md) · [EUDIPLO Attribute Provider](https://github.com/EUDIPLO/eudiplo/blob/v11.2.0/apps/docs/docs/issuance/attribute-provider.md)
