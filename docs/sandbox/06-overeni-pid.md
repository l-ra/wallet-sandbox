# 06 Ověření PID přes registrované EUDIPLO

## Výsledek

EUDIPLO jako registrovaný relying party ověří prezentaci mdoc PID z vlastního APK a vrátí ověřené hodnoty vybraných atributů.

Etapa 06 začíná až po čisté instalaci z etapy 01. EUDIPLO běží v namespace `edw-sbx` na `https://eudiplo.sandbox.walletmap.eu` a `https://eudiplo-api.sandbox.walletmap.eu`. Důvěra jádra zůstává na podepsaných LoTE. Etapa 09 je přeskočená.

## Stav této revize

Git obsahuje šablony tenantu `sandbox` v `eudiplo/config/sandbox/`, převod PKCS#12 a ruční workflow `.github/workflows/stage-06.yaml`. Tato revize cíl nemění. Workflow se spouští jen `workflow_dispatch` a bez `KUBECONFIG` cluster nemění. Před během musí existovat tenant `sandbox`, Secret `eudiplo-sandbox-tenant`, publikované LoTE a Secret `eudiplo-rp-registration` s PKCS#12 a registračním JWT z etapy 05. Chart EUDIPLO v Gitu je 11.3.0; na clusteru zatím běží 11.2.0 a upgrade patří do výslovného `helm-install.yaml`.

## Práce

- Tenant `sandbox` a klient `sandbox-admin` zakládá `eudiplo-accept.yaml`. Šablony konfigurace jsou v `eudiplo/config/sandbox/` a odkazují na tajné hodnoty mimo Git.
- PKCS#12 z registrátoru převádí `scripts/eudiplo-p12-to-import.py` na PKCS#8 `keyPem` a řetězec `crt`. Import jde na `POST /api/key-chain/import` s `usageType` `access` a id `eudiplo-access`. Heslo se čte z prostředí, ne z argv.
- Konfigurace `mdoc-pid-name` žádá `mso_mdoc` s `doctype_value` `eu.europa.ec.eudi.pid.1` a jen `given_name` a `family_name`. Důvěra v PID Issuer jde přes `https://trust.sandbox.walletmap.eu/PIDProviders.jwt` s připnutým `verifierX509Der` z veřejného `lote-signer.pem`. `statusCheckMode` je `strict`. Registrační JWT patří do `registration_cert.jwt`. Request object má uvádět JWT ve `verifier_info`, klientské ID `x509_hash` a stejný identifikátor subjektu v přístupovém i registračním certifikátu.
- Oddělená konfigurace `mdoc-pid-overask` žádá navíc `birth_date`. EUDIPLO ji má odmítnout, pokud registrace tento prvek nepokrývá. `allowOverasking` zůstává `false`.
- QR se generuje ve Web Clientu. V APK se zapnutou kontrolou registrací se ověří zobrazený RP, účel, souhlas a konečný výsledek relace. Do záznamu patří verze APK, verze služeb a ID testovací relace bez hodnot PID.

Očekávaný Kubernetes Secret `eudiplo-rp-registration` v `edw-sbx`:

| Klíč | Obsah |
| --- | --- |
| `access.p12` | PKCS#12 přístupového certifikátu EUDIPLO |
| `access.p12.password` | Heslo PKCS#12 |
| `registration.jwt` | Kompaktní registrační JWT |

Secret zakládá až ruční workflow po registraci. Tato revize ho nevytváří.

## Akceptace

Prezentace projde a vrátí pouze požadované a odsouhlasené atributy. Zrušení uživatelem nevrátí údaje. V oddělené testovací konfiguraci EUDIPLO odmítne žádost nebo konfiguraci mimo rozsah certifikátu. Tok z čisté instalace splní podmínku dokončení jádra z [plánu](../plan.md). Akceptace na telefonu čeká na merge, upgrade EUDIPLO na 11.3.0, publikované LoTE, registraci z etapy 05 a výslovné spuštění workflow.

[EUDIPLO registrační certifikáty v11.3.0](https://github.com/EUDIPLO/eudiplo/blob/v11.3.0/apps/docs/docs/trust/registration-certificates.md) · [Import klíčů v EUDIPLO](https://github.com/EUDIPLO/eudiplo/blob/v11.3.0/apps/docs/docs/trust/keys-and-certificates.md#import-a-key-and-certificate)
