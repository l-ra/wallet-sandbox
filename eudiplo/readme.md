# EUDIPLO – definice sandboxového nasazení

Pravidla práce v tomto repozitáři: [AGENTS.md](../AGENTS.md). Instalace a upgrade na cílovém clusteru jdou jen přes GitHub Actions.

Předchozí instalace EUDIPLO na `*.apps2.r73.info` už neběží. Tento adresář popisuje nové nasazení do namespace `edw-sbx` na adresách `*.sandbox.walletmap.eu`. Chart v Gitu ještě neznamená, že instance na cíli běží. Kontrola přístupů prošla a namespace `edw-sbx` existuje. DNS jména se překládají; HTTPS zatím neodpovídá, protože instance není nasazená.

| Rozhraní | Adresa |
| --- | --- |
| Webový klient (administrace i práce v tenantu podle rolí) | <https://eudiplo.sandbox.walletmap.eu/> |
| Gateway, celé API a endpointy pro peněženky | <https://eudiplo-api.sandbox.walletmap.eu/> |
| Dokumentace management API | <https://eudiplo-api.sandbox.walletmap.eu/api/docs> |
| Dokumentace protokolového API | <https://eudiplo-api.sandbox.walletmap.eu/docs> |

## Nastavení a instalace

Chart je připnutý na EUDIPLO **11.2.0** a nemá žádné Helm dependencies. Nasazuje dva Deploymenty (gateway a webový klient) s interními službami a jeden HTTPS Ingress. Oba DNS názvy musí směřovat na Ingress clusteru. Hosty a další parametry jsou ve `values.yaml`; TLS obstarává cert-manager přes IngressClass `nginx` a ClusterIssuer `letsencrypt-issuer`. API používá svůj HTTPS hostname jako `PUBLIC_URL`, web tentýž hostname jako `API_BASE_URL`. `CORS_ORIGINS` dovoluje webovému klientu volat management API z prohlížeče; CORS nenahrazuje autentizaci.

Lokální kontrola bez clusteru, z kořene repozitáře:

```sh
helm lint eudiplo
helm template default eudiplo --namespace edw-sbx >/dev/null
bash scripts/helm-lint.sh eudiplo default edw-sbx
```

Instalaci nebo upgrade spouští ruční workflow `.github/workflows/helm-install.yaml` s chartem `eudiplo`, release `default` a namespace `edw-sbx`. Bez GitHub secret `KUBECONFIG` se cluster nemění. Workflow před instalací připraví chybějící Secret `eudiplo-env` z GitHub secrets `EUDIPLO_MASTER_SECRET`, `EUDIPLO_AUTH_CLIENT_ID` a `EUDIPLO_AUTH_CLIENT_SECRET`. Existující Secret nemění.

Release se jmenuje `default` v namespace `edw-sbx`. Gateway běží v jedné replice se strategií `Recreate`: restart i upgrade mohou krátce vracet HTTP 503. SQLite (`/app/data/service.db`) a nahrané soubory (`/app/data/uploads`) jsou na 2Gi PVC `eudiplo-data` (`local-path`, data vázána na uzel). Nepoužívat produkční data. Před odinstalací nebo výměnou úložiště zálohujte data i `MASTER_SECRET`; odinstalace Helm release odstraní PVC.

Nová instance neobnovuje tenanty, SQLite ani `MASTER_SECRET` z předchozí instalace.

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
- Toto nové nasazení na cíli v této revizi dokumentace ještě neproběhlo. HTTPS, OAuth2, restart ani test s peněženkou se proto zatím neověřují.
