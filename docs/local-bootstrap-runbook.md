# Lokální stroj: od kubeconfigu k GitHub secrets

Zadání: [issue #14](https://github.com/l-ra/wallet-sandbox/issues/14) je uzavřené.
Runbook zůstává postupem opakování. Návaznost na
[provozní předání #8](https://github.com/l-ra/wallet-sandbox/issues/8).

Cíl: opakovatelně připravit deploy účty, zachovat jejich hesla v soukromém
`~/.config/wallet-sandbox/bootstrap.env`, vytvořit `~/.config/wallet-sandbox/all.env`
a jedním příkazem předat jeho secrets i databázové variables z
`bootstrap-config.json` do zvoleného GitHub repozitáře. Další nasazování aplikací
probíhá jen přes Actions. Tento postup sám instalaci nespouští.

## Co je doloženo a co ne

Nedávná dostupná shellová historie zachycuje přihlášení `gh auth login`, ruční
nastavování secrets a `KUBECONFIG`, spuštění
`python3 scripts/local-bootstrap-db-deploy.py apply` a práci s env souborem.
Worklog zachycuje discovery a přípravu deploy přístupů. Kontrola přístupů později
ověřila bootstrap účty, SSH a Kubernetes
([běh 51056960470](https://github.com/l-ra/wallet-sandbox/actions/runs/51056960470)).
Aplikační konektivitu později ověřilo nasazení služeb etapy 02 až 05:
aplikační databáze existují a veřejné služby odpovídají. Tento lokální
postup sám aplikační účty nezakládá.

Při přípravě tohoto postupu byla ověřena existence `bootstrap.env`,
`bootstrap-config.json` a `all.env` s právy `0600`, nikoli jejich obsah. Historie
neobsahuje úplnou rekonstrukci vzniku `all.env`; níže uvedený postup nahrazuje ruční
kroky, není tvrzením o přesném obsahu existujícího souboru. Existující `all.env`
se automaticky neupravuje ani nepřepisuje.

## 1. Předpoklady a připnutá revize

Důvěryhodný lokální stroj, Python 3, Bash, `kubectl` a `gh`; přístup ke clusteru
v lokálním kubeconfigu a oprávnění k nastavení repository secrets. Pracujte z
reviewované revize a zaznamenejte ji:

```sh
git rev-parse HEAD
gh auth login
gh auth status
umask 077
mkdir -p ~/.config/wallet-sandbox
chmod 700 ~/.config/wallet-sandbox
```

Nezapínejte `set -x`, záznam tajných vstupů ani výpis obsahu env. Tajné hodnoty
nedávejte do příkazů, historie, chatu nebo dokumentace. Env nikdy nesourcujte.
Administrátorské údaje poskytuje operátor skrytým vstupem, ne hledáním v clusteru.
Samotná existence kubeconfigu neznamená souhlas s přístupem agenta na cíl.

## 2. Discovery, konfigurace a bootstrap

Postupujte podle [lokálního databázového bootstrapu](database-bootstrap.md#lokální-pi-agent-první-krok-bez-github-actions).
Nejprve odsouhlaste kontext a rozsah čtení metadat. Používejte explicitní cestu
ke kubeconfigu a kontext, ne pouze aktuální kontext nebo export `KUBECONFIG`:

```sh
python3 scripts/local-bootstrap-db-deploy.py discover \
  --kubeconfig /bezpecna/cesta/config --context POTVRZENY_KONTEXT \
  --namespace DATABAZOVY_NAMESPACE
```

Pro různé namespace opakujte discovery; vynechání `--namespace` vyžaduje souhlas
se čtením metadat všech namespace. Potvrďte namespace a název StatefulSetu,
kontejnery a Services. Pod se před SQL najde jako Ready
pod tohoto StatefulSetu a správa proběhne přes `kubectl exec`. Do soukromého
`~/.config/wallet-sandbox/bootstrap-config.json` vložte schéma uvedené v odkazované
dokumentaci. Pro připojení aplikací použijte Service DNS.
MariaDB bootstrap účet má hostitele `%` a přijímá připojení ze všech adres,
včetně TCP `127.0.0.1` v podu. Není to adresa serveru. Starší env s maskou lze
použít k opakování; nový běh účet převede na `%`.

Pouze pokud ještě neexistuje `bootstrap.env`:

```sh
python3 scripts/local-bootstrap-db-deploy.py prepare \
  --config ~/.config/wallet-sandbox/bootstrap-config.json
```

Potom operátor ve vlastním terminálu:

```sh
python3 scripts/local-bootstrap-db-deploy.py apply
```

Osobně zkontroluje vypsaný kontext, namespace, StatefulSet, nalezený pod,
kontejner a MariaDB account host `%`, zadá `ANO` a skrytě administrátorské údaje.
Agent souhlas nesimuluje.
`prepare` vytváří hesla před SQL; při chybě se opakuje jen `apply` se stejným env,
ne nové generování hesel. Administrátorské údaje se do env neukládají.
Úspěch `apply` není ověřením aplikační konektivity ani úplným auditem grantů.

Pokud již bootstrap proběhl a env existuje, tento krok neopakujte jen kvůli
přípravě GitHub secrets. Starší worklog berte jako historický záznam, nikoli jako
potvrzení aktuální dostupnosti podů.

## 3. Příprava all.env bez změny hesel

Pokud `all.env` už existuje, přejděte na krok 4. Pro nový soubor:

```sh
python3 scripts/local-gh-secrets.py prepare
```

Skript čte soukromý `bootstrap.env` jako data, převezme osm databázových hodnot
(host, port, deploy uživatel a heslo pro oba enginy) a vytvoří `KUBECONFIG` jako
**obsah**, nikoli cestu. Použije pouze lokální příkaz:

```text
kubectl --kubeconfig ULOZENA_CESTA --context ULOZENY_KONTEXT config view --raw --flatten --minify
```

Výstup se nezobrazuje; neprobíhá dotaz na cluster. `--flatten` vloží odkazované
certifikáty/klíče, `--minify` omezí konfiguraci na potvrzený kontext. Konfigurace
s `exec`/externím auth pluginem nemusí být přenositelná na Actions runner a může
vyžadovat lokální program nebo obnovované přihlášení. Správce musí dodat vhodný
omezený kubeconfig pro runner; skript sám nevytváří servisní účty ani tokeny.
Runner navíc potřebuje síťový přístup k API, nejen platné přihlašovací údaje.

`all.env` vzniká mimo checkout s `0600`, existující soubor ani symlink se
nepřepisuje. Hesla deploy účtů se nemění. Soubor obsahuje i přístup ke clusteru:
ukládejte jej jen do soukromého adresáře a důvěryhodného úložiště.

Volitelně lze do nového `all.env` připojit soukromý soubor s vybranými hodnotami
pro EUDIPLO nebo SSH:

```sh
python3 scripts/local-gh-secrets.py prepare \
  --extra-env ~/.config/wallet-sandbox/extra.env
```

Povolené doplňkové klíče jsou `TARGET_SERVER_HOST`, `TARGET_SERVER_USER`,
`TARGET_SERVER_SSH_KEY`, `EUDIPLO_MASTER_SECRET`, `EUDIPLO_AUTH_CLIENT_ID` a
`EUDIPLO_AUTH_CLIENT_SECRET`. Skript je negeneruje ani nehledá na cíli. `extra.env`
musí mít `0600`; nevkládejte administrátorské databázové účty.
`TARGET_SERVER_SSH_KEY` je privátní klíč. Jeho veřejná polovina musí být v
`authorized_keys` účtu `TARGET_SERVER_USER` na cílovém serveru, jinak SSH z
GitHub Actions selže. Privátní klíč se nevypisuje.

Veřejný klíč odvodí a na cílový účet přidá operátor, který už na ten účet má
existující SSH přístup:

```sh
python3 scripts/install-target-authorized-key.py \
  --extra-env ~/.config/wallet-sandbox/extra.env \
  --identity /bezpecna/cesta/existujici_klic
```

`--identity` je už autorizovaný klíč, kterým se operátor na cílový účet
přihlásí. Není to nový `TARGET_SERVER_SSH_KEY`, dokud jeho veřejná polovina na
cíli ještě není. Skript veřejný klíč jen doplní, pokud tam ještě není, a
privátní klíč nevypíše.

Když existující SSH přístup není, vypište jen veřejný klíč a vložte ho na
cílovém účtu do `~/.ssh/authorized_keys`:

```sh
python3 scripts/install-target-authorized-key.py \
  --extra-env ~/.config/wallet-sandbox/extra.env \
  --print-public-key
```

Na cílovém účtu pak `~/.ssh` musí mít práva `700` a `authorized_keys` práva
`600`. Tento krok vyžaduje přístup na cílový účet. Samotný zápis GitHub secrets
veřejný klíč na server nepřidá.
Formát je shellové `NAZEV=hodnota`, případně shellově citovaná hodnota včetně
víceřádkového PEM. Podporován je i prefix `export`. Neprovádí se shellová expanze,
substituce příkazů ani čtení souboru z cesty uvedené jako hodnota secretu.
U starého ručně vytvořeného env skript bezpečně odmítne nevyhovující formát;
není dovoleno jej místo toho spouštět přes `source`.

## 4. Kontrola názvů a společné předání secrets i variables

`upload` čte secrets z `~/.config/wallet-sandbox/all.env` a sedm databázových
variables (namespace, StatefulSet a kontejner obou enginů a `MARIADB_ACCOUNT_HOST`)
z `~/.config/wallet-sandbox/bootstrap-config.json`. Oba soubory musí mít `0600`,
být běžné soubory vlastněné aktuálním uživatelem, nikoli symlinky. Konfigurace musí
odpovídat aktuálnímu schématu se StatefulSety; staré klíče `*_POD` nejsou přípustné.
Existující lokální hodnoty ani hesla se nemění a `prepare` se znovu nespouští.

Operátor nejprve provede lokální validaci obou souborů (vypíše pouze názvy
secrets a variables, ne hodnoty; nevolá GitHub ani cluster):

```sh
python3 scripts/local-gh-secrets.py upload --repo l-ra/wallet-sandbox --dry-run
```

Tento krok ověřuje formát, vlastníka, `0600` a povolené/povinné klíče obou souborů, nikoli
platnost přístupů, obsah kubeconfigu nebo přihlášení do GitHubu. U staršího
`all.env` musí operátor zajistit, že `KUBECONFIG` obsahuje skutečnou konfiguraci,
ne cestu. Nepřikládá soubor agentovi k posouzení.

Na výslovný pokyn operátora:

```sh
python3 scripts/local-gh-secrets.py upload --repo l-ra/wallet-sandbox
gh secret list --repo l-ra/wallet-sandbox
gh variable list --repo l-ra/wallet-sandbox --json name --jq '.[].name'
```

Oba soubory se celé validují před prvním zápisem. Nejprve se nahrají secrets,
potom variables; každá hodnota jde přes stdin do `gh secret set` nebo
`gh variable set`, nikdy jako argument příkazu. Nevypisují se hodnoty ani stderr
podprocesů, jen druh a názvy nastavených položek. Nahrání přepisuje stejnojmenné
repository secrets i variables a není atomické; při selhání se zastaví a opakuje
se celý příkaz se stejnými dvěma soubory. Již zapsané položky se nevracejí zpět.
Chybějící volitelné secrets ani staré položky v GitHubu automaticky nemaže.
Názvy StatefulSetů se neodhadují. Environment secrets se nenastavují a workflow
se samo nespouští. Ruční alternativou zůstávají `scripts/gh-variable-set.sh`
a `scripts/gh-secrets-setup.sh` podle
[github-secrets.md](github-secrets.md#github-actions-variables-pro-databáze).

Jiné vstupní soubory lze vybrat společně:

```sh
python3 scripts/local-gh-secrets.py upload --repo l-ra/wallet-sandbox \
  --env /bezpecna/cesta/all.env \
  --config /bezpecna/cesta/bootstrap-config.json --dry-run
```

Pro běžná nasazení není třeba do GitHubu ukládat SQL administrátorské účty:
první bootstrap už proběhl lokálně. Pro případný samostatný bootstrap přes
Actions platí jiné požadavky v [přehledu secrets](github-secrets.md).
`all.env` není vstupem pro opakované `apply`; to nadále používá `bootstrap.env`.

## 5. Evidence, akceptace a opakování

Do `database-bootstrap/worklogu.txt` zaznamenejte revizi, odsouhlasený rozsah,
výsledek bootstrapu a předání secrets, případně neprovedené kontroly. Bez hodnot.
O uchování souborů rozhoduje operátor; automaticky se nemažou.

Lokálně bez clusteru a GitHubu:

```sh
python3 scripts/test-db-deploy-bootstrap.py
python3 scripts/test-local-db-deploy-bootstrap.py
python3 scripts/test-local-gh-secrets.py
python3 scripts/test-install-target-authorized-key.py
python3 scripts/test-resolve-statefulset-pod.py
bash -n scripts/ci-bootstrap-db-deploy.sh
git diff --check
```

Akceptace automatizace: zachování deploy hesel, explicitní kontext při lokálním
exportu kubeconfigu, víceřádkové hodnoty, odmítnutí přepisu/symlinku a chybných
práv, zákaz administrátorských klíčů, validace obou vstupů před zápisem, oddělení
secrets od sedmi variables, hodnoty pouze přes stdin a opakování částečného
předání včetně selhání během zápisu variables. Testy používají náhrady podprocesů, ne skutečné přístupy.
Přihlášení a privilegia bootstrap účtů ověřila kontrola přístupů. Aplikační
databáze a konektivita služeb patří do nasazení přes Actions; tento lokální
postup je nezakládá.
