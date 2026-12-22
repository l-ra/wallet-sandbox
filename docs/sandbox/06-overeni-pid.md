# 06 Ověření PID přes registrované EUDIPLO

## Výsledek

EUDIPLO jako registrovaný relying party ověří prezentaci mdoc PID z vlastního APK a vrátí ověřené hodnoty vybraných atributů.

Etapa 06 začíná až po čisté instalaci z etapy 01. EUDIPLO běží v namespace `edw-sbx` na `https://eudiplo.sandbox.walletmap.eu` a `https://eudiplo-api.sandbox.walletmap.eu`.

## Práce

- Připravit EUDIPLO tenant `sandbox` a samostatného klienta s rolemi pro práci v tenantu. Konfiguraci uchovat jako verzovanou šablonu nebo bundle s odkazy na tajné hodnoty.
- Pro konfiguraci prezentace zpracovat PKCS#12 z registrátoru do formátu pro import klíče a řetězce v EUDIPLO. Nastavit účel `access`, použít odpovídající `accessKeyChainId` a vložit registrační JWT do `registration_cert.jwt`. Ověřit, že request object uvádí JWT ve `verifier_info`, klientské ID používá `x509_hash` a identifikátor subjektu souhlasí v obou certifikátech.
- Nastavit DCQL pro `mso_mdoc` PID a jen jméno a příjmení v odpovídajícím namespace. Při ověření vyžadovat důvěru v náš PID Issuer přes příslušný LoTE a podle profilu kontrolovat stav. Ponechat kontrolu rozsahu registrace v EUDIPLO.
- Vygenerovat QR ve Web Clientu. V APK se zapnutou kontrolou registrací ověřit zobrazeného RP, účel, souhlas a konečný výsledek relace. Zapsat verzi APK, verze služeb a ID testovací relace bez hodnot PID.

## Akceptace

Prezentace projde a vrátí pouze požadované a odsouhlasené atributy. Zrušení uživatelem nevrátí údaje. V oddělené testovací konfiguraci EUDIPLO odmítne žádost nebo konfiguraci mimo rozsah certifikátu. Tok z čisté instalace splní podmínku dokončení jádra z [plánu](../plan.md).

[EUDIPLO registrační certifikáty v11.3.0](https://github.com/EUDIPLO/eudiplo/blob/v11.3.0/apps/docs/docs/trust/registration-certificates.md) · [Import klíčů v EUDIPLO](https://github.com/EUDIPLO/eudiplo/blob/v11.3.0/apps/docs/docs/trust/keys-and-certificates.md#import-a-key-and-certificate)
