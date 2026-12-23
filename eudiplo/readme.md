# EUDIPLO – definice sandboxového nasazení

Pravidla práce v tomto repozitáři: [AGENTS.md](../AGENTS.md). Instalace a upgrade na cílovém clusteru jdou jen přes GitHub Actions.

Předchozí instalace EUDIPLO na `*.apps2.r73.info` už neběží. Tento adresář popisuje nasazení do namespace `edw-sbx` na adresách `*.sandbox.walletmap.eu`. Release `default` byl nainstalován workflow `helm-install.yaml`. Veřejné HTTPS na UI i API odpovídá.

| Rozhraní | Adresa |
| --- | --- |
| Webový klient (administrace i práce v tenantu podle rolí) | <https://eudiplo.sandbox.walletmap.eu/> |
| Gateway, celé API a endpointy pro peněženky | <https://eudiplo-api.sandbox.walletmap.eu/> |
| Dokumentace management API | <https://eudiplo-api.sandbox.walletmap.eu/api/docs> |
| Dokumentace protokolového API | <https://eudiplo-api.sandbox.walletmap.eu/docs> |

## Nasazení

| Položka | Hodnota |
| --- | --- |
| Release | `default` |
| Namespace | `edw-sbx` |
| Image gateway | `ghcr.io/eudiplo/eudiplo:11.3.0` |
| Image web | `ghcr.io/eudiplo/eudiplo-client:11.3.0` |
| Ingress | `eudiplo`, IngressClass `nginx`, hosty `eudiplo.sandbox.walletmap.eu` a `eudiplo-api.sandbox.walletmap.eu` |
| TLS | certifikát pro každý host: Secret `eudiplo-web-tls` a `eudiplo-api-tls`, cert-manager, ClusterIssuer `letsencrypt-issuer`, ACME HTTP-01. Wildcard se nepoužívá. |
| PVC | `eudiplo-data`, 2Gi, StorageClass `local-path` |
| Secret | `eudiplo-env` |
| Záloha | `$HOME/wallet-sandbox/backups/eudiplo/` na cílovém serveru mimo cluster. `$HOME` je home účtu `TARGET_SERVER_USER`; přihlašovací jméno v Gitu není, hodnota secretu se nevypisuje. Cesta je schválená. Záloha vznikla přes GitHub Actions v `$HOME/wallet-sandbox/backups/eudiplo/20261222T165851Z`. |

Veřejná DNS jména `eudiplo.sandbox.walletmap.eu` a `eudiplo-api.sandbox.walletmap.eu` jsou CNAME na `hamp.r73.info` (`188.245.185.250`). HTTP přesměruje na HTTPS. Certifikáty Let's Encrypt jsou vystavené zvlášť pro každý host. UI, `/health`, `/api/docs` a `/docs` vracejí 200. Anonymní `GET /api/tenant` vrací 401.

