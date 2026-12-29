# Pomocné skripty

Skripty pro lokální kontroly, správu GitHub secrets a přípravu nasazení přes GitHub Actions.

| Soubor | Účel |
| --- | --- |
| `ci-access-check.sh` | V Actions ověří dosažitelnost a oprávnění povinných přístupů. Bootstrapové databázové účty ověří přes `kubectl exec` v podu pojmenovaného StatefulSetu; tajné hodnoty nevypisuje a služby nenasazuje. U MariaDB vyžaduje `GRANT OPTION` na `wallet_sandbox_%` a rozpozná escapovaný grant, který `GRANT` na `wallet_sandbox_*` nepovolí. Na pull requestu nesoulad grantu jen vypíše; na `main` a při ručním spuštění kontrolu ukončí. |
| `ci-rp-registrar-access-ca.py` | Po nasazení registrátoru v jeho podu patchovanými funkcemi vydá testovací certifikát přes access-ca, ověří DN/SAN/EKU/CDP, hned ho revokuje a zkontroluje veřejné CRL; token nevypisuje. |
| `ci-rp-registrar-ui-access-ca.py` | Po nasazení UI registrátoru v jeho podu funkcemi hub shimu vydá testovací certifikát přes access-ca z CSR jen s CN, ověří DN/SAN/EKU/CDP, hned ho revokuje a zkontroluje veřejné CRL; token nevypisuje. |
| `test-rp-registrar-access-ca.py` | Lokální test klienta access-ca v image registrátoru proti mocku access-ca; vyžaduje cryptography. |
| `ci-bootstrap-db-deploy.sh` | Najde Ready pod pojmenovaného StatefulSetu a přes `kubectl exec` založí nebo sjednotí deploy účty `wallet_sandbox_deploy`; běží v Actions nebo přes schválený lokální bootstrap. Opakovaný PostgreSQL `ALTER ROLE` neuvádí `NOSUPERUSER`, `NOREPLICATION` ani `NOBYPASSRLS`, protože to účet s `CREATEROLE` bez těchto atributů nesmí. Když správce nemá `ADMIN OPTION` a existující role už má požadovaná oprávnění, bootstrap ji ponechá. MariaDB grant je na `wallet_sandbox_%`; starší escapovaný grant odstraní, pokud existuje. Kontrola v `mysql.db` porovná `HEX(Db)` až po odstranění backslashů a `REVOKE` použije přesnou uloženou hodnotu, protože počet backslashů není pevný. Při selhání vypíše jen redigované chybové řádky klienta, včetně MariaDB `Access denied`. |
| `ci-bootstrap-app-db.py` | V Actions založí aplikační databáze a Kubernetes Secrets; existující Secret nemění a tajné hodnoty nevypisuje. PostgreSQL databázi vlastní bootstrap účet a aplikační roli udělí práva, protože `CREATE DATABASE … OWNER` vyžaduje `SET ROLE`. Opakovaný `ALTER ROLE` neuvádí `NOSUPERUSER`, protože to účet s `CREATEROLE` bez `SUPERUSER` nesmí. `NAMESPACE` smí být `edw-sbx` nebo `edw-sbx-restore`. |
| `ci-prepare-apk-signing.sh` | V Actions zapíše keystore z GitHub secrets do souboru `sign`; klíč negeneruje a hodnoty nevypisuje. |
| `ci-check-apk-strip.sh` | Po sestavení APK ověří čtyři ABI a že `libpodofo.so` je stripped bez `.debug_info`. Tajné hodnoty nečte. |
| `local-apk-signing-secrets.py` | Na stroji uživatele vygeneruje podpis APK do `~/.config/wallet-sandbox/apk-signing/` a předá hodnoty do GitHub secrets přes `gh`; hodnoty nevypisuje. Agent skript nespouští. |
| `local-print-keycloak-passwords.py` | Na stroji operátora s kubectl a kubeconfigem volajícího vypíše hesla Keycloak ze Secretů `keycloak-admin` a `sandbox-persons` v namespace `edw-sbx`. Volitelně vypíše i kopii admin přihlášení z `pid-issuer-env`. Výstup je tajný a patří jen na stdout. Agent skript proti clusteru nespouští. |
| `test-local-print-keycloak-passwords.py` | Testuje lokální výpis hesel Keycloak s náhradou `kubectl`, bez clusteru a bez skutečných hesel. |
| `test-local-apk-signing-secrets.py` | Testuje lokální podpis s náhradami `keytool` a `gh`, bez GitHubu a bez výpisu tajných hodnot. |
| `pki-generate.sh` | Vygeneruje nebo znovu použije sandboxovou PKI v `$HOME/.local/share/wallet-sandbox/pki`; privátní klíče nevypisuje. |
| `test-pki-lote.sh` | Lokálně ověří PKI včetně Wallet Status listu, podpisy LoTE a truststore bez clusteru a bez výpisu tajných hodnot. |
| `test-stage04.sh` | Lokálně ověří sanitizovaný realm, syntetické osoby, SQL a charty etapy 04 bez clusteru a bez výpisu tajných hodnot. |
| `ci-stage04.sh` | V Actions nasadí služby etapy 04; cluster mění jen s kubeconfigem a tajné hodnoty nevypisuje. |
| `ci-stage04.py` | V Actions připraví Secrets, schéma a syntetické osoby etapy 04; tajné hodnoty nevypisuje. Příkaz `rebuild-wallet-keystore` založí alias `wallet-provider` znovu jen s listovým certifikátem, pokud keystore ještě nese vydávající CA. |
| `ci-wallet-provider-leaf.py` | V Actions ověří, že alias `wallet-provider` má jeden certifikát, list ověřuje Wallet Provider CA a Trust Validator ho přijme pro `WalletProviderAttestation`. Certifikáty ani tajné hodnoty nevypisuje. |
| `ci-stage04-verify.sh` | Po nasazení etapy 04 ověří veřejné HTTPS přímými requesty; na adresu Ingress nečeká. |
| `test-stage05.sh` | Lokálně ověří schéma, charty etapy 05 a RFC 3161 odpověď sandboxové TSA bez clusteru. |
| `ci-stage05.sh` | V Actions nasadí služby etapy 05 včetně interní TSA; cluster mění jen s kubeconfigem a tajné hodnoty nevypisuje. Při selhání rolloutu vypíše stav a ne-tajné logy. |
| `ci-stage05.py` | V Actions připraví Secrets, TSA materiál z existujícího kořene a schéma etapy 05; tajné hodnoty nevypisuje. |
| `ci-stage05-verify.sh` | Po nasazení etapy 05 ověří veřejné HTTPS přímými requesty; na adresu Ingress nečeká. |
| `test-ejbca-registrar-p12.sh` | Lokálně ověří skripty a workflow klientského P12 bez clusteru a bez výpisu tajných hodnot. |
| `ci-ejbca-registrar-p12.sh` | V Actions přes `kubectl exec` v Ready podu EJBCA vydá klientský P12 a zapíše Secrets registrátoru; registrátor nenasazuje. |
| `ci-ejbca-registrar-p12.py` | Připraví hesla a zapíše Secrets `rp-registrar-ejbca` a `rp-registrar-env`; tajné hodnoty nevypisuje. |
| `ci-ejbca-registrar-p12-pod.sh` | Uvnitř podu EJBCA zapne REST, založí CA a profily WRPAC a případně vydá P12; výstup CLI neloguje. |
| `ci-ejbca-cleanup.sh` | V Actions přes EJBCA REST z podu registrátoru revokuje testovací certifikáty `CN=Diagnostika WRPAC` podle sériového čísla a ověří stav; end entity `rp-registrar` nemění a tajné hodnoty nevypisuje. |
| `ci-ejbca-diagnose.sh` | V Actions jen čte diagnostiku spojení registrátor a EJBCA; certifikáty nevydává a profily nemění. |
| `test-ejbca-cleanup.sh` | Lokálně ověří workflow úklidu a to, že diagnostika už nevydává testovací certifikát, bez clusteru. |
| `test-stage06.sh` | Lokálně ověří šablony EUDIPLO a převod PKCS#12 etapy 06 bez clusteru a bez výpisu tajných hodnot. |
| `eudiplo-p12-to-import.py` | Převede PKCS#12 na `keyPem` a `crt` pro import do EUDIPLO; tajné hodnoty nevypisuje. |
| `ci-stage06.sh` | V Actions připraví konfiguraci tenantu `sandbox` pro ověření mdoc PID; cluster mění jen s kubeconfigem. |
| `ci-stage06.py` | V Actions importuje přístupový klíč a šablony prezentace; klíče Secretu čte z JSON, protože kubectl jsonpath s tečkou v názvu klíče vrací prázdný řetězec. Tajné hodnoty nevypisuje. |
| `ci-stage06-verify.sh` | Po přípravě etapy 06 ověří veřejné HTTPS přímými requesty; na adresu Ingress nečeká. |
| `test-stage07.sh` | Lokálně ověří šablony SD-JWT, EAA a attribute provider bez clusteru. |
| `test-eaa-provider.py` | Lokálně spustí attribute provider a ověří odvození jména z PID; hodnoty neloguje jako provozní záznam. |
| `ci-stage07.sh` | V Actions nasadí `eaa-provider` a připraví konfiguraci SD-JWT i EAA; cluster mění jen s kubeconfigem. |
| `ci-stage07.py` | V Actions importuje Pub-EAA CA a šablony etapy 07; tajné hodnoty nevypisuje. |
| `ci-stage07-verify.sh` | Po přípravě etapy 07 ověří veřejné HTTPS přímými requesty; na adresu Ingress nečeká. |
| `test-stage08.sh` | Lokálně ověří runbook, bootstrap restore názvů a chart EUDIPLO bez veřejného Ingress. |
| `ci-stage08.sh` | V Actions zálohuje `edw-sbx` a obnoví data do `edw-sbx-restore`; cluster mění jen s kubeconfigem. |
| `ci-stage08.py` | V Actions zálohuje a obnoví databáze, Opaque Secrets a svazky; tajné hodnoty nevypisuje. |
| `ci-pki-lote.sh` | V Actions založí nebo znovu použije Secret `sandbox-pki`, doplní chybějící Wallet Status list, publikuje LoTE na trust PVC a připraví truststore s Wallet Provider CA i Wallet Status CA; cluster mění jen s kubeconfigem. Při selhání rolloutu Trust Validatoru vypíše stav podů a ne-tajné logy. |
| `ci-wallet-status.py` | V Actions vydá Wallet Status list, nainstaluje podpis Status Listu pro `CZ` a `WS`, doplní Wallet Status CA do truststore a ověří živý stavový JWT i důvěru `WalletOrKeyStorageStatus`. Tajné hodnoty nevypisuje. |
| `test-wallet-status.sh` | Lokálně ověří Wallet Status list, oddělený podpis `CZ`/`WS` a workflow bez clusteru a bez výpisu tajných hodnot. |
| `ci-pki-verify.sh` | Po publikaci ověří veřejné LoTE přímými HTTPS requesty; podpis kontroluje proti veřejnému klíči z `openssl x509 -pubkey`. Na adresu Ingress nečeká. |
| `ci-rollout-diagnose.sh` | Při selhání rolloutu vypíše stav Deploymentu, podů, události a ne-tajné logy. Secret ani kubeconfig nevypisuje. |
| `ci-read-pod-logs.sh` | V Actions přečte redigované logy `pid-issuer`, `keycloak`, `wallet-provider` a `trust-validator` v `edw-sbx`. Cluster nemění a tajné hodnoty nevypisuje. |
| `test-read-pod-logs.sh` | Lokálně ověří workflow a redakci čtení logů bez clusteru a bez výpisu tajných hodnot. |
| `ci-trust-validator-url.py` | Po Helm upgradu Keycloak nebo PID Issueru srovná a ověří živou URL `http://trust-validator:8080/trust` a že Trust Validator přijímá `POST /trust`. Po upgradu Trust Validatoru ověří ABCA tvar dotazu. Tajné hodnoty nevypisuje. |
| `test-trust-validator-url.sh` | Lokálně ověří, že Git a `helm-install.yaml` drží Trust Validator URL s cestou `/trust` a kontrolu ABCA dotazu. |
| `helm-lint-all.sh` | Lokálně lintuje a renderuje všechny sandboxové charty bez clusteru. |
| `test-ghcr-publish.sh` | Lokálně ověří, že publikace GHCR staví `linux/amd64` a `linux/arm64` a že charty drží připnuté verze. Image nesestavuje a cluster nemění. |
| `test-rozcestnik.sh` | Lokálně ověří záložky, veřejné hosty, popis komponent a Helm chart rozcestníku bez clusteru. |
| `ci-rozcestnik-verify.sh` | Po nasazení ověří veřejné HTTPS rozcestníku přímými requesty; na adresu Ingress nečeká. |
| `test-app-db-bootstrap.py` | Testuje aplikační bootstrap s náhradou `kubectl`, bez clusteru a skutečných hesel. |
| `resolve-statefulset-pod.py` | Z metadat vypíše Ready pod pojmenovaného StatefulSetu; tajné hodnoty nečte. |
| `ci-eudiplo-secret.sh` | V Actions připraví namespace `edw-sbx` a chybějící Secret `eudiplo-env` z proměnných prostředí; existující Secret nemění. |
| `ci-eudiplo-verify.sh` | Po Helm instalaci EUDIPLO počká na PVC, rollout a certifikáty jednotlivých hostů a ověří veřejné HTTPS a přihlášení root klienta. Na adresu Ingress nečeká; tajné hodnoty nevypisuje. |
| `ci-eudiplo-accept.sh` | Založí testovací tenant `sandbox`, restartuje gateway, ověří HTTPS a tenant a uloží zálohu do `$HOME/wallet-sandbox/backups/eudiplo/` na cílovém serveru. Adresář `uploads` zahrne jen pokud na PVC existuje; tajné hodnoty nevypisuje. |
| `ci-require-kubeconfig.sh` | V Actions uloží kubeconfig do soukromého souboru a nastaví výstup `ready`; bez konfigurace umožní přeskočit zásah do clusteru. |
| `gh-secret-set.sh` | Nastaví jeden GitHub secret přes `gh`; hodnotu načte z prostředí nebo skrytého vstupu a nevypisuje ji. |
| `gh-variable-set.sh` | Nastaví jednu GitHub variable přes `gh`; hodnotu načte z prostředí nebo výzvy, nedá ji na argv a nevypíše ji. |
| `gh-secrets-setup.sh` | Projde očekávané GitHub secrets a variables včetně StatefulSetů databází a nabídne jejich nastavení. |
| `helm-lint.sh` | Lokálně spustí `helm lint` a `helm template` pro zvolený chart v namespace `edw-sbx`, bez připojení ke clusteru. |
| `local-bootstrap-db-deploy.py` | Zajišťuje schválený lokální bootstrap: výpis StatefulSetů a jejich podů, přípravu soukromého env mimo checkout a změnu deploy účtů po potvrzení operátorem. |
| `local-gh-secrets.py` | Z bootstrap.env připraví soukromý all.env s obsahem kubeconfigu a odděleně předá povolené secrets do gh přes stdin, bez source. |
| `install-target-authorized-key.py` | Z `TARGET_SERVER_SSH_KEY` odvodí veřejný klíč a přidá ho do `authorized_keys` cílového účtu; privátní klíč nevypisuje. |
| `test-local-gh-secrets.py` | Ověří lokální přípravu a předání secrets s náhradami podprocesů, bez clusteru nebo GitHubu. |
| `test-gh-variable-set.py` | Ověří nastavení GitHub variable s náhradou `gh`, bez výpisu hodnoty. |
| `test-access-check.py` | Testuje, že kontrola přístupů při chybějících secretech selže a nevypíše hodnoty. |
| `test-install-target-authorized-key.py` | Ověří odvození a předání veřejného klíče s náhradou `ssh`, bez cílového serveru a bez výpisu privátního klíče. |
| `test-resolve-statefulset-pod.py` | Testuje výběr Ready podu StatefulSetu s náhradou `kubectl`, bez clusteru. |
| `test-db-deploy-bootstrap.py` | Testuje databázový bootstrap s náhradou `kubectl`, bez clusteru a skutečných přístupových údajů. |
| `test-local-db-deploy-bootstrap.py` | Testuje lokální bootstrap včetně potvrzení cíle, ochrany env souboru a opakování, bez přístupu ke clusteru. |
| `README.md` | Stručný přehled souborů v této složce. |

Zásahy do cílového prostředí probíhají pouze přes GitHub Actions; výjimkou je výslovně schválený lokální databázový bootstrap. Podrobnosti viz [pravidla repozitáře](../AGENTS.md), [GitHub secrets](../docs/github-secrets.md) a [databázový bootstrap](../docs/database-bootstrap.md). Opakovatelný postup až po `all.env` a předání secrets popisuje [lokální runbook](../docs/local-bootstrap-runbook.md). Kontrola přístupů na cíli už jednou prošla a služby se nenasazovaly.
