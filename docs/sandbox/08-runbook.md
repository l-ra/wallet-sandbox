# Runbook sandboxu

Tento postup opakuje nasazení, provoz a zkoušku obnovy z připnuté revize. Cíl se mění jen přes GitHub Actions. Tajné hodnoty do Gitu, worklogu ani logu nepatří. Etapa 09 je přeskočená a důvěra zůstává na podepsaných LoTE. Skutečný stav nasazených komponent je v [shrnutí nasazení](nasazeni-shrnuti.md).

Veřejná rozhraní se ověřují přímými HTTPS requesty na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká.

## Předpoklady

- Kontrola přístupů a bootstrap účty `wallet_sandbox_deploy` jsou hotové. MariaDB účet musí mít `GRANT OPTION` na `wallet_sandbox_%`. Po změně tohoto grantu se nejdřív znovu spustí `db-deploy-bootstrap.yaml` a teprve potom `app-db-bootstrap.yaml`.
- GitHub secrets a databázové variables existují podle [github-secrets.md](../github-secrets.md).
- DNS `*.sandbox.walletmap.eu` míří na `hamp.r73.info`.
- Image registrátoru, signeru, TSA, Keycloak ABCA a rozcestníku jsou v GHCR po ručním `ghcr-publish.yaml`.
- Připnuté verze jsou v [docs/versions.md](../versions.md).

## Pořadí nasazení

Všechny provozní releasy patří do namespace `edw-sbx`.

1. `helm-install.yaml` s chartem `eudiplo`, release `default`. Chart i běžící release jsou 11.3.0.
2. `eudiplo-accept.yaml` založí tenant `sandbox` a uloží zálohu EUDIPLO do `$HOME/wallet-sandbox/backups/eudiplo/`.
3. `pki-lote.yaml` založí `sandbox-pki`, publikuje LoTE na `https://trust.sandbox.walletmap.eu/` a připraví truststore.
4. Pokud se změnil MariaDB grant deploy účtu, nejdřív `db-deploy-bootstrap.yaml`. Potom `app-db-bootstrap.yaml` nebo bootstrap uvnitř dalších workflow založí provozní databáze a Kubernetes Secrets v `edw-sbx`.
5. `stage-04.yaml` nasadí Trust Validator, Status List, Keycloak, Wallet Provider a PID Issuer, importuje realm a syntetické osoby.
6. `helm-install.yaml` s chartem `access-ca` založí podřízenou CA pod bootstrap WRPAC CA a nasadí access-ca; potom `pki-lote.yaml` znovu publikuje LoTE s entitou access-ca.
7. `stage-05.yaml` nasadí interní TSA, RC signer, verifier a registrátor, který přístupové certifikáty vydává přes access-ca (token ze Secretu `access-ca-auth`). TSA nemá veřejný Ingress; RC signer ji volá jako `http://sandbox-tsa:3161`.
8. Operátor v registrátoru zaregistruje PID Issuer a EUDIPLO. PKCS#12 a registrační JWT patří do Secretu `eudiplo-rp-registration`.
9. `stage-06.yaml` importuje přístupový klíč a DCQL pro mdoc PID.
10. `stage-07.yaml` nasadí `eaa-provider` a připraví SD-JWT PID i testovací EAA.
11. `android-apk.yaml` sestaví APK. Podepsané release vyžaduje podpisové GitHub secrets.
12. Po publikaci image `rozcestnik` spusťte `helm-install.yaml` s chartem `rozcestnik`, release `rozcestnik` a namespace `edw-sbx`. Veřejná adresa je `https://rozcestnik.sandbox.walletmap.eu`.

Bez `KUBECONFIG` workflow cluster nemění. Workflow na cíl nespouštějte, dokud o to uživatel výslovně nepožádá.

## Databáze

Aplikace se připojují ke stávajícím instancím PostgreSQL a MariaDB na `hamp.r73.info`. Bootstrap najde Ready pod pojmenovaného StatefulSetu a SQL spustí přes `kubectl exec`.

| Služba | Engine | Provozní databáze | Secret |
| --- | --- | --- | --- |
| Keycloak | PostgreSQL | `wallet_sandbox_keycloak` | `keycloak-db` |
| PID Issuer | PostgreSQL | `wallet_sandbox_pid_issuer` | `pid-issuer-db` |
| Wallet Provider | PostgreSQL | `wallet_sandbox_wallet_provider` | `wallet-provider-db` |
| Registrátor RP | MariaDB | `wallet_sandbox_rp_registrar` | `rp-registrar-db` |

EUDIPLO používá SQLite na PVC `eudiplo-data`, ne aplikační SQL databázi. Status List a trust publikace drží data na PVC, access-ca evidenci vydaných certifikátů na PVC `access-ca-data`.

## Veřejné adresy

