# Pravidla pro agenty a přispěvatele

Tento soubor je závazný pro práci v repozitáři `l-ra/wallet-sandbox`. Pravidla i dokumentace psaná agenty jsou v češtině. Identifikátory, cesty, Helm klíče a názvy secretů zůstávají v originále.

## Rozhodnutí

- Změny vstupují do `main` přes větev a pull request. Merge až po review uživatele. Agent PR sám neslučuje.
- Pravidla a dokumentace psaná agenty jsou v češtině.
- Worklog je u každé služby, ve stejném stylu jako `eudiplo/worklogu.txt`.
- Agent ze své relace nemění cílové prostředí (cluster, server `hamp.r73.info`, DNS, databáze, Secrets v clusteru). Změny cíle probíhají jen přes GitHub Actions.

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
- Nové služby dostanou chart po vzoru `eudiplo/`. Společné veřejné adresy jsou v `docs/plan.md`.
- Helm values obsahují parametry připojení a názvy Kubernetes Secrets. Tajné hodnoty do values, chartu ani Gitu nepatří.
- Před instalací nebo upgradem: lint a render chartu. Instalaci na cíl spouští jen GitHub Actions.

## Image

- Pokud jsou potřeba vlastní OCI image, publikují se do GHCR (`ghcr.io/<owner>/…`).
- Cizí image (například `ghcr.io/eudiplo/eudiplo`) se připínají verzí. Vlastní image tohoto repozitáře se v Actions sestaví a nahrají do GHCR.

## Tajemství

- Tajemství nikdy nepatří do Gitu, do PR, do worklogu, do dokumentace ani do logů.
- Spravují se jako GitHub secrets a používají se z GitHub Actions.
- Skripty `scripts/gh-secret-set.sh` a `scripts/gh-secrets-setup.sh` nastavují GitHub secrets přes `gh`. Neobsahují hodnoty secretů: čtou je z prostředí nebo z výzvy, hodnoty nevypisují a nepředávají je na příkazové řádce.
- Očekávané názvy GitHub secrets popisuje `docs/github-secrets.md`. Skutečné hodnoty v tom souboru nejsou.
- Kubernetes Secrets na clusteru vytváří až workflow (u EUDIPLO vzor `eudiplo/bootstrap-secret.sh`). Agent je ze své relace na cíli nevytváří.

## Přístup k cílovému serveru

- Než je potřeba sahat na cíl, agent požádá uživatele o přístup k cílovému serveru.
- Souřadnice a přihlašovací údaje cíle patří do GitHub secrets, ne do chatu, Gitu ani logů.
- Agent v této relaci nespouští `kubectl`, `helm upgrade`/`install`, SSH ani jiné zásahy proti cílovému clusteru nebo serveru. Smí lintovat a renderovat charty lokálně bez připojení k cíli.
- Workflow na cíl nesmí sáhnout, dokud požadované GitHub secrets neexistují. Chybějící secrets znamenají přeskočení instalace, ne improvizovaný přístup z relace agenta.

## GitHub Actions

- Lint chartů: `.github/workflows/helm-lint.yaml` (bez clusteru).
- Instalace nebo upgrade služby: `.github/workflows/helm-install.yaml`, spouštěné ručně (`workflow_dispatch`). Bez `KUBECONFIG` se cluster nemění.
- Agent workflow na cíl sám nespouští, pokud o to uživatel výslovně nepožádá. I pak jde o Actions, ne o příkazy z relace agenta.
