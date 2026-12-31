#!/usr/bin/env bash
# Lokální kontrola rozcestníku bez clusteru a bez výpisu tajných hodnot.
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

html="images/rozcestnik/html/index.html"
[[ -f $html ]] || fail 'Chybí images/rozcestnik/html/index.html.'
[[ -f images/rozcestnik/Dockerfile ]] || fail 'Chybí Dockerfile rozcestníku.'
[[ -f images/rozcestnik/nginx.conf ]] || fail 'Chybí nginx.conf rozcestníku.'

grep -q 'data-tab="rozcestnik"' "$html" || fail 'Chybí záložka Rozcestník.'
grep -q 'data-tab="architektura"' "$html" || fail 'Chybí záložka Architektura.'
grep -q 'lang="cs"' "$html" || fail 'Stránka není v češtině.'

hosts=(
  eudiplo.sandbox.walletmap.eu
  eudiplo-api.sandbox.walletmap.eu
  pid.sandbox.walletmap.eu
  idp.sandbox.walletmap.eu
  wallet-provider.sandbox.walletmap.eu
  rp-registry.sandbox.walletmap.eu
  rp-verifier.sandbox.walletmap.eu
  status.sandbox.walletmap.eu
  trust.sandbox.walletmap.eu
  access-ca.sandbox.walletmap.eu
  rozcestnik.sandbox.walletmap.eu
)

for host in "${hosts[@]}"; do
  grep -q "$host" "$html" || fail "Rozcestník neuvádí veřejný host ${host}."
done

components=(
  'EUDIPLO'
  'Keycloak'
  'PID Issuer'
  'Wallet Provider'
  'Registrátor RP'
  'RP Verifier'
  'Status List'
  'Trust / LoTE'
  'Trust Validator'
  'Access CA'
  'Sandbox TSA'
  'RC signer'
  'eaa-provider'
  'Android peněženka'
  'PostgreSQL a MariaDB'
  'PKI'
)

for component in "${components[@]}"; do
  grep -q "$component" "$html" || fail "Architektura neuvádí komponentu ${component}."
done

grep -q 'registrator.sandbox.walletmap.eu' "$html" || fail 'Rozcestník neuvádí UI registrátoru.'
grep -q 'data-tab="certifikaty"' "$html" || fail 'Chybí záložka Certifikáty.'
grep -q 'data-tab="lote"' "$html" || fail 'Chybí záložka LoTE.'
grep -q 'data-tab="strom"' "$html" || fail 'Chybí záložka Strom PKI.'
grep -q 'pki-tree' images/rozcestnik/html/app.js || fail 'Strom PKI se nevykresluje.'
grep -q 'id="arch-diagram"' "$html" || fail 'Architektura nemá diagram komunikace.'
grep -q 'renderArchDiagram' images/rozcestnik/html/app.js || fail 'Diagram komunikace se nevykresluje.'
python3 - <<'PY' || fail 'Diagram komunikace nemá všechny komponenty nebo hrany.'
import re
js = open('images/rozcestnik/html/app.js').read()
nodes = re.findall(r'\{ id: "([a-z-]+)", name:', js)
edges = re.findall(r'\["([a-z-]+)", "([a-z-]+)", "', js)
expected = {"wallet", "pid-issuer", "keycloak", "wallet-provider", "eudiplo",
            "eudiplo-mcp", "registrar", "registrar-ui", "verifier",
            "trust-validator", "status-list", "trust", "access-ca",
            "eaa-provider", "rc-signer", "tsa", "rozcestnik"}
assert set(nodes) == expected, nodes
assert len(edges) >= 25
edge_lines = [l for l in js.splitlines() if l.strip().startswith('["')]
assert len(edge_lines) == 28, len(edge_lines)
assert all(l.count('", "') >= 5 for l in edge_lines), "hrana bez co/kdy/proc"
for needle in ["arch-edge-hit", "arch-popup", "Co se komunikuje", "openPopup"]:
    assert needle in js, needle
assert all(a in expected and b in expected and a != b for a, b in edges)
for pair in [("wallet", "pid-issuer"), ("eudiplo", "eaa-provider"),
             ("eudiplo", "registrar-ui"), ("registrar-ui", "eudiplo"),
             ("registrar", "rc-signer"), ("rc-signer", "tsa"),
             ("eudiplo-mcp", "eudiplo"), ("rozcestnik", "trust")]:
    assert pair in edges, pair
