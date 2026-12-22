# 05 Registrátor RP a bootstrap

## Výsledek

Operátor se přihlásí do referenčního registrátoru pomocí lokálního PID. Zaregistruje PID Issuer jako poskytovatele PID a EUDIPLO jako RP pro ověřování. Výstupem jsou použitelné přístupové certifikáty (WRPAC) a registrační certifikáty (WRPRC).

## Práce

1. Nasadit RP Registration Service, EJBCA, Registration RC Signer, stavovou službu a referenční Verifier Endpoint do namespace `edw-sbx` na adresách z [plánu](../plan.md). Deploy účty už existují. Hostitel MariaDB bootstrap účtu je `%`. Aplikační databáze vzniknou až workflow etapy 02. Při nasazení nechat bootstrap podle [plánu](../plan.md#databáze-a-bootstrap) založit na stávající MariaDB na `hamp.r73.info` samostatné databáze a aplikační účty pro registrátor a EJBCA a zapsat aplikační údaje do Kubernetes Secrets. Názvy databází musí používat prefix `wallet_sandbox_`. Aplikační MariaDB účty registrátoru a EJBCA musí dovolit připojení z `edw-sbx`. Připnout verze registrátoru a signeru po ověření jejich rozhraní pro JAdES/COSE. Připravit certifikační a end-entity profily v EJBCA, inicializovat DB schéma registrátoru a připojit stavové seznamy.
2. Nastavit registrátoru URL referenčního verifieru a důvěru v náš PID. Registrátor používá jeho rozhraní `/ui/presentations`. Pro bootstrap použít přístupový certifikát verifieru z vlastní CA, vydaný v etapě 03.
3. Přihlásit se s operátorským mdoc PID z etapy 04. Registrovat PID Issuer pro vydávání PID a EUDIPLO pro žádost o jméno a příjmení z mdoc PID. Zapsat identifikátor subjektu, účel a rozsah shodně v registraci, certifikátu a DCQL dotazu. Podle role zajistit výstup v PKCS#12 a kompaktní registrační JWT.
4. Na straně PID Issueru zapojit vydaný WRPAC a `ISSUER_WRPRC` a ověřit `issuer_info` v podepsaných metadatech. Zapnout v peněžence *Check Registration Certificates*, restartovat ji a vydat PID znovu. Tím se uzavře závislost mezi prvním PID a registrací vydavatele.
5. Zaznamenat ověřený výstup signeru a postup obnovy nebo změny registrace. Pokud je třeba úprava kompatibility, udržovat ji v monorepu, zachovat platný podpis registrátora a pokrýt ji testem s vydaným certifikátem.

## Akceptace

Registrátor přijme náš operátorský PID a vydá WRPAC a WRPRC pro EUDIPLO. APK se zapnutou kontrolou registrací po restartu přijme nově vydaný PID. Přístupové certifikáty a registrační JWT patří stejné registrované identitě.

[Nasazení registrátoru](https://github.com/eu-digital-identity-wallet/eudi-srv-web-relyingparty-registration-py#deploy) · [Registration RC Signer](https://github.com/eu-digital-identity-wallet/eudi-srv-web-relyingparty-registration-rprc-signer-java) · [Referenční Verifier Endpoint](https://github.com/eu-digital-identity-wallet/eudi-srv-verifier-endpoint)
