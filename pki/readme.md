# pki – sandboxová PKI

Pravidla práce: [AGENTS.md](../AGENTS.md). Privátní klíče do Gitu, PR, worklogu ani logů nepatří.

Etapa 03 používá OpenSSL bootstrap CA. EJBCA přijde v etapě 05. Mapa účelů je v [profiles.md](profiles.md).

Lokální generování bez clusteru zapisuje do `$HOME/.local/share/wallet-sandbox/pki` s právy `0700`. Existující klíče se znovu použijí.

```sh
PKI_DIR="$HOME/.local/share/wallet-sandbox/pki" bash scripts/pki-generate.sh
```

Na cíl klíče zakládá až workflow `.github/workflows/pki-lote.yaml` do Kubernetes Secretu `sandbox-pki`. Tato revize workflow nespouští.
