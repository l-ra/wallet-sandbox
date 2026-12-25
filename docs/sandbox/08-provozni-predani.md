# 08 Opakovatelné nasazení a provozní předání

## Výsledek

Provozovatel dokáže z monorepa sandbox nasadit, obnovit a zopakovat jeho hlavní scénáře. Runbook odpovídá ověřeným verzím a skutečnému provozu.

Etapa 08 používá provozní namespace `edw-sbx`. Izolovaný namespace `edw-sbx-restore` je jen výjimka pro zkoušku obnovy. Důvěra jádra zůstává na podepsaných LoTE. Etapa 09 je přeskočená.

## Stav této revize

Git obsahuje [runbook](08-runbook.md), [předávací test](08-predavaci-test.md), [shrnutí nasazení](nasazeni-shrnuti.md), bootstrap s volitelným `NAMESPACE` a restore názvy databází a ruční workflow `.github/workflows/stage-08.yaml`. Workflow se spouští jen `workflow_dispatch` a bez `KUBECONFIG` cluster nemění. Zkouška obnovy čte `edw-sbx`, zapisuje jen do `edw-sbx-restore` a restore databází `wallet_sandbox_restore_*`. Veřejné Ingress v restore namespace nevznikají. Dump databází předává heslo na stdin `kubectl exec` jako bajty, protože binární režim textový vstup nepřijme. Obnova čte dump jako bajty, protože dump MariaDB může obsahovat bajty mimo UTF-8. Dump PostgreSQL používá `--clean --if-exists`, aby opakovaná zkouška obnovy neskončila na už existujících objektech. Obnova svazku rozbalí archiv do podadresáře PVC a zkopíruje obsah, protože tar nesmí měnit metadata přípojného bodu. Soubor v cíli, který není zapisovatelný, se před kopií odstraní. Když odstranit nejde, například `index.html` z ConfigMap trust, přeskočí se. Symbolické odkazy, které na PVC trust vzniknou kopií ConfigMap LoTE, se obnoví jako odkazy. Při chybě se vypíše návratový kód a bezpečný důvod bez tajných hodnot. Cesta v chybě se vypíše i tehdy, když obsahuje slovo secret. Po restartu se `/health` EUDIPLO v restore namespace ověří přes `curl`, protože image `wget` neobsahuje. Status List se v restore namespace nasadí, když existují Secrets `status-list-config` a `status-list-keys`. Z main `bc57ad4` zkouška obnovy doběhla: svazky eudiplo-api, status-list, trust a ejbca jsou v `edw-sbx-restore`, restore služby jsou Ready a provozní Ingress zůstal v `edw-sbx`.

## Práce

- Runbook zapisuje pořadí Helm releasů, DNS a TLS, bootstrap databází, Secrets, realm, LoTE, registrace a APK. Tabulka databází a záloh je v runbooku. Připnuté verze zůstávají v [docs/versions.md](../versions.md). Ověřené dvojice na cíli se doplní až po běhu.
- Provozní sandbox zůstává v `edw-sbx`. Stejný bootstrap s `NAMESPACE=edw-sbx-restore` založí oddělené databáze a aplikační účty. Záloha provozních databází, Opaque Secretů a PVC se obnoví do restore namespace. Charty v restore běží bez veřejného Ingress. Po restartu se ověří klíče a Ready stav.
- Provozní kroky pro osobu, doklad, registraci RP, LoTE a APK jsou v runbooku. Životní cyklus dokladů je v [07-zivotni-cyklus.md](07-zivotni-cyklus.md).
- Předávací test pro fyzický Android je v [08-predavaci-test.md](08-predavaci-test.md). Veřejné adresy jsou jen `*.sandbox.walletmap.eu`.

## Akceptace

Celý postup projde podle runbooku z připnuté revize. Výsledek obsahuje verzi APK, verze služeb, očekávané výsledky scénářů a doloženou obnovu dat. Běžný provoz zůstává v `edw-sbx`. Obnova se ověří v izolovaném testovacím namespace jen jako výjimka pro tuto zkoušku. Zkouška obnovy doběhla. Sandbox APK z commitu `dd5aa29` je sestavené během [51426389929](https://github.com/l-ra/wallet-sandbox/actions/runs/51426389929). Test vydání PID na telefonu proběhl (operátorský PID v obou formátech, aktualizace APK několikrát); celý předávací scénář včetně registrace a prezentace zatím neproběhl, protože použití PID zkoušené nebylo.
