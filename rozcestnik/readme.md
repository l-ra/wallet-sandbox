# rozcestnik – definice sandboxového nasazení

Pravidla práce: [AGENTS.md](../AGENTS.md). Instalace na cíl jde jen přes GitHub Actions. Chart v Gitu neznamená běžící instanci.

Veřejný host je `rozcestnik.sandbox.walletmap.eu` s vlastním TLS secretem `rozcestnik-sandbox-tls`. Dostupnost se ověřuje přímým HTTPS requestem na hostname. Na adresu Ingress ve `status.loadBalancer` se nečeká.

Stránka má záložky Rozcestník, Architektura, Certifikáty, LoTE, Strom PKI a Wallet lifecycle. **Rozcestník** odkazuje na veřejná URL sandboxu a na stažení debug i release APK Android peněženky z GitHub Releases, aktuální verzi i předchozí verze; po každém buildu APK se odkazy aktualizují podle pravidla v `AGENTS.md`. **Architektura** popisuje sandbox a každou komponentu a obsahuje interaktivní diagram komunikace komponent: kliknutí na komponentu zvýrazní odchozí komunikaci, druhé kliknutí příchozí a třetí zvýraznění zruší. Text je česky. Služba nemá databázi ani Kubernetes Secret s tajnými hodnotami.

Image se sestaví z `images/rozcestnik/` jako `ghcr.io/l-ra/wallet-sandbox/rozcestnik:0.4.12` pro `linux/amd64` a `linux/arm64`. Základ je `nginxinc/nginx-unprivileged:1.30.6-alpine`. Před instalací musí image existovat v GHCR po ručním `ghcr-publish.yaml` s volbou `rozcestnik`. Instalace na cíl je `helm-install.yaml` s chartem `rozcestnik`, release `rozcestnik` a namespace `edw-sbx`. Tuto revizi na cíl nenasazujte, dokud není PR sloučené a CI zelené.

Lokální kontrola bez clusteru:

```sh
bash scripts/helm-lint.sh rozcestnik rozcestnik edw-sbx
bash scripts/test-rozcestnik.sh
```

Záložka Certifikáty čte `pki.json`, snímek veřejných certifikátů PKI vytvořený skriptem `scripts/rozcestnik-pki-snapshot.py` z veřejných zdrojů sandboxu. Záložka LoTE načítá živé seznamy přes nginx proxy `/trust-lists/` na `trust.sandbox.walletmap.eu`, protože trust host nemá CORS hlavičky.
