# Mapa sandboxové PKI

TLS Ingressu dál obsluhuje cert-manager a `letsencrypt-issuer`. Tato mapa popisuje jen podpisové certifikáty sandboxu.

Kořen `CN=Wallet Sandbox Root CA` vydává mezilehlé CA. Mezilehlé CA vydávají listové certifikáty. Privátní klíče vznikají v `$HOME/.local/share/wallet-sandbox/pki` nebo v Actions a ukládají se jen do Kubernetes Secretu `sandbox-pki`. Do Gitu nepatří.

| Účel | Vydavatel | Subjekt | Platnost | Úložiště |
| --- | --- | --- | --- | --- |
| Kořen sandboxu | self-signed | `Wallet Sandbox Root CA` | 3650 dní | Secret `sandbox-pki`, klíč `root.key` |
| PID issuance CA | kořen | `Wallet Sandbox PID Issuer CA` | 1825 dní | Secret `sandbox-pki`, klíč `pid-ca.crt`; LoTE `PIDProviders.jwt` |
| PID status CA | kořen | `Wallet Sandbox PID Status CA` | 1825 dní | Secret `sandbox-pki`; LoTE `PIDProviders.jwt` jako revokace |
| PID podpis | PID issuance CA | `Wallet Sandbox PID Issuer` | 825 dní | Secret `sandbox-pki`; později `pid-issuer-env` |
| PID status podpis | PID status CA | `Wallet Sandbox PID Status` | 825 dní | Secret `sandbox-pki`; později status list |
| WRPAC CA | kořen | `Wallet Sandbox WRPAC CA` | 1825 dní | LoTE `WRPACProviders.jwt` |
| WRPAC status CA | kořen | `Wallet Sandbox WRPAC Status CA` | 1825 dní | LoTE `WRPACProviders.jwt` |
| Bootstrap přístup PID Issueru | WRPAC CA | `Wallet Sandbox PID Issuer Access`, DNS `pid.sandbox.walletmap.eu`, URI `urn:wallet-sandbox:pid-issuer` | 825 dní | Secret `sandbox-pki` |
| Bootstrap přístup verifieru | WRPAC CA | `Wallet Sandbox RP Verifier Access`, DNS `rp-verifier.sandbox.walletmap.eu`, URI `urn:wallet-sandbox:rp-verifier` | 825 dní | Secret `sandbox-pki` |
| WRPRC CA | kořen | `Wallet Sandbox WRPRC CA` | 1825 dní | LoTE `WRPRCProviders.jwt` |
| WRPRC status CA | kořen | `Wallet Sandbox WRPRC Status CA` | 1825 dní | LoTE `WRPRCProviders.jwt` |
| WRPRC status podpis | WRPRC status CA | `Wallet Sandbox WRPRC Status` | 825 dní | Secret `sandbox-pki`; status list země `RC` |
| Wallet Provider CA | kořen | `Wallet Sandbox Wallet Provider CA` | 1825 dní | LoTE `WalletProviders.jwt`; truststore Trust Validatoru |
| Wallet status CA | kořen | `Wallet Sandbox Wallet Status CA` | 1825 dní | LoTE `WalletProviders.jwt`; truststore Trust Validatoru |
| Wallet Provider atestace | Wallet Provider CA | `Wallet Sandbox Wallet Provider` | 825 dní | Secret `sandbox-pki`; později `wallet-provider-env` |
| Wallet status podpis | Wallet status CA | `Wallet Sandbox Wallet Status` | 825 dní | Secret `sandbox-pki`; status list země `WS` |
| Pub-EAA CA | kořen | `Wallet Sandbox Pub-EAA CA` | 1825 dní | LoTE `PubEAAProviders.jwt` |
| Pub-EAA status CA | kořen | `Wallet Sandbox Pub-EAA Status CA` | 1825 dní | LoTE `PubEAAProviders.jwt` |
| Podpis LoTE | kořen | `Wallet Sandbox LoTE Signer` | 825 dní | Secret `sandbox-pki`; veřejný certifikát `lote-signer.pem` |
| TSA pro RC signer | kořen | `Wallet Sandbox TSA` | 825 dní | Secret `sandbox-tsa`; etapa 05 certifikát vydá z existujícího kořene a `sandbox-pki` znovu negeneruje |

Identifikátory `urn:wallet-sandbox:pid-issuer` a `urn:wallet-sandbox:rp-verifier` se v etapě 05 sladí s registrací. Vydávání WRPAC registrovaných relying parties běží přes access-ca a WRPRC podepisuje registrátor; bootstrapové přístupové certifikáty zůstanou z této CA, dokud registrace nevydá nové.

Veřejné certifikáty po publikaci:

- `https://trust.sandbox.walletmap.eu/lote-signer.pem`
- `https://trust.sandbox.walletmap.eu/wallet-provider-ca.pem`
- `https://trust.sandbox.walletmap.eu/root.pem`
