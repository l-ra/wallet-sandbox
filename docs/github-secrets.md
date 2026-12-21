# GitHub secrets

Tajné hodnoty do tohoto souboru, do Gitu, do PR ani do logů nepatří. Níže jsou jen **názvy** secretů, které skripty a workflow očekávají.

Nastavení: `scripts/gh-secrets-setup.sh` (všechny očekávané názvy) nebo `scripts/gh-secret-set.sh NÁZEV` (jeden secret). Hodnota se bere ze stejnojmenné proměnné prostředí, jinak z výzvy bez echa. Skripty hodnotu nevypisují.

Před prvním zásahem na cíl požádejte uživatele o přístup k cílovému serveru. Souřadnice a přihlašovací údaje pak uložte jen jako GitHub secrets.

## Přístup k cíli

| Název | Význam |
| --- | --- |
| `KUBECONFIG` | Obsah kubeconfigu pro cílový cluster. Bez tohoto secretu workflow instalace cluster nemění. |
| `TARGET_SERVER_HOST` | Hostname nebo adresa cílového serveru. |
| `TARGET_SERVER_USER` | Uživatel pro přístup na cílový server. |
| `TARGET_SERVER_SSH_KEY` | Privátní SSH klíč k cílovému serveru, pokud se používá SSH. |

## EUDIPLO

Workflow umí předat tyto hodnoty do Kubernetes Secretu `eudiplo-env`. Když v GitHub secrets chybí, instalace existující Secret v clusteru nemění; pokud Secret v namespace ještě není, běh skončí chybou.

| Název | Klíč v `eudiplo-env` |
| --- | --- |
| `EUDIPLO_MASTER_SECRET` | `MASTER_SECRET` |
| `EUDIPLO_AUTH_CLIENT_ID` | `AUTH_CLIENT_ID` |
| `EUDIPLO_AUTH_CLIENT_SECRET` | `AUTH_CLIENT_SECRET` |

## Databáze na cílovém serveru

Až budou charty dalších služeb, připojení půjde z těchto secretů. Teď je žádný workflow nečte.

| Název | Význam |
| --- | --- |
| `POSTGRES_HOST` | Host PostgreSQL dostupný z clusteru. |
| `POSTGRES_PORT` | Port PostgreSQL. |
| `POSTGRES_USER` | Aplikační nebo správcovský účet podle pozdější dokumentace služby. |
| `POSTGRES_PASSWORD` | Heslo k PostgreSQL. |
| `MARIADB_HOST` | Host MariaDB dostupný z clusteru. |
| `MARIADB_PORT` | Port MariaDB. |
| `MARIADB_USER` | Účet MariaDB. |
| `MARIADB_PASSWORD` | Heslo k MariaDB. |

Skutečné hodnoty sem nepatří. Požádejte o ně uživatele a uložte je přes skripty výše.
