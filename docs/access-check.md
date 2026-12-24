# Kontrola přístupů

Workflow `.github/workflows/access-check.yaml` ověřuje, že požadované přístupy jsou dosažitelné a mají odpovídající oprávnění. Nestačí existence názvu secretu. Kontrola používá GitHub secrets a variables v Actions, nenasazuje služby a tajné hodnoty nevypisuje.

Poslední rozhodující běh [51056960470](https://github.com/l-ra/wallet-sandbox/actions/runs/51056960470) na PR #20 prošel. Kubernetes API bylo dosažitelné, namespace `edw-sbx` existuje, oprávnění v tomto namespace a Ingress/TLS předpoklady byly v pořádku, SSH uspělo, bootstrap účty PostgreSQL i MariaDB prošly. Služby se nenasazovaly. Tajné hodnoty se nevypsaly. Kontrola neověřila DNS `*.sandbox.walletmap.eu`, založení aplikačních databází ani připojení aplikačním účtem z podu v `edw-sbx`. Tehdejší kontrola DNS ani TLS neověřovala. Další kontrola zůstává ruční nebo na pull requestu a nově vypíše stav release `default` a adresu Ingress `eudiplo`.

Skript: `scripts/ci-access-check.sh`.

Databáze už na clusteru běží. Správa a ověření bootstrapových účtů proto najde Ready pod pojmenovaného StatefulSetu a příkazy spustí přes `kubectl exec`. Dočasný klientský pod v `edw-sbx` se k databázi nepřipojuje. Host a port zůstávají údaji pro pozdější připojení aplikací.

## Co se ověřuje

- Povinné secrety z [github-secrets.md](github-secrets.md): `KUBECONFIG`, přístup k cílovému serveru, hodnoty EUDIPLO a bootstrapové účty PostgreSQL i MariaDB.
- Povinné variables: `POSTGRES_NAMESPACE`, `POSTGRES_STATEFULSET`, `POSTGRES_CONTAINER`, `MARIADB_NAMESPACE`, `MARIADB_STATEFULSET`, `MARIADB_CONTAINER`.
- Kubernetes API je dosažitelné. Účet smí vytvářet namespace a v `edw-sbx` Secrets, pody, Deploymenty, Services, PVC a Ingress. Účet smí číst Ingress. Existují `IngressClass` `nginx` a `ClusterIssuer` `letsencrypt-issuer`.
- Kontrola vypíše stav Helm release `default` v `edw-sbx` a adresu Ingress `eudiplo`, pokud existují. Služby při tom nenasazuje a tajné hodnoty nevypisuje.
- SSH na cílový server s dodaným klíčem uspěje.
- V namespace `POSTGRES_NAMESPACE` se najde Ready pod StatefulSetu `POSTGRES_STATEFULSET`. Přes `kubectl exec` se bootstrapový účet PostgreSQL přihlásí v tomto podu a má `LOGIN`, `CREATEDB` a `CREATEROLE`, bez `SUPERUSER`, `REPLICATION` a `BYPASSRLS`.
- V namespace `MARIADB_NAMESPACE` se najde Ready pod StatefulSetu `MARIADB_STATEFULSET`. Přes `kubectl exec` se bootstrapový účet MariaDB přihlásí v tomto podu přes TCP `127.0.0.1`. Účet musí mít hostitele `%`, `CREATE USER`, `CREATE` a `GRANT OPTION` na `wallet_sandbox_%`, bez `SUPER`. Escapovaný grant `wallet\_sandbox\_%` kontrola rozpozná, protože `GRANT` na databáze `wallet_sandbox_*` pak skončí chybou 1044. Účet omezený na jinou masku se z localhostu nepřihlásí. Na pull requestu se nesoulad grantu vypíše jako `WARN` a běh neselže, protože grant na cíli lze srovnat až po merge. Na `main` a při ručním `workflow_dispatch` stejný nesoulad kontrolu ukončí.

Výběr podu provádí `scripts/resolve-statefulset-pod.py`. Čte jen metadata StatefulSetu a jeho podů. Když je Ready právě jeden pod, použije se ten. Když je Ready více podů, použije se `{StatefulSet}-0`, pokud je Ready. Jinak kontrola skončí chybou.

Chybí-li secret nebo variable, běh skončí chybou se seznamem názvů. Hodnoty se nevypisují.
Variables se nastaví postupem v [github-secrets.md](github-secrets.md#github-actions-variables-pro-databáze). Názvy StatefulSetů se neodhadují. Dokud variables nejsou v GitHubu, kontrola databázové účty neověří.
Když se bootstrapový účet v podu nepřihlásí, kontrola vypíše řádek `FAIL` bez hesla a bez výstupu klienta.

Kontrola nezakládá namespace `edw-sbx`, kontrolní Secret ani klientské pody. Helm release se neinstaluje.

## Čtení logů podů

Workflow `.github/workflows/pod-logs.yaml` se spouští jen ručně. Z GitHub secretu `KUBECONFIG` nainstaluje kubectl a v namespace `edw-sbx` přečte logy Deploymentů `pid-issuer`, `keycloak`, `wallet-provider` a `trust-validator`. Volitelné vstupy `since_time` a `until_time` omezí okno v UTC. Skript `scripts/ci-read-pod-logs.sh` služby nenasazuje, nerestartuje a nevypisuje tokeny, hesla, klíče ani JWT. Bez `KUBECONFIG` se cluster nemění. Agent workflow spouští jen na výslovný pokyn.

## Spuštění

Ručně: workflow `Access check` (`workflow_dispatch`) z připnuté revize. Na pull requestu běží stejná kontrola, ale nesoulad MariaDB grantu jen vypíše. Po merge do `main` kontrola běží znovu a nesoulad grantu ji ukončí, dokud se grant znovu neaplikuje. Agent workflow spouští jen na výslovný pokyn; i pak jde o Actions.

Lokálně bez clusteru:

```sh
python3 scripts/test-access-check.py
python3 scripts/test-resolve-statefulset-pod.py
bash -n scripts/ci-access-check.sh
```
