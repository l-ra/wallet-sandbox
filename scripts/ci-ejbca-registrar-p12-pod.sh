#!/usr/bin/env bash
# Běží uvnitř podu EJBCA. Nastaví REST, CA a profily WRPAC a případně vydá klientský P12.
# Tajné hodnoty, P12 ani SuperAdmin materiál nevypisuje. TLS_SETUP_ENABLED nemění.
set +x
set -euo pipefail

fail() {
  printf '%s\n' "$1" >&2
  exit 1
}

workdir=/tmp/rp-registrar-p12
env_file=$workdir/job.env
outdir=$workdir/out
cli_log=$workdir/cli.log
profiles_dir=$workdir/profiles
seed_user=wrpac-profile-seed
client_user=rp-registrar
cz_ca='PID Issuer CA - CZ 02'
eu_ca='PID Issuer CA - EU 02'
mgmt_ca=ManagementCA

[[ -f $env_file ]] || fail 'Chybí vstupní soubor úlohy. Obsah se nevypisuje.'
# shellcheck disable=SC1090
source "$env_file"
[[ -n ${P12_PASSWORD:-} && -n ${EJBCA_USERNAME:-} && -n ${EJBCA_PASSWORD:-} && -n ${SEED_PASSWORD:-} ]] \
  || fail 'Vstupní soubor úlohy je neúplný. Hodnoty se nevypisují.'
[[ ${ISSUE_P12:-} == 0 || ${ISSUE_P12:-} == 1 ]] || fail 'ISSUE_P12 musí být 0 nebo 1.'

umask 077
mkdir -p "$outdir" "$profiles_dir"
: >"$cli_log"

ejbca_sh=""
for candidate in /opt/keyfactor/bin/ejbca.sh /opt/ejbca/bin/ejbca.sh; do
  if [[ -x $candidate ]]; then
    ejbca_sh=$candidate
    break
  fi
done
[[ -n $ejbca_sh ]] || fail 'V kontejneru EJBCA chybí ejbca.sh.'

run_cli() {
  if ! "$ejbca_sh" "$@" >>"$cli_log" 2>&1; then
    fail 'Příkaz EJBCA CLI selhal. Výstup se kvůli možným tajným hodnotám nevypisuje.'
  fi
}

run_cli_allow_fail() {
  "$ejbca_sh" "$@" >>"$cli_log" 2>&1
}

cli_out() {
  "$ejbca_sh" "$@" 2>>"$cli_log"
}

ca_exists() {
  cli_out ca listcas | grep -F "CA Name: $1" >/dev/null
}

profile_exists() {
  local kind=$1
  local name=$2
  rm -rf "$profiles_dir"
  mkdir -p "$profiles_dir"
  run_cli ca exportprofiles -d "$profiles_dir"
  compgen -G "$profiles_dir/${kind}_${name}-"*.xml >/dev/null
}

ensure_ca() {
  local name=$1
  local dn=$2
  if ca_exists "$name"; then
    printf 'CA %s už v EJBCA existuje.\n' "$name"
    return
  fi
  if ! run_cli_allow_fail ca init --caname "$name" --dn "$dn" --tokenType soft --tokenPass null \
    --keyspec 2048 --keytype RSA --policy null -v 3650 -s SHA256WithRSA; then
    run_cli ca init --caname "$name" --dn "$dn" --tokenType soft \
      --keyspec 2048 --keytype RSA --policy null -v 3650 -s SHA256WithRSA
  fi
  ca_exists "$name" || fail "CA $name se nepodařilo založit."
  printf 'CA %s je založená.\n' "$name"
}

enable_rest() {
  run_cli config protocols enable --name REST_CERTIFICATE_MANAGEMENT
  if ! cli_out config protocols status --name REST_CERTIFICATE_MANAGEMENT | grep -F 'Enabled' >/dev/null; then
    fail 'REST Certificate Management se nepodařilo zapnout.'
  fi
  printf 'REST Certificate Management je zapnuté.\n'
}

