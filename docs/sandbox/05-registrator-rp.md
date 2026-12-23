# 05 Registrátor RP a bootstrap

## Výsledek

Operátor se přihlásí do referenčního registrátoru pomocí lokálního PID. Zaregistruje PID Issuer jako poskytovatele PID a EUDIPLO jako RP pro ověřování. Výstupem jsou použitelné přístupové certifikáty (WRPAC) a registrační certifikáty (WRPRC).

## Stav této revize

Git obsahuje schéma MariaDB registrátoru, doplněné charty EJBCA, RC signeru, verifieru, registrátoru a interní TSA a ruční workflow `.github/workflows/stage-05.yaml`. Chart verifieru používá sandboxový multiplatformní rebuild `ghcr.io/l-ra/wallet-sandbox/rp-verifier:v0.12.3`, protože oficiální image je jen `linux/amd64`. Registrátor a RC signer se publikují pro `linux/amd64` a `linux/arm64`. RC signer `c0ab35cd21b59fe93567ed450e4582eb0918ed40` při startu vyžaduje certifikát TSA a adresu TSA. Etapa 05 proto z existujícího kořene `sandbox-pki` vydá certifikát TSA s EKU `timeStamping`, uloží ho do Secretu `sandbox-tsa` a nasadí interní službu `sandbox-tsa` bez veřejného Ingress. Existující sandboxová PKI se při tom znovu negeneruje. Při selhání rolloutu etapa 05 vypíše stav podů a ne-tajné logy. Veřejné ověření verifieru čte `GET /actuator/health`; kořen `/` vrací přesměrování na Swagger UI. Tato revize cíl nemění. Workflow se spouští jen `workflow_dispatch`. Registrátor se nasadí až když v clusteru existují Secrets `rp-registrar-ejbca` (`client.p12`, `management-ca.pem`) a `rp-registrar-env` (`CLIENTP12_ARCHIVE_PASSWORD`, `EJBCA_USERNAME`, `EJBCA_PASSWORD`).

Klientský P12 už nemusí vznikat ručním krokem v UI. Po Ready EJBCA z etapy 05 lze spustit ruční workflow `.github/workflows/ejbca-registrar-p12.yaml`. To v podu EJBCA přes CLI zapne REST Certificate Management, ponechá `TLS_SETUP_ENABLED=simple`, založí CA `PID Issuer CA - CZ 02` (registrátor `v0.2.2` na ni mapuje zemi CZ) a záložní `PID Issuer CA - EU 02`, vytvoří profily `WRPAC` a zapíše uvedené Secrets. SuperAdmin P12 se nevydává a obsah Secretů se neloguje. Workflow registrátor nenasazuje. Po něm se znovu spustí `stage-05.yaml`. Registrace PID Issuer a EUDIPLO v registrátoru zůstává na operátorovi s PID na telefonu. Tato revize workflow P12 nespouští.

## Práce

1. Nasadit RP Registration Service, EJBCA, Registration RC Signer, interní TSA, stavovou službu a referenční Verifier Endpoint do namespace `edw-sbx`. Aplikační databáze `wallet_sandbox_rp_registrar` a `wallet_sandbox_ejbca` založí bootstrap. Schéma registrátoru je v `rp-registrar/schema/relying_party_reg.sql` bez `CREATE DATABASE` a `USE wrp`. Soubor neobsahuje závěrečné obnovení session proměnných z dumpu; ty bez uložených `@OLD_*` hodnot MariaDB odmítne. RC signer volá TSA interně jako `http://sandbox-tsa:3161`. Image TSA je `ghcr.io/l-ra/wallet-sandbox/sandbox-tsa:0.1.0` pro `linux/amd64` a `linux/arm64`.
2. Registrátor volá verifier jako `https://rp-verifier.sandbox.walletmap.eu/ui/presentations` a EJBCA REST jako `https://ejbca:8443/ejbca/ejbca-rest-api/v1/...`. Důvěru v PID bere z `TRUSTED_CAS_PATH` s PID CA. Bootstrap přístupový certifikát verifieru je z etapy 03, alias `rp-verifier-access`. Verifier `v0.12.3` při startu vyžaduje `intendedUses` s WRPRC. Etapa 05 proto do Secretu `rp-verifier-env` uloží bootstrap WRPRC podepsaný `wrprc-signer`, typ `rc-wrp+jwt`.
3. Přihlásit se s operátorským mdoc PID z etapy 04 (`sandbox-operator`). Registrovat PID Issuer pro vydávání PID a EUDIPLO pro žádost o jméno a příjmení z mdoc PID. Identifikátor subjektu, účel a rozsah zapsat shodně v registraci, certifikátu a DCQL. Výstup je PKCS#12 a kompaktní registrační JWT.
4. Na PID Issuer zapojit vydaný WRPAC a `ISSUER_WRPRC`. V peněžence zapnout *Check Registration Certificates* až po registraci vydavatele.
5. Image registrátoru a signeru musí být v GHCR; publikaci spouští ruční `ghcr-publish.yaml`. Tato revize image nesestavuje.

## Akceptace

Registrátor přijme náš operátorský PID a vydá WRPAC a WRPRC pro EUDIPLO. APK se zapnutou kontrolou registrací po restartu přijme nově vydaný PID. Přístupové certifikáty a registrační JWT patří stejné registrované identitě. Akceptace čeká na merge, publikované image a ruční workflow.

[Nasazení registrátoru](https://github.com/eu-digital-identity-wallet/eudi-srv-web-relyingparty-registration-py#deploy) · [Registration RC Signer](https://github.com/eu-digital-identity-wallet/eudi-srv-web-relyingparty-registration-rprc-signer-java) · [Referenční Verifier Endpoint](https://github.com/eu-digital-identity-wallet/eudi-srv-verifier-endpoint)