| Služba | Adresa |
| --- | --- |
| EUDIPLO UI | `https://eudiplo.sandbox.walletmap.eu` |
| EUDIPLO API | `https://eudiplo-api.sandbox.walletmap.eu` |
| PID Issuer | `https://pid.sandbox.walletmap.eu` |
| Keycloak | `https://idp.sandbox.walletmap.eu` |
| Wallet Provider | `https://wallet-provider.sandbox.walletmap.eu` |
| Registrátor RP | `https://rp-registry.sandbox.walletmap.eu` |
| Verifier registrátoru | `https://rp-verifier.sandbox.walletmap.eu` |
| Stavové seznamy | `https://status.sandbox.walletmap.eu` |
| LoTE | `https://trust.sandbox.walletmap.eu` |
| Rozcestník a architektura | `https://rozcestnik.sandbox.walletmap.eu` |
| Access CA (jen health, `/ca.crt`, CRL) | `https://access-ca.sandbox.walletmap.eu` |

TLS je per host přes cert-manager a `letsencrypt-issuer`. Vydávací API access-ca, RC signer, Trust Validator a `eaa-provider` zůstávají interní.

## Záloha

Provozní záloha patří do `$HOME/wallet-sandbox/backups/sandbox/<UTC>/` na cílovém serveru. Adresář má práva `0700`, archiv `0600`.

Záloha obsahuje:

- dump provozních databází aplikačními účty,
- Opaque Kubernetes Secrets z `edw-sbx` kromě Helm release Secretů,
- PVC EUDIPLO, Status List, trust a access-ca, pokud pody existují.

Zálohu EUDIPLO samotného dál umí `eudiplo-accept.yaml` do `$HOME/wallet-sandbox/backups/eudiplo/`. Podpis APK zálohujte z `~/.config/wallet-sandbox/apk-signing/`.

## Zkouška obnovy

Běžný provoz zůstává v `edw-sbx`. Izolovaný namespace `edw-sbx-restore` je jen výjimka pro tuto zkoušku.

1. Spusťte `stage-08.yaml` až po výslovném pokynu.
2. Workflow zazálohuje `edw-sbx` a archiv uloží na cílový server.
3. Stejný bootstrap s `NAMESPACE=edw-sbx-restore` založí databáze `wallet_sandbox_restore_*` a Secrets v restore namespace.
4. Dumpy se obnoví do restore databází. Provozní databáze se nemění.
5. Ostatní Opaque Secrets se zkopírují do `edw-sbx-restore`. Databázové Secrets zůstanou z bootstrapu.
6. Charty se nainstalují s `ingress.enabled=false`, aby restore nepřepsal veřejné hosty.
7. Svazky se obnoví, vybrané Deploymenty se restartují a ověří se `MASTER_SECRET` i Ready stav. Hodnoty se nevypisují.

Restore namespace nesmí dostat veřejný Ingress na `*.sandbox.walletmap.eu`.

## Provozní kroky

Založení osoby: doplnit `keycloak/persons.json` nebo založit účet v Admin Console realmu `pid-issuer-realm` a znovu spustit `stage-04.yaml`. Hesla vznikají ve workflow a patří do Secretu `sandbox-persons`. Operátor je na svém stroji s `kubectl` a kubeconfigem vypíše příkazem `python3 scripts/local-print-keycloak-passwords.py`. Výchozí kubeconfig je `$HOME/.kube/config`. Výstup je tajný a nepatří do chatu, issues ani logů.

Změna údajů: upravit atributy v Keycloaku a znovu vydat PID. Podrobnosti jsou v [07-zivotni-cyklus.md](07-zivotni-cyklus.md).

Deaktivace: v Admin Console nastavit účet na disabled. Nový PID pak vzniknout nesmí. Už vydaný doklad deaktivace sama nerevokuje.

Vydání dokladu: tester v APK požádá o mdoc PID nebo SD-JWT PID. EAA se vydá po ověření PID přes EUDIPLO.

Revokace: PID zapisuje stav na Status List. EAA revokuje správa tenantu `sandbox`. Pokud PID Issuer revokaci jednoho dokladu veřejně neumí, doložte expiraci a deaktivaci a mezeru zapište.

Registrace RP: operátor `sandbox-operator` se přihlásí PID do registrátoru a zaregistruje vydavatele i EUDIPLO.

Obnova certifikátů a LoTE: znovu spusťte `pki-lote.yaml`. Číslo vydání a `NextUpdate` se posunou. APK musí mít aktuální certifikát podepisovatele LoTE.

APK: sestavit `android-apk.yaml`, stáhnout `app-sandbox-debug.apk` nebo `app-sandbox-release.apk`, nainstalovat na fyzický telefon, další sestavu se stejným podpisem aktualizovat přes první. Poslední úspěšné sestavení před oddělenými artefakty je běh [51426389929](https://github.com/l-ra/wallet-sandbox/actions/runs/51426389929) z commitu `dd5aa29`; tehdejší zip obsahoval `sandbox/debug/app-sandbox-debug.apk` a `sandbox/release/app-sandbox-release.apk`. Instalace i opakovaná aktualizace APK na fyzickém telefonu proběhly a operátorský PID je v peněžence v obou formátech.

Do záznamů patří ID relace, verze APK a verze služeb. Hodnoty PID, hesla ani obsah Secretů se nezapisují.
