# Pravidla pro agenty a přispěvatele

Tento soubor je závazný pro práci v repozitáři `l-ra/wallet-sandbox`. Pravidla i dokumentace psaná agenty jsou v češtině. Identifikátory, cesty, Helm klíče a názvy secretů zůstávají v originále.

## Rozhodnutí

- Změny vstupují do `main` přes větev a pull request. Merge až po review uživatele. Agent PR sám neslučuje.
- Pravidla a dokumentace psaná agenty jsou v češtině.
- Worklog je u každé služby, ve stejném stylu jako `eudiplo/worklogu.txt`.
- Agent ze své relace nemění cílové prostředí (cluster, server `hamp.r73.info`, DNS, databáze, Secrets v clusteru). Změny cíle probíhají jen přes GitHub Actions, s úzce vymezenou výjimkou lokálního databázového bootstrapu níže.

## Úkoly a dokumentace

- Úkoly se zadávají přes GitHub issues. Stav práce se sleduje v issues.
- Podrobnosti práce, rozhodnutí a akceptace se zapisují do dokumentace v repozitáři (`docs/`, readme služby). Issue odkazuje na zadání; dlouhý postup patří do Gitu.
- Každá operace na cílovém prostředí se zapíše do worklogu příslušné služby a musí být opakovatelná: stejný postup z připnuté revize má jít zopakovat podle dokumentace a worklogu.

## Worklog služby

Worklog leží v adresáři služby jako `worklogu.txt` (vzor: `eudiplo/worklogu.txt`).

- Prostý text UTF-8, čeština, bez markdownu.
- Jeden záznam je jeden řádek. Bez časových razítek, nadpisů a číslování.
- Chronologický deník: co se ověřilo, vytvořilo, změnilo a co se neprovedlo.
- Do worklogu nepatří tajné hodnoty, hesla, tokeny, kubeconfig ani obsah PID.
- Nová služba dostane vlastní `worklogu.txt` při první práci na ní.

## Cluster a Helm

- Instalace do Kubernetes jdou přes Helm.
- Vzor clusterové infrastruktury je `eudiplo/`: chart, `values.yaml`, namespace, release, Ingress, PVC, odkazy na Kubernetes Secrets, `helm lint` a `helm template` před instalací.
- Nové služby dostanou chart po vzoru `eudiplo/`. Společné veřejné adresy jsou v `docs/plan.md`. Sandboxové služby patří do namespace `edw-sbx`.
- Helm values obsahují parametry připojení a názvy Kubernetes Secrets. Tajné hodnoty do values, chartu ani Gitu nepatří.
- Před instalací nebo upgradem: lint a render chartu. Instalaci na cíl spouští jen GitHub Actions.

## Matice verzí

- Připnuté verze všech komponent eviduje `docs/versions.md` v Gitu. Při každé změně verze komponenty (vlastní i cizí) se matice aktualizuje ve stejném PR jako změna samotná; nová komponenta dostane řádek při svém zavedení.

## Android APK a odkazy v rozcestníku

- Každý úspěšný build APK publikuje debug i release APK jako assety GitHub Release `apk-<run_number>` (workflow `android-apk.yaml`); artefakty Actions samy o sobě nestačí, bez přihlášení nejdou stáhnout a po 90 dnech expirují. Předchozí verze se z Releases nemažou.
- Po každém buildu APK agent aktualizuje odkazy v rozcestníku (`images/rozcestnik/html/index.html`, karta Android peněženka): nový build se stane aktuálním (debug i release, datum a commit), dosavadní aktuální se přesune mezi předchozí verze a odkazy na všechny předchozí verze zůstávají dostupné. Součástí aktualizace je povýšení verze rozcestníku podle matice verzí, publikace image, nasazení přes GitHub Actions a živé ověření, že stránka i odkazy na stažení fungují.

## Image

- Pokud jsou potřeba vlastní OCI image, publikují se do GHCR (`ghcr.io/<owner>/…`).
- Cizí image (například `ghcr.io/eudiplo/eudiplo`) se připínají verzí. Vlastní image tohoto repozitáře se v Actions sestaví a nahrají do GHCR.

## Tajemství

- Tajemství nikdy nepatří do Gitu, do PR, do worklogu, do dokumentace ani do logů.
- Spravují se jako GitHub secrets a používají se z GitHub Actions. Lokální databázový bootstrap může dočasně uchovávat deploy přístupy v soukromém env mimo checkout, s právy `0600`; administrátorské přístupy se do něj neukládají.
- Skripty `scripts/gh-secret-set.sh` a `scripts/gh-secrets-setup.sh` nastavují GitHub secrets přes `gh`. Neobsahují hodnoty secretů: čtou je z prostředí nebo z výzvy, hodnoty nevypisují a nepředávají je na příkazové řádce.
- Očekávané názvy GitHub secrets popisuje `docs/github-secrets.md`. Skutečné hodnoty v tom souboru nejsou.
- Kubernetes Secrets na clusteru vytváří až workflow (u EUDIPLO vzor `eudiplo/bootstrap-secret.sh`). Agent je ze své relace na cíli nevytváří.

