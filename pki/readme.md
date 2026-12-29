# pki – sandboxová PKI

Pravidla práce: [AGENTS.md](../AGENTS.md). Privátní klíče do Gitu, PR, worklogu ani logů nepatří.

Etapa 03 používá OpenSSL bootstrap CA. Přístupové certifikáty registrovaných relying parties vydává access-ca, podřízená CA pod bootstrap WRPAC CA (issue #162). Mapa účelů je v [profiles.md](profiles.md). Generátor vydá i list `wallet-status` z `wallet-status-ca`. Existující Secret `sandbox-pki` workflow doplní o chybějící certifikáty a klíče znovu negeneruje.

Lokální generování bez clusteru zapisuje do `$HOME/.local/share/wallet-sandbox/pki` s právy `0700`. Existující klíče se znovu použijí.

```sh
PKI_DIR="$HOME/.local/share/wallet-sandbox/pki" bash scripts/pki-generate.sh
```

Na cíl klíče zakládá až workflow `.github/workflows/pki-lote.yaml` do Kubernetes Secretu `sandbox-pki`. Tato revize workflow nespouští.
