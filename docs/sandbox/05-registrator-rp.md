# 05 Registrátor RP a bootstrap

## Výsledek

Operátor se přihlásí do referenčního registrátoru pomocí lokálního PID. Zaregistruje PID Issuer jako poskytovatele PID a EUDIPLO jako RP pro ověřování. Výstupem jsou použitelné přístupové certifikáty (WRPAC) a registrační certifikáty (WRPRC).

## Stav této revize

Git obsahuje schéma MariaDB registrátoru, doplněné charty EJBCA, RC signeru, verifieru a registrátoru a ruční workflow `.github/workflows/stage-05.yaml`. Chart verifieru používá sandboxový multiplatformní rebuild `ghcr.io/l-ra/wallet-sandbox/rp-verifier:v0.12.3`, protože oficiální image je jen `linux/amd64`. Registrátor a RC signer se publikují pro `linux/amd64` a `linux/arm64`. Tato revize cíl nemění. Workflow se spouští jen `workflow_dispatch`. Registrátor se nasadí až když v clusteru existují Secrets `rp-registrar-ejbca` a `rp-registrar-env` s klientským P12 z EJBCA. První start EJBCA a vydání P12 zůstávají součástí ručního běhu po merge.

## Práce

1. Nasadit RP Registration Service, EJBCA, Registration RC Signer, stavovou službu a referenční Verifier Endpoint do namespace `edw-sbx`. Aplikační databáze `wallet_sandbox_rp_registrar` a `wallet_sandbox_ejbca` založí bootstrap. Schéma registrátoru je v `rp-registrar/schema/relying_party_reg.sql` bez `CREATE DATABASE` a `USE wrp`. Soubor neobsahuje závěrečné obnovení session proměnných z dumpu; ty bez uložených `@OLD_*` hodnot MariaDB odmítne.
2. Registrátor volá verifier jako `https://rp-verifier.sandbox.walletmap.eu/ui/presentations` a EJBCA REST jako `https://ejbca:8443/ejbca/ejbca-rest-api/v1/...`. Důvěru v PID bere z `TRUSTED_CAS_PATH` s PID CA. Bootstrap přístupový certifikát verifieru je z etapy 03, alias `rp-verifier-access`.
3. Přihlásit se s operátorským mdoc PID z etapy 04 (`sandbox-operator`). Registrovat PID Issuer pro vydávání PID a EUDIPLO pro žádost o jméno a příjmení z mdoc PID. Identifikátor subjektu, účel a rozsah zapsat shodně v registraci, certifikátu a DCQL. Výstup je PKCS#12 a kompaktní registrační JWT.
4. Na PID Issuer zapojit vydaný WRPAC a `ISSUER_WRPRC`. V peněžence zapnout *Check Registration Certificates* až po registraci vydavatele.
5. Image registrátoru a signeru musí být v GHCR; publikaci spouští ruční `ghcr-publish.yaml`. Tato revize image nesestavuje.

## Akceptace

Registrátor přijme náš operátorský PID a vydá WRPAC a WRPRC pro EUDIPLO. APK se zapnutou kontrolou registrací po restartu přijme nově vydaný PID. Přístupové certifikáty a registrační JWT patří stejné registrované identitě. Akceptace čeká na merge, publikované image a ruční workflow.

[Nasazení registrátoru](https://github.com/eu-digital-identity-wallet/eudi-srv-web-relyingparty-registration-py#deploy) · [Registration RC Signer](https://github.com/eu-digital-identity-wallet/eudi-srv-web-relyingparty-registration-rprc-signer-java) · [Referenční Verifier Endpoint](https://github.com/eu-digital-identity-wallet/eudi-srv-verifier-endpoint)