## Přístup k cílovému serveru

- Než je potřeba sahat na cíl, agent požádá uživatele o přístup k cílovému serveru.
- Souřadnice a přihlašovací údaje cíle patří do GitHub secrets, ne do chatu, Gitu ani logů. Pro lokální databázový bootstrap platí výjimka soukromého env popsaná níže.
- Agent nespouští `kubectl`, `helm upgrade`/`install`, SSH ani jiné zásahy proti cílovému clusteru nebo serveru mimo níže vymezený lokální databázový bootstrap. Smí lintovat a renderovat charty lokálně bez připojení k cíli.
- Workflow na cíl nesmí sáhnout, dokud požadované GitHub secrets neexistují. Chybějící secrets znamenají přeskočení instalace, ne improvizovaný přístup z relace agenta.

## Výjimka: lokální založení databázových deploy účtů

- Lokální pi agent smí po výslovném souhlasu uživatele a poskytnutí přístupu spustit bootstrap databázových deploy účtů přímo ze své relace pomocí `scripts/local-bootstrap-db-deploy.py` podle `docs/database-bootstrap.md`.
- Souhlas lze udělit i v relaci, která změnu pravidel připravila; není nutná nová relace ani předchozí merge PR. Tato výjimka nenahrazuje níže požadované potvrzení konkrétního cíle před SQL změnami. Změny v Gitu nadále podléhají pravidlům větve, PR a review.
- Smí číst metadata StatefulSetů, jejich podů a Services v odsouhlaseném rozsahu a navrhnout výběr PostgreSQL a MariaDB. Správa databáze najde Ready pod pojmenovaného StatefulSetu a SQL spustí přes `kubectl exec`. Nesmí číst Kubernetes Secrets, prostředí či logy kontejnerů ani sám hledat hesla.
- Před SQL změnami musí uživateli předložit kontext, namespace, StatefulSet, nalezený pod, kontejner a MariaDB account host `%`. Potvrzení musí dát uživatel, agent je nesmí sám zadat nebo obejít.
- Jedinou povolenou změnou je založení/srovnání účtů `wallet_sandbox_deploy` existujícím bootstrap skriptem. Žádné instalace, nové aplikační databáze, změny Secrets, DNS ani jiné zásahy.
- Deploy přístupy se uloží před SQL změnami do soukromého env mimo checkout s právy `0600`. Agent soubor nečte do kontextu modelu, nevypisuje ani nesourcuje; používají jej jen skripty. Administrátorské údaje zadává operátor skrytým vstupem nebo bezpečně předaným prostředím.
- Při selhání se uchová stejný env pro opakování. Běh se zaznamená do `database-bootstrap/worklogu.txt` s revizí, rozsahem, výsledkem a neprovedenými kontrolami, bez tajných hodnot.
- Další instalace aplikací a jejich databází zůstávají výhradně v GitHub Actions.

## GitHub Actions

