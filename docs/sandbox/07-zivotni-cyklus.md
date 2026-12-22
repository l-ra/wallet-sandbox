# Životní cyklus testovacích dokladů

Tento zápis odděluje tři různé zásahy. Etapa 09 je přeskočená a důvěra zůstává na podepsaných LoTE.

## Změna evidovaných údajů

1. Správce upraví atributy osoby v Keycloak Admin Console realmu `pid-issuer-realm`, nebo změní `keycloak/persons.json` a znovu spustí workflow etapy 04.
2. Držitel v peněžence znovu vydá PID. Nový doklad nese změněné jméno nebo příjmení.
3. Starý doklad zůstává v peněžence, dokud nevyprší nebo není revokován. Nové vydání starý mdoc ani SD-JWT samo neruší.

Deaktivace účtu (`enabled: false`) zabrání novému vydání. Už vydaný doklad deaktivace sama nerevokuje.

## Expirace

PID Issuer `v0.11.3` vydává mdoc i SD-JWT PID s platností `P31D`. Po expiraci verifier doklad odmítne. Obnova je nové vydání z Keycloaku, ne prodloužení starého dokladu.

Testovací EAA z EUDIPLO má `lifeTime` 86400 sekund. Po expiraci prezentace EAA selže.

## Revokace dokladu

PID Issuer zapisuje stav do služby status list. Veřejné čtení je na `https://status.sandbox.walletmap.eu`. Zápis zůstává uvnitř clusteru. Revokovaný PID verifier odmítne při `statusCheckMode` `strict`.

EUDIPLO u EAA používá `statusManagement: true`. Revokace jde přes správu vydaných dokladů tenantu `sandbox`.

Připnutý PID Issuer v této revizi nemá v Gitu samostatné veřejné API pro revokaci konkrétního PID. Pokud cílové API revokaci jednoho dokladu neumožní, akceptace doloží expiraci a deaktivaci účtu a mezeru zapíše do worklogu.

## Místní reset peněženky

Reset smaže doklady a klíče jen v telefonu. Účet v Keycloaku, stav na status listu a registrace RP zůstanou. Po resetu je potřeba znovu inicializovat peněženku a znovu vydat PID.

Centrální revokace instance peněženky přes Wallet Provider do tohoto rozsahu nepatří.
