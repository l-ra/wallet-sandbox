# lote – generátor podepsaných LoTE

Pravidla práce: [AGENTS.md](../AGENTS.md). Privátní klíč podepisovatele do Gitu nepatří.

Generátor používá připnuté `@owf/eudi-lote@0.9.0` podle [docs/versions.md](../docs/versions.md). Publikuje:

- `PIDProviders.jwt`
- `WRPACProviders.jwt`
- `WRPRCProviders.jwt`
- `WalletProviders.jwt`
- `PubEAAProviders.jwt`

Vstupem jsou veřejné certifikáty z PKI a privátní klíč podepisovatele mimo Git. Číslo vydání a `NextUpdate` se zvyšují při každém vydání. `NextUpdate` je nejvýše šest měsíců od data vydání.

```sh
npm ci --prefix lote
PKI_DIR="$HOME/.local/share/wallet-sandbox/pki" node lote/generate.mjs
PKI_DIR="$HOME/.local/share/wallet-sandbox/pki" node lote/verify.mjs
```
