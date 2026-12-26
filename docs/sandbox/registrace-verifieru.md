# Registrace verifieru registrátoru

Krok 1 konsolidace PKI (issue #105). Verifier registrátoru
(`rp-verifier.sandbox.walletmap.eu`) se zaregistruje standardním způsobem
jako relying party v registrátoru a jeho přístupový certifikát (WRPAC)
vydá EJBCA skrz registrátor. Registrační certifikát (WRPRC) podepíše
registrátor přes RC signer mimo EJBCA; není to X.509 certifikát, ale
podepsaný JWT token.

Slepice a vejce: přihlášení do registrátoru běží přes tento verifier,
takže první registrace proběhne ještě přes bootstrap certifikáty
verifieru. Teprve po ní se verifier přepne na registrované certifikáty.
Bootstrap cesta zůstává jako návratová: bez Secretu
`rp-verifier-registration` etapa 05 připraví bootstrap certifikáty
jako předtím.

## Předpoklady

- Nasazená verze UI registrátoru 0.3.0, nový image registrátoru
  (intended use přihlášení `rp-verifier-1`, DNS SAN v CSR) a etapa 05
  s bootstrap intended use `rp-verifier-1`. Pořadí nasazení řeší Ferda
  přes GitHub Actions; postup níže začíná až po jejím potvrzení.
- Peněženka v telefonu s operátorským mdoc PID (`sandbox-operator`).
  SD-JWT formát k přihlášení do registrátoru nestačí.
- EJBCA CA je v LoTE `WRPACProviders` (nasazeno 26. 12. 2026,
  sequence 7). Peněženka si LoTE cachuje 24 hodin; pokud prezentace
  hlásí neověřenou relying party, restartuj aplikaci peněženky.

## Postup operátora

1. Otevři `https://registrator.sandbox.walletmap.eu/` v prohlížeči.
   Na telefonu pak použij odkaz do peněženky, na počítači QR kód.
2. Klikni **Přihlásit se PID** a v peněžence potvrď předložení mdoc PID.
   Registrátor žádá jméno, příjmení, datum narození, vydávající autoritu
   a zemi. Úspěch: stránka ukáže „Přihlášeno PID. Session platí
   30 minut.“ a objeví se sekce průvodce registrací.
3. V průvodci vyber šablonu **RP Verifier registrátoru**. Zkontroluj
   předvyplněná pole, hlavně:
   - obchodní název `RP Verifier sandbox`,
   - Support URI `https://rp-verifier.sandbox.walletmap.eu/` (z jeho
     hostu vznikne DNS SAN přístupového certifikátu pro `client_id`
     `x509_san_dns:rp-verifier.sandbox.walletmap.eu`),
   - intended use identifier `rp-verifier-1`,
   - účel „Přihlášení operátora do registrátoru RP“,
   - identifikátor a kontakty (sandboxové zástupné hodnoty).
4. Klikni **Spustit registraci**. Průvodce vytvoří chybějící entity
   registrátoru a existující znovu použije, takže opakování po chybě
   nevytváří duplicity. Úspěch: výpis kroků s ID entit, `wrp_id` a
   `intended_use_id`, cílový Secret `rp-verifier-registration`.
   Hodnoty `wrp_id` a `intended_use_id` se samy předvyplní do sekce
   certifikátů níže.
5. V sekci **Certifikáty a Secret** zkontroluj cílový Secret
   `rp-verifier-registration` a klíč `registration.jwt`. Heslo PKCS#12
   nech prázdné; backend ho vygeneruje a uloží jen do Secretu. Klikni
   **Vygenerovat a zapsat do Secretu** a potvrď přepsání klíčů.
6. Úspěch: odpověď se zapsanými klíči `access.p12`,
   `access.p12.password`, `intended-use-id` a `registration.jwt`
   v Secretu `rp-verifier-registration`. Hodnoty se v UI nezobrazí a
   nikam je nekopíruj.
7. Napiš Ferdě, že registrace proběhla (stačí čas a případná chybová
   hláška, pokud něco selhalo).

## Přepnutí verifieru (Ferda, GitHub Actions)

1. Ferda znovu spustí workflow etapy 05 (`stage-05.yaml`). Etapa
   najde Secret `rp-verifier-registration`, z P12 vytáhne jen listový
   certifikát bez řetězu CA, ověří SAN DNS
   `rp-verifier.sandbox.walletmap.eu` a postaví keystore verifieru
   (alias `rp-verifier-access`). Do `rp-verifier-env` uloží hesla,
   intended use `rp-verifier-1` a registrovaný WRPRC. Když SAN chybí,
   etapa selže s jasnou hláškou a verifier zůstane na bootstrap
   certifikátech.
2. Etapa verifier restartuje. Ferda ověří veřejné endpointy a veřejný
   seznam registrací `/wrp`.
3. Operátor zopakuje přihlášení v UI registrátoru (kroky 1–2 výše).
   Úspěch znamená, že peněženka přijala registrovaný přístupový
   certifikát z EJBCA i registrovaný WRPRC.

## Návratová cesta

Smazání Secretu `rp-verifier-registration` v clusteru (přes GitHub
Actions) a opakování etapy 05 vrátí verifier na bootstrap certifikáty
z etapy 03. Registrace v registrátoru tím nezaniká; certifikáty lze
kdykoli znovu vygenerovat opakováním postupu výše.