- Lint chartů: `.github/workflows/helm-lint.yaml` (bez clusteru).
- Kontrola přístupů: `.github/workflows/access-check.yaml`. Ověřuje dosažitelnost a oprávnění včetně bootstrapových databázových účtů. Databázové účty ověří přes `kubectl exec` v podu pojmenovaného StatefulSetu. Tajné hodnoty nevypisuje a služby nenasazuje.
- Read-only diagnostika sessions EUDIPLO: `.github/workflows/eudiplo-session-diagnose.yaml`, spouštěné ručně (`workflow_dispatch`). Přes management API vypíše stav posledních sessions, tvar credentials bez hodnot PID, události, session log a souhrn issuance konfigurace; z polí session, logu a událostí navíc parametry finálního redirectu AS `pid-login` (názvy parametrů, hodnotu `iss`, boolean shodu `state` s authorize/PAR, přítomnost kódu) a veřejná metadata AS včetně `authorization_response_iss_parameter_supported`. Hodnoty kódu, `state` ani PID se nikdy nevypisují. Cluster ani konfiguraci nemění, tajné hodnoty nevypisuje. Bez `KUBECONFIG` se cíl nemění.
- Čtení logů podů: `.github/workflows/pod-logs.yaml`, spouštěné ručně (`workflow_dispatch`). Čte `kubectl logs` v namespace `edw-sbx` pro `pid-issuer`, `keycloak`, `wallet-provider` a `trust-validator`. Cluster nemění, služby nerestartuje a tajné hodnoty, tokeny, hesla ani klíče nevypisuje. Bez `KUBECONFIG` se cluster nemění.
- Sestavení Android APK: `.github/workflows/android-apk.yaml`, spouštěné ručně (`workflow_dispatch`). Sestaví debug i podepsané release APK varianty `sandbox`, uloží je jako artefakty a publikuje jako GitHub Release `apk-<run_number>`; po buildu platí pravidlo aktualizace odkazů v rozcestníku výše. Zpětnou publikaci staršího buildu z artefaktů dělá `.github/workflows/apk-release-backfill.yaml`.
- Instalace nebo upgrade služby: `.github/workflows/helm-install.yaml`, spouštěné ručně (`workflow_dispatch`). Bez `KUBECONFIG` se cluster nemění. U chartu `rozcestnik` po upgradu počká na rollout a ověří veřejné HTTPS přímým requestem. U chartů `keycloak` a `pid-issuer` po upgradu ověří živou URL Trust Validatoru `http://trust-validator:8080/trust` a že služba přijímá `POST /trust`. U chartu `pid-issuer` ověří i živou hodnotu `ISSUER_PID_SD_JWT_VC_NOTUSEBEFORE=PT0S`. U chartu `trust-validator` doplní Wallet Status CA do truststore, restartuje Deployment, počká na rollout, ověří ABCA tvar dotazu s `WalletProviderAttestation` a `WalletOrKeyStorageStatus` a ověří, že list Wallet Status je pro `WalletOrKeyStorageStatus` důvěryhodný. U chartu `status-list` vydá chybějící Wallet Status i WRPRC Status list, nainstaluje podpis `CZ` z `pid-status`, podpis `WS` z Wallet Status listu a podpis `RC` z WRPRC Status listu, restartuje Deployment a ověří živé stavové JWT všech tří zemí. U chartu `wallet-provider` před upgradem založí alias `wallet-provider` znovu jen s listovým certifikátem, pokud keystore ještě nese vydávající CA, restartuje Deployment, ověří zemi stavových seznamů `WS` a ověří, že Trust Validator list přijme pro `WalletProviderAttestation`. U Keycloaku srovná atribut klienta `eudiw-abca`, protože `--import-realm` existující realm nepřepisuje. Tajné hodnoty nevypisuje. U chartu `access-ca` před upgradem založí podřízenou CA pod bootstrap WRPAC CA a bearer token do Secretů `access-ca` a `access-ca-auth` (existující znovu použije) a po upgradem ověří veřejné health (verze 0.1.1) a CRL, že `/v1` není vidět zvenku, a interní vydání bez AIA caIssuers a revokaci testovacího certifikátu.
- Přístupové certifikáty vydává interní access-ca (issue #162); registrátor i hub shim UI registrátoru ji volají s bearer tokenem ze Secretu `access-ca-auth`. Před upgradem chartu `rp-registrar-ui` v namespace `edw-sbx` workflow `helm-install.yaml` idempotentně zajistí read-only klienta EUDIPLO `registrar-shim-readonly` jen s rolí `issuance:read` a jeho Secret `rp-registrar-ui-eudiplo` (provisioning `scripts/ci-rp-registrar-ui-eudiplo-client.py` přes tenant admina ze Secretu `eudiplo-sandbox-tenant`, ověří čtení konfigurací dokladů a odmítnutí zápisu 403, tajné hodnoty nevypisuje); hub shim jím doplňuje prázdné claims z konfigurace dokladu v EUDIPLO. Po nasazení chartů `rp-registrar` a `rp-registrar-ui` workflow `helm-install.yaml` v podu vydá a hned revokuje testovací certifikát přes access-ca. EJBCA je odstraněná včetně entity v LoTE; verifier i PID Issuer běží na certifikátech z access-ca.
- Odstranění EJBCA: `.github/workflows/ejbca-remove.yaml`, spouštěné ručně (`workflow_dispatch`), idempotentní. Ověří health access-ca a Ready deploymenty registrátoru a UI, odinstaluje Helm release `ejbca`, udělá inventuru a smaže jen vyjmenované pozůstatky (Secrets `ejbca-db`, `ejbca-env`, `rp-registrar-ejbca`, `rp-registrar-env`, ConfigMap `ejbca-ca-certs`, PVC `ejbca-data`, MariaDB databázi `wallet_sandbox_ejbca` s účtem) a ověří, že žádné EJBCA objekty nezůstaly a klíčové služby běží. Bez `KUBECONFIG` se cluster nemění.
- Agent workflow na cíl sám nespouští, pokud o to uživatel výslovně nepožádá. I pak jde o Actions, ne o příkazy z relace agenta.
