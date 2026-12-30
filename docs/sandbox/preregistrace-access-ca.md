# Přeregistrace na certifikáty z access-ca

Postup pro Lu po odstranění EJBCA (issue #162, krok 6). Registrátor
i hub shim už vydávají přístupové certifikáty přes access-ca a LoTE
`WRPACProviders` (sekvence 8) nese entitu `Wallet Sandbox Access CA`.
Verifier registrátoru a PID Issuer ale zatím běží na přístupových
certifikátech z EJBCA, proto EJBCA CA v LoTE zůstává. Přeregistrace
vyžaduje operátorský mdoc PID na telefonu, proto ji dělá Lu; přepnutí
služeb potom Ferda přes GitHub Actions.

Průvodce registrací v UI je idempotentní: existující entity znovu
použije, opakování nevytváří duplicity. Vygenerování certifikátů
přepíše klíče v cílovém Secretu novým přístupovým certifikátem
z access-ca a novým WRPRC. Hodnoty Secretů se v UI nezobrazují
a nikam se nekopírují.

## Doporučené pořadí

Certifikáty pro PID Issuer i verifier vygeneruj v jedné přihlášené
session, teprve potom se služby přepnou. Přihlášení do registrátoru
tak po celou dobu běží přes dosavadní certifikát verifieru a nevznikne
slepice a vejce, kdyby peněženka nový certifikát verifieru odmítla.

1. Otevři `https://registrator.sandbox.walletmap.eu/`, klikni
   **Přihlásit se PID** a v peněžence potvrď předložení mdoc PID.
   Úspěch: „Přihlášeno PID. Session platí 30 minut.“
2. Šablona **PID Issuer**: zkontroluj Support URI
   `https://pid.sandbox.walletmap.eu/`, intended use identifier
   `pid-issuer-1` (id `1` patří jinému WRP) a cílový Secret
   `pid-issuer-registration`. Spusť registraci, pak v sekci
   certifikátů nech heslo PKCS#12 prázdné, klikni **Vygenerovat
   a zapsat do Secretu** a potvrď přepsání klíčů. Úspěch: zapsané
   klíče `access.p12`, `access.p12.password`, `registration.jwt`.
3. Šablona **RP Verifier registrátoru**: zkontroluj obchodní název
   `RP Verifier sandbox`, Support URI
   `https://rp-verifier.sandbox.walletmap.eu/`, intended use
   identifier `rp-verifier-1` a cílový Secret
   `rp-verifier-registration`. Spusť registraci a stejně vygeneruj
   certifikáty do Secretu. Úspěch: klíče `access.p12`,
   `access.p12.password`, `intended-use-id`, `registration.jwt`.
4. Napiš Ferdě, že certifikáty jsou vygenerované (stačí čas a případná
   chybová hláška). Ferda spustí etapu 04 (`stage-04.yaml`, přepne
   PID Issuer na nový certifikát a WRPRC) a etapu 05
   (`stage-05.yaml`, přepne verifier) a ověří veřejné endpointy.
5. Ověření na telefonu: vyčisti cache LoTE v peněžence nebo restartuj
   aplikaci (cache platí 24 hodin). Znovu se přihlas do registrátoru
   PID a znovu vydej PID se zapnutou kontrolou registračních
   certifikátů. Obojí musí projít bez hlášky o neověřené relying
   party a bez „Issuance blocked“.
6. WRPRC PID Issueru z registrace před UI 0.3.13 pokrývá jen PID
   credential; mDL a learning credential peněženka se zapnutou
   kontrolou registrací zablokuje. Opakované spuštění šablony
   PID Issuer registraci rozšíří o všechny nabízené typy včetně
   entitlements a po novém vygenerování certifikátů a etapě 04 je
   kryje i nový WRPRC. Od UI 0.3.14 šablona přidává i entitlement
   `PUB_EAA_Provider` pro mDL (veřejnoprávní attestation) a nový
   WRPRC bere stav ze země `RC` Status Listu podepisované listem
   pod WRPRC Status CA z LoTE `WRPRCProviders` místo země `CZ`
   pod PID Status CA; obojí bylo potřeba, aby peněženka se
   zapnutou kontrolou registrací mDL neblokovala (30. 12. 2026).
   Po etapě 04 ověř znovu vydání mDL se zapnutou kontrolou;
   metadata i LoTE si peněženka cachuje, takže před ověřením
   případně restartuj aplikaci.

Když přihlášení po přepnutí verifieru selže, návrat je smazání klíčů
Secretu `rp-verifier-registration` přes GitHub Actions a opakování
etapy 05; verifier se vrátí na bootstrap certifikáty a registrace
v registrátoru tím nezaniká. Obdobně u PID Issueru vyprázdnění
Secretu `pid-issuer-registration` a etapa 04.

## EUDIPLO přes hub shim

1. V UI registrátoru po přihlášení PID zkopíruj token pro hub
   (`hash_pid`). Token neexpiruje se session UI; čerstvý je potřeba,
   jen když EUDIPLO při Load Organizations vrátí 401.
2. V EUDIPLO u registrace přes hub zadej Organization ID
   `3f6b8f2e-7a1c-4d5e-9b0a-1c2d3e4f5a6b` (Wallet Sandbox) a token.
   Hub shim běží na `https://registrator.sandbox.walletmap.eu/hub`.
3. Klikni **Request Certificate**. Přístupový certifikát teď vydá
   access-ca s `organizationIdentifier=EORCZ-CZ-SANDBOX-001` a SAN
   DNS i URI hostu `eudiplo.sandbox.walletmap.eu`, takže uložení
   WRPRC s identitou `EORCZ-CZ-SANDBOX-001` už nemá narazit na
   nesoulad identity. Úspěch: EUDIPLO uloží přístupový i registrační
   certifikát bez chyby.
4. Ověř registrovanou prezentaci PID z peněženky přes EUDIPLO
   (jméno a příjmení z mdoc PID). Tím je splněná podmínka dokončení
   jádra z plánu.

## Po přeregistraci všech tří

Až verifier, PID Issuer i EUDIPLO pojedou na certifikátech
z access-ca, lze dokončit úklid EJBCA:

1. Odebrat entitu EJBCA CA z LoTE: smazat ConfigMap
   `ejbca-ca-certs` přes GitHub Actions a znovu publikovat LoTE
   workflow `pki-lote.yaml`; ověřit, že `WRPACProviders` nese už jen
   bootstrap WRPAC CA a access-ca.
2. Smazat zbylé EJBCA Secrets (`ejbca-db`, `ejbca-env`,
   `rp-registrar-ejbca`, `rp-registrar-env`), PVC `ejbca-data`
   a MariaDB databázi `wallet_sandbox_ejbca` s aplikačním účtem.
3. Přegenerovat snapshot PKI rozcestníku, aby EJBCA CA zmizela
   i ze záložek Certifikáty a Strom.
