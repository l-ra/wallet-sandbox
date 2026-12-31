#!/usr/bin/env bash
# Po nasazení ověří veřejné HTTPS rozcestníku přímým requestem. Na adresu Ingress nečeká.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

command -v curl >/dev/null || fail 'Chybí curl.'

host=rozcestnik.sandbox.walletmap.eu
base="https://${host}"
workdir="${HOME}/.cache/wallet-sandbox-rozcestnik"
mkdir -p "$workdir"

http_code() {
  curl --silent --show-error --output /dev/null --write-out '%{http_code}' --max-time 30 "$1"
}

expect_ok() {
  local url=$1
  local attempt code
  for attempt in 1 2 3 4 5 6; do
    code=$(http_code "$url" || true)
    if [[ $code == 200 ]]; then
      printf 'HTTPS %s vrátilo 200.\n' "$url"
      return 0
    fi
    sleep 10
  done
  fail "HTTPS $url nevrátilo 200."
}

expect_ok "${base}/health"
curl --silent --show-error --fail --max-time 30 "${base}/health" -o "${workdir}/health.txt"
grep -q 'ok' "${workdir}/health.txt" || fail 'Health rozcestníku nevrátil ok.'

expect_ok "${base}/"
curl --silent --show-error --fail --max-time 30 "${base}/" -o "${workdir}/index.html"
grep -q 'data-tab="rozcestnik"' "${workdir}/index.html" || fail 'Živá stránka nemá záložku Rozcestník.'
grep -q 'data-tab="architektura"' "${workdir}/index.html" || fail 'Živá stránka nemá záložku Architektura.'
grep -q 'idp.sandbox.walletmap.eu' "${workdir}/index.html" || fail 'Živá stránka neuvádí Keycloak.'
grep -q 'pid.sandbox.walletmap.eu' "${workdir}/index.html" || fail 'Živá stránka neuvádí PID Issuer.'
grep -q 'registrator.sandbox.walletmap.eu' "${workdir}/index.html" || fail 'Živá stránka neuvádí UI registrátoru.'
grep -q 'access-ca.sandbox.walletmap.eu' "${workdir}/index.html" || fail 'Živá stránka neuvádí access-ca.'
grep -q 'id="arch-diagram"' "${workdir}/index.html" || fail 'Živá stránka nemá diagram komunikace.'
grep -q 'releases/download/apk-' "${workdir}/index.html" || fail 'Živá stránka nemá odkazy na stažení APK.'
grep -q 'app-sandbox-debug.apk' "${workdir}/index.html" || fail 'Živá stránka nemá odkaz na debug APK.'
grep -q 'app-sandbox-release.apk' "${workdir}/index.html" || fail 'Živá stránka nemá odkaz na release APK.'
grep -q 'src="/app.js?v=' "${workdir}/index.html" || fail 'Živá stránka nenačítá app.js s verzí proti cache.'
curl --silent --show-error --fail --max-time 30 -D "${workdir}/app-js-headers.txt" -o "${workdir}/app.js" "${base}/app.js"
grep -qi '^Cache-Control: no-cache' "${workdir}/app-js-headers.txt" || fail 'Živý app.js nemá Cache-Control no-cache.'
grep -q 'renderArchDiagram' "${workdir}/app.js" || fail 'Živý app.js nevykresluje diagram komunikace.'
grep -q 'arch-popup' "${workdir}/app.js" || fail 'Živý app.js nemá popup podstaty komunikace.'
grep -q 'arch-edge-hit' "${workdir}/app.js" || fail 'Živý app.js nemá klikatelné hrany diagramu.'
expect_ok "${base}/pki.json"
curl --silent --show-error --fail --max-time 30 "${base}/pki.json" -o "${workdir}/pki.json"
python3 -c "import json,sys; d=json.load(open(sys.argv[1])); assert any(c['cn']=='Wallet Sandbox Access CA' for c in d['certificates'])" "${workdir}/pki.json" || fail 'Živý snímek PKI nemá access-ca.'

printf 'Veřejné HTTPS rozcestníku odpovídá.\n'