clone_profile_xml() {
  local src_glob=$1
  local dest_name=$2
  local src
  src=$(compgen -G "$src_glob" | head -n 1 || true)
  [[ -n $src && -f $src ]] || fail 'Chybí zdrojový XML profil pro klonování WRPAC.'
  cp "$src" "$dest_name"
}

ensure_wrpac_profiles() {
  local have_cert=0
  local have_ee=0
  if profile_exists certprofile WRPAC; then
    have_cert=1
  fi
  if profile_exists entityprofile WRPAC; then
    have_ee=1
  fi
  if [[ $have_cert -eq 1 && $have_ee -eq 1 ]]; then
    printf 'Profily WRPAC už v EJBCA existují.\n'
    ensure_wrpac_overrides
    return
  fi

  if ! profile_exists certprofile ClientAuthenticationCP || ! profile_exists entityprofile ClientAuthenticationEEP; then
    if run_cli_allow_fail ra findendentity --username "$seed_user"; then
      run_cli ra delendentity --username "$seed_user" -force
    fi
    run_cli ra addendentity --username "$seed_user" --password "$SEED_PASSWORD" \
      --dn "CN=wrpac-profile-seed,O=Wallet Sandbox,C=CZ" --caname "$mgmt_ca" \
      --type 1 --token P12 --validity 365d
  fi

  rm -rf "$profiles_dir"
  mkdir -p "$profiles_dir"
  run_cli ca exportprofiles -d "$profiles_dir"

  local import_dir=$workdir/import
  rm -rf "$import_dir"
  mkdir -p "$import_dir"
  if [[ $have_cert -eq 0 ]]; then
    clone_profile_xml "$profiles_dir/certprofile_ClientAuthenticationCP-"*.xml \
      "$import_dir/certprofile_WRPAC-21001.xml"
  fi
  if [[ $have_ee -eq 0 ]]; then
    clone_profile_xml "$profiles_dir/entityprofile_ClientAuthenticationEEP-"*.xml \
      "$import_dir/entityprofile_WRPAC-21002.xml"
  fi
  run_cli ca importprofiles -d "$import_dir"
  profile_exists certprofile WRPAC || fail 'Certifikátový profil WRPAC po importu chybí.'
  profile_exists entityprofile WRPAC || fail 'End entity profil WRPAC po importu chybí.'
  printf 'Profily WRPAC jsou v EJBCA připravené.\n'
  ensure_wrpac_overrides
}

ensure_wrpac_overrides() {
  # organizationIdentifier není v EJBCA CE podporované DN pole EE profilu.
  # DN i SAN proto musí přijít z CSR důvěryhodného registrátoru.
  run_cli ca editcertificateprofile WRPAC allowDNOverride --value true
  run_cli ca editcertificateprofile WRPAC allowExtensionOverride --value true
  printf 'Certifikátový profil WRPAC má povolený DN a extension override z CSR.\n'
}

ensure_wrpac2_profile() {
  # EE profil WRPAC nemá cert profil WRPAC mezi dostupnými, takže enroll
  # se subject_dn padá. WRPAC2 je jeho kopie s dostupným i výchozím
  # cert profilem WRPAC.
  if profile_exists entityprofile WRPAC2; then
    printf 'End entity profil WRPAC2 už v EJBCA existuje.\n'
    return
  fi
  rm -rf "$profiles_dir"
  mkdir -p "$profiles_dir"
  run_cli ca exportprofiles -d "$profiles_dir"
  local src
  src=$(compgen -G "$profiles_dir/entityprofile_WRPAC-"*.xml | head -n 1 || true)
  [[ -n $src && -f $src ]] || fail 'Chybí exportovaný EE profil WRPAC pro klonování WRPAC2.'
  local import_dir=$workdir/import-wrpac2
  rm -rf "$import_dir"
  mkdir -p "$import_dir"
  sed -e 's/1;4;9;2038737715/1;4;9;2038737715;21001/' \
      -e 's|<string>2038737715</string>|<string>21001</string>|' \
      "$src" > "$import_dir/entityprofile_WRPAC2-21003.xml"
  run_cli ca importprofiles -d "$import_dir"
  profile_exists entityprofile WRPAC2 || fail 'End entity profil WRPAC2 po importu chybí.'
  printf 'End entity profil WRPAC2 je v EJBCA připravený.\n'
}

