# 09 Volitelná XML TL a LoTL

## Podmínka zahájení

Etapu spustit po potvrzení případu, který vyžaduje ETSI TS 119 612, například test agregace národních TL nebo důvěry QEAA. Zaznamenat cílového konzumenta a scénář do tohoto souboru. Podmínka dokončení jádra používá podepsané LoTE podle ETSI TS 119 602. Etapa se nespouští, dokud není potvrzený scénář. Nic z této etapy zatím není nasazené.

## Práce

- Nasadit referenční Trusted List Manager do namespace `edw-sbx`. Při nasazení nechat bootstrap podle [plánu](../plan.md#databáze-a-bootstrap) založit na stávající MariaDB na `hamp.r73.info` vlastní databázi a aplikační účet a zapsat aplikační údaje do Kubernetes Secretu. Připravit roli operátora, sandboxový XML podpisový certifikát a potřebné přihlášení.
- Vytvořit testovací národní XML TL a sandboxovou LoTL s odkazem na ni. Publikovat je pod `trust.sandbox.walletmap.eu` a připnout důvěryhodné podpisové certifikáty v cílovém konzumentovi.
- Zdokumentovat verze a obnovu seznamů. Podle zvoleného scénáře ověřit načtení a aktualizaci TL přes LoTL.

## Akceptace

Cílový konzument ověří podpisy vlastní LoTL a zahrnuté TL a podle předem popsaného scénáře přijme očekávanou důvěryhodnou službu.

[Referenční Trusted List Provider](https://github.com/eu-digital-identity-wallet/eudi-docs-site/blob/main/docs/build/supporting-ecosystem-services/trusted-list-service.md)
