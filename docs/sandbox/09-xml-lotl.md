# 09 Volitelná XML TL a LoTL

## Rozhodnutí

Etapa 09 je přeskočená. Jádro sandboxu zůstává na podepsaných LoTE podle ETSI TS 119 602. XML TL a LoTL podle ETSI TS 119 612 se nenasazují a Trusted List Manager se nespouští.

Důvod: uživatel etapu 09 vyřadil. Podmínka dokončení jádra používá `PIDProviders`, `WRPACProviders`, `WRPRCProviders`, `WalletProviders` a `PubEAAProviders` na `https://trust.sandbox.walletmap.eu/`. Agregace národních XML TL ani důvěra QEAA přes LoTL do tohoto rozsahu nepatří.

## Stav

Nic z této etapy není v Gitu připravené k nasazení a na cíli nic z ní neběží. Případný pozdější návrat vyžaduje nové zadání a samostatnou etapu. Do té doby se chart, databáze ani publikace XML seznamů nepřipravují.