PY
python3 -c "import json; d=json.load(open('images/rozcestnik/html/pki.json')); assert all('parentCn' in c for c in d['certificates'])" || fail 'Snímek PKI nemá rodiče certifikátů.'
[[ -f images/rozcestnik/html/pki.json ]] || fail 'Chybí snímek PKI pki.json.'
python3 -c "import json; d=json.load(open('images/rozcestnik/html/pki.json')); assert len(d['certificates'])>=20; assert len(d['lists'])==5; assert all(c['description'] for c in d['certificates']); assert any(c['cn']=='Wallet Sandbox Access CA' and c['parentCn']=='Wallet Sandbox WRPAC CA' for c in d['certificates'])" || fail 'Snímek PKI nemá očekávaný obsah.'
grep -q 'src="/app.js?v=0.4.12"' "$html" || fail 'Rozcestník nenačítá app.js s verzí proti cache prohlížeče.'
grep -q 'href="/styles.css?v=0.4.12"' "$html" || fail 'Rozcestník nenačítá styles.css s verzí proti cache prohlížeče.'
grep -q 'add_header Cache-Control "no-cache"' images/rozcestnik/nginx.conf || fail 'NGINX rozcestníku nenutí revalidaci statických souborů.'
grep -q 'location /trust-lists/' images/rozcestnik/nginx.conf || fail 'NGINX rozcestníku neproxuje LoTE seznamy.'
grep -q 'trust-lists/' images/rozcestnik/html/app.js || fail 'Záložka LoTE nenačítá živé seznamy.'
grep -q 'Etapa 09' "$html" || fail 'Architektura neuvádí přeskočenou etapu 09.'
grep -q 'Android peněženka (APK)' "$html" || fail 'Rozcestník nemá kartu stažení APK.'
python3 - <<'PY' || fail 'Odkazy na APK v rozcestníku nejsou úplné.'
import re
html = open('images/rozcestnik/html/index.html').read()
links = re.findall(r'href="(https://github\.com/l-ra/wallet-sandbox/releases/download/apk-(\d+)/app-sandbox-(debug|release)\.apk)"', html)
builds = {}
for _url, build, kind in links:
    builds.setdefault(int(build), set()).add(kind)
assert builds, "žádné odkazy na APK"
current = max(builds)
assert builds[current] == {"debug", "release"}, builds
previous = [b for b in builds if b < current]
assert len(previous) >= 2, builds
assert all(builds[b] == {"debug", "release"} for b in previous), builds
assert 'https://github.com/l-ra/wallet-sandbox/releases"' in html
PY
grep -q 'apk-<run_number>' AGENTS.md || fail 'AGENTS.md nemá pravidlo publikace APK do Releases.'
grep -q 'Po každém buildu APK agent aktualizuje odkazy v rozcestníku' AGENTS.md || fail 'AGENTS.md nemá pravidlo aktualizace odkazů po buildu APK.'
grep -q 'ci-publish-apk-release.sh' .github/workflows/android-apk.yaml || fail 'Workflow Android APK nepublikuje release.'
[[ -f .github/workflows/apk-release-backfill.yaml ]] || fail 'Chybí workflow zpětné publikace APK.'

for needle in "BEGIN PRIVATE" "BEGIN RSA PRIVATE" "password="; do
  grep -q "$needle" "$html" && fail 'Stránka nesmí obsahovat tajné hodnoty.'
done

grep -q 'FROM nginxinc/nginx-unprivileged:1.30.6-alpine' images/rozcestnik/Dockerfile || fail 'Dockerfile rozcestníku nemá připnutý NGINX unprivileged.'
grep -q 'location = /health' images/rozcestnik/nginx.conf || fail 'NGINX rozcestníku nemá /health.'
grep -q 'repository: ghcr.io/l-ra/wallet-sandbox/rozcestnik' rozcestnik/values.yaml || fail 'Chart rozcestnik neukazuje na sandboxový image.'
grep -q 'tag: "0.4.12"' rozcestnik/values.yaml || fail 'Chart rozcestnik změnil připnutou verzi.'
grep -q 'host: rozcestnik.sandbox.walletmap.eu' rozcestnik/values.yaml || fail 'Chart rozcestnik nemá veřejný host.'
grep -q "inputs.chart != 'rozcestnik'" .github/workflows/helm-install.yaml || fail 'helm-install.yaml při instalaci rozcestníku stále zakládá databáze.'
grep -q 'ci-rozcestnik-verify.sh' .github/workflows/helm-install.yaml || fail 'helm-install.yaml po instalaci rozcestníku neověřuje veřejné HTTPS.'
grep -q 'overflow-wrap: anywhere' images/rozcestnik/html/styles.css && fail 'CSS rozcestníku nesmí lámat URL uprostřed slova.'
grep -q 'word-break: break-word' images/rozcestnik/html/styles.css && fail 'CSS rozcestníku nesmí lámat URL uprostřed slova.'
grep -q 'url-host' images/rozcestnik/html/styles.css || fail 'CSS rozcestníku nedrží hostname URL pohromadě.'
grep -q 'decoratePublicUrls' images/rozcestnik/html/app.js || fail 'Rozcestník neoznačuje veřejné URL pro čitelné zalamování.'

bash scripts/helm-lint.sh rozcestnik rozcestnik edw-sbx
rendered=$(helm template rozcestnik rozcestnik --namespace edw-sbx)
grep -q 'kind: Ingress' <<<"$rendered" || fail 'Render rozcestníku nemá Ingress.'
grep -q 'rozcestnik.sandbox.walletmap.eu' <<<"$rendered" || fail 'Render rozcestníku nemá veřejný host.'
grep -q 'ghcr.io/l-ra/wallet-sandbox/rozcestnik:0.4.12' <<<"$rendered" || fail 'Render rozcestníku nemá připnutý image.'
restore_render=$(helm template rozcestnik rozcestnik --namespace edw-sbx-restore --set ingress.enabled=false)
if grep -q 'kind: Ingress' <<<"$restore_render"; then
  fail 'Restore render rozcestníku nesmí obsahovat Ingress.'
fi

printf 'Lokální kontrola rozcestníku prošla.\n'