První běh `helm-install.yaml` ([51093315142](https://github.com/l-ra/wallet-sandbox/actions/runs/51093315142)) release nainstaloval, rollout i certifikáty prošly. Ověření ve workflow spadlo, protože čekalo na adresu Ingress `eudiplo` ve `status.loadBalancer`. Infrastruktura tuto adresu nenastavuje. Veřejné HTTPS přitom odpovídalo. Kontrola proto ověřuje přímé HTTPS requesty na hostname a na adresu Ingress nečeká. Access check potvrdil release `default` ve stavu `deployed`, revision 1.

## Nastavení a instalace

Chart je připnutý na EUDIPLO **11.3.0** a nemá žádné Helm dependencies. Etapa 01 nasadila 11.2.0; etapa 07 release upgradovala na **11.3.0**. Nasazuje dva Deploymenty (gateway a webový klient) s interními službami a jeden HTTPS Ingress. Oba DNS názvy musí směřovat na Ingress clusteru. Hosty a další parametry jsou ve `values.yaml`. TLS obstarává cert-manager přes IngressClass `nginx` a ClusterIssuer `letsencrypt-issuer`. Pro každý host vznikne samostatný certifikát a TLS Secret. API používá svůj HTTPS hostname jako `PUBLIC_URL`, web tentýž hostname jako `API_BASE_URL`. `CORS_ORIGINS` dovoluje webovému klientu volat management API z prohlížeče; CORS nenahrazuje autentizaci.

Lokální kontrola bez clusteru, z kořene repozitáře:

```sh
helm lint eudiplo
helm template default eudiplo --namespace edw-sbx >/dev/null
bash scripts/helm-lint.sh eudiplo default edw-sbx
bash -n scripts/ci-eudiplo-verify.sh
bash -n scripts/ci-eudiplo-accept.sh
```

Instalaci nebo upgrade spouští ruční workflow `.github/workflows/helm-install.yaml` s chartem `eudiplo`, release `default` a namespace `edw-sbx`. Bez GitHub secret `KUBECONFIG` se cluster nemění. Workflow před instalací připraví chybějící Secret `eudiplo-env` z GitHub secrets `EUDIPLO_MASTER_SECRET`, `EUDIPLO_AUTH_CLIENT_ID` a `EUDIPLO_AUTH_CLIENT_SECRET`. Existující Secret nemění. Po instalaci počká na PVC, rollout obou Deploymentů a Ready certifikáty a ověří veřejné HTTPS requesty, odmítnutí anonymní správy tenantů a přihlášení root klienta. Na adresu Ingress nečeká. Tajné hodnoty nevypisuje.

Šablony ověření mdoc PID, SD-JWT PID a testovacího EAA jsou v `config/sandbox/`. Gateway smí volat interní `eaa-provider` přes HTTP v clusteru. Import klíče a DCQL spouští ruční workflow `.github/workflows/stage-06.yaml`. Tenant, restart a zálohu spouští ruční workflow `.github/workflows/eudiplo-accept.yaml`. Založí tenant `sandbox` s klientem `sandbox-admin`, Client Secret uloží do Kubernetes Secretu `eudiplo-sandbox-tenant`, restartuje gateway, znovu ověří HTTPS a tenant a zálohu uloží do `$HOME/wallet-sandbox/backups/eudiplo/` na cílovém serveru. Tajné hodnoty nevypisuje.

Release se jmenuje `default` v namespace `edw-sbx`. Gateway běží v jedné replice se strategií `Recreate`: restart i upgrade mohou krátce vracet HTTP 503. SQLite (`/app/data/service.db`) a nahrané soubory (`/app/data/uploads`) jsou na 2Gi PVC `eudiplo-data` (`local-path`, data vázána na uzel). Nepoužívat produkční data. Před odinstalací nebo výměnou úložiště zálohujte data i `MASTER_SECRET`; odinstalace Helm release odstraní PVC.

Nová instance neobnovuje tenanty, SQLite ani `MASTER_SECRET` z předchozí instalace.

## Záloha a obnova

Záloha patří do ní SQLite `/app/data/service.db`, nahrané soubory `/app/data/uploads` pokud adresář na PVC už existuje, a `MASTER_SECRET` ze Secretu `eudiplo-env`. EUDIPLO adresář `uploads` vytvoří až při prvním nahrání. Umístění je adresář `$HOME/wallet-sandbox/backups/eudiplo/` na cílovém serveru, mimo cluster, v home účtu, pod kterým se GitHub Actions na server přihlásí. Přihlašovací jméno je jen v GitHub secret `TARGET_SERVER_USER`; v Gitu není a hodnota se nevypisuje, proto se v cestě používá `$HOME`. Jednotlivé běhy mají podadresář s UTC časem. Adresář má práva `0700`, soubor s `MASTER_SECRET` práva `0600`. Tajné hodnoty do Gitu, worklogu ani logu Actions nepatří.

Zálohu spouští workflow `eudiplo-accept.yaml`: zkopíruje `service.db` z PVC, `uploads` jen pokud adresář existuje, a `MASTER_SECRET` ze Secretu. Úplná záloha sandboxu a zkouška obnovy do `edw-sbx-restore` patří do `stage-08.yaml`. Restore instalace EUDIPLO vypíná Ingress, aby nepřepsala veřejné hosty. Agent zálohu ze své relace na cíl nekopíruje.

## První přihlášení

Po úspěšném nasazení:

1. Otevřete webového klienta. Jako URL API použijte `https://eudiplo-api.sandbox.walletmap.eu`.
2. V režimu OAuth2 Client Credentials zadejte **Client ID `eudiplo-admin`**. Náhodný **Client Secret** vyzvedněte na důvěryhodném terminálu s oprávněním číst Secret:

   ```sh
   kubectl -n edw-sbx get secret eudiplo-env -o jsonpath='{.data.AUTH_CLIENT_SECRET}' | base64 -d; printf '\n'
   ```

3. `eudiplo-admin` je globální root klient pro správu tenantů, ne klient pro práci uvnitř tenantu. Vytvořte si testovací tenant a jeho administračního klienta (`<tenant>-admin`); uložte jeho vygenerovaný secret a použijte ho pro práci s vydáváním a ověřováním. Pro běžnou práci lze vytvořit i klienta s užšími rolemi. Podrobnosti: [Tenants and Access](https://docs.eudiplo.dev/operate/tenants-and-access/).

Bootstrap ukládá `MASTER_SECRET`, `AUTH_CLIENT_ID` a `AUTH_CLIENT_SECRET` jen do namespacového Secretu `eudiplo-env`, nikoli do chartu ani worklogu. Opakované spuštění existující Secret nemění. Po inicializaci se změna `AUTH_CLIENT_SECRET` v prostředí nepropíše do SQLite; rotaci proveďte v EUDIPLO přes `POST /api/client/<client-id>/rotate-secret` a aktualizujte uloženou kopii. `MASTER_SECRET` neměňte, dokud potřebujete stávající šifrovaná data nové instance.

## Ověření a funkční test

- Web a `/health` musí přes HTTPS vrátit 200; anonymní `GET /api/tenant` musí vrátit 401. Po získání tokenu z `POST /api/oauth2/token` musí autorizovaný `GET /api/tenant` jako root uspět.
- S testovacím tenantem a syntetickými údaji připravte zkušební doklad, přijměte jej v testovací peněžence, potom jej prezentujte zpět a ověřte výsledek relace. Viz [First credential](https://docs.eudiplo.dev/cookbooks/first-credential/) a [First presentation](https://docs.eudiplo.dev/cookbooks/first-presentation/).
- Veřejné HTTPS UI, `/health`, dokumentace a anonymní 401 jsou ověřené. Přihlášení root klienta ověřil `helm-install.yaml`. Workflow `eudiplo-accept.yaml` založilo tenant `sandbox` a restartovalo gateway. Záloha v běhu [51116348628](https://github.com/l-ra/wallet-sandbox/actions/runs/51116348628) je v `$HOME/wallet-sandbox/backups/eudiplo/20261222T165851Z`. Adresář `uploads` na PVC zatím není. Etapa 07 EUDIPLO upgradovala na 11.3.0. Test s peněženkou zatím neproběhl. Aktuální stav je v [shrnutí nasazení](../docs/sandbox/nasazeni-shrnuti.md).