ensure_role_member() {
  if run_cli_allow_fail roles addrolemember --role "Super Administrator Role" \
    --caname "$mgmt_ca" --with WITH_COMMONNAME --value "$client_user"; then
    printf 'Klientský certifikát registrátoru je členem role Super Administrator Role.\n'
  else
    printf 'Člen role pro klientský certifikát už existuje, nebo ho EJBCA znovu nepřidala.\n'
  fi
}

issue_p12() {
  if run_cli_allow_fail ra findendentity --username "$client_user"; then
    run_cli ra setendentitystatus --username "$client_user" -S 10
  else
    run_cli ra addendentity --username "$client_user" --password "$P12_PASSWORD" \
      --dn "CN=rp-registrar,O=Wallet Sandbox,C=CZ" --caname "$mgmt_ca" \
      --type 1 --token P12 --certprofile ENDUSER --eeprofile EMPTY
  fi
  run_cli ra setclearpwd --username "$client_user" --password "$P12_PASSWORD"
  rm -f "$outdir/rp-registrar.p12" "$outdir/${client_user}.p12"
  run_cli batch --username "$client_user" -dir "$outdir" --keyalg RSA --keyspec 2048
  local p12=""
  if [[ -f $outdir/${client_user}.p12 ]]; then
    p12=$outdir/${client_user}.p12
  elif [[ -f $outdir/rp-registrar.p12 ]]; then
    p12=$outdir/rp-registrar.p12
  else
    p12=$(compgen -G "$outdir/"*.p12 | head -n 1 || true)
  fi
  [[ -n $p12 && -s $p12 ]] || fail 'EJBCA nevydala klientský P12. Obsah se nevypisuje.'
  mv "$p12" "$outdir/client.p12"
  chmod 600 "$outdir/client.p12"
  printf 'Klientský P12 registrátoru je vydaný. Obsah se nevypisuje.\n'
}

export_ca_cert() {
  local name=$1
  local file=$2
  run_cli ca getcacert --caname "$name" -f "$outdir/$file"
  grep -q 'BEGIN CERTIFICATE' "$outdir/$file" \
    || fail "Veřejný certifikát CA $name se nepodařilo exportovat."
  chmod 644 "$outdir/$file"
  printf 'Veřejný certifikát CA %s je exportovaný.\n' "$name"
}

export_management_ca() {
  export_ca_cert "$mgmt_ca" management-ca.pem
}

ca_exists "$mgmt_ca" || fail 'V EJBCA chybí ManagementCA. TLS_SETUP_ENABLED se nemění.'
enable_rest
ensure_ca "$cz_ca" "CN=PID Issuer CA - CZ 02,O=Wallet Sandbox,C=CZ"
ensure_ca "$eu_ca" "CN=PID Issuer CA - EU 02,O=Wallet Sandbox,C=EU"
ensure_wrpac_profiles
ensure_wrpac2_profile
if [[ $ISSUE_P12 == 1 ]]; then
  issue_p12
  ensure_role_member
fi
export_management_ca
# Veřejné certifikáty EJBCA CA pro LoTE WRPACProviders (issue #102).
export_ca_cert "$cz_ca" ejbca-cz-ca.pem
export_ca_cert "$eu_ca" ejbca-eu-ca.pem
printf 'Konfigurace EJBCA pro registrátor je hotová. Tajné hodnoty se nevypisují.\n'
