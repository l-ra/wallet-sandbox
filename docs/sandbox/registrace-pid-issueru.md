# Registrace PID Issueru

PID Issuer (`pid.sandbox.walletmap.eu`) se zaregistruje standardním
způsobem v registrátoru, stejně jako verifier registrátoru
([registrace-verifieru.md](registrace-verifieru.md)): přístupový
certifikát (WRPAC) vydá access-ca skrz registrátor, registrační certifikát
(WRPRC) podepíše registrátor přes RC signer.

Důvod: se zapnutou kontrolou registračních certifikátů v peněžence
vydání PID zablokuje hláška „Issuance blocked“, dokud PID Issuer běží
na bootstrap přístupovém certifikátu. Bootstrap cesta zůstává jako
návratová: bez úplného Secretu `pid-issuer-registration` etapa 04
připraví bootstrap certifikáty jako předtím.

## Předpoklady

- Nasazené UI registrátoru 0.3.13 (šablona PID Issuer cílí do Secretu
  `pid-issuer-registration`, Support URI
  `https://pid.sandbox.walletmap.eu/` kvůli SAN přístupového
  certifikátu) a etapa 05, která prázdný cílový Secret předvytvoří
  (RBAC UI nepovoluje `create` s `resourceNames`).
- Peněženka s operátorským mdoc PID. Přihlášení do registrátoru už
  běží přes registrovaný verifier.

## Postup operátora

1. Otevři `https://registrator.sandbox.walletmap.eu/`, přihlas se PID.
2. V průvodci vyber šablonu **PID Issuer**. Zkontroluj Support URI
   `https://pid.sandbox.walletmap.eu/` a cílový Secret
   `pid-issuer-registration`, spusť registraci (idempotentní).
3. V sekci certifikátů nech cílový Secret `pid-issuer-registration`
   a klíč `registration.jwt`, vygeneruj a ulož. Úspěch: klíče
   `access.p12`, `access.p12.password`, `registration.jwt`.
4. Etapa 04 (`stage-04.yaml`) pak přepne PID Issuer: keystore alias
   `access-certificate` postaví z registrovaného certifikátu (jen
   listový, s kontrolou SAN DNS `pid.sandbox.walletmap.eu`; při
   chybějícím SAN zůstane bootstrap) a `ISSUER_WRPRC` v Secretu
   `pid-issuer-env` nahradí registrovaným WRPRC. Existující bootstrap
   `ISSUER_WRPRC` přepnutí nebrání.
5. Ověření: znovu vydat PID v peněžence se zapnutou kontrolou
   registračních certifikátů; vydání nesmí být zablokované.

Šablona kryje všechny typy, které PID Issuer nabízí v metadatech
(PID mdoc i SD-JWT, mDL, learning credential) včetně entitlements
`PID_Provider` a `Non_Q_EAA_Provider`. Průvodce existující registraci
synchronizuje přes update endpointy registrátoru, takže opakované
spuštění šablony a nové vygenerování certifikátů vydá WRPRC s celým
pokrytím; bez toho peněženka se zapnutou kontrolou registrací mDL
a learning credential zablokuje jako nekryté. Změna nastavení
*Check Registration Certificates* v peněžence platí až po restartu
aplikace.

Návrat: vyprázdnit Secret `pid-issuer-registration` a znovu spustit
etapu 04; keystore se vrátí na bootstrap přístupový certifikát a
`ISSUER_WRPRC` zůstane registrovaný, dokud se ručně neodstraní
z `pid-issuer-env` (pak etapa 04 podepíše bootstrap).
