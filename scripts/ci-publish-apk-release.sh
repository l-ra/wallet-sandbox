#!/usr/bin/env bash
# Publikuje APK jako assety GitHub Release, aby šly stáhnout veřejně a trvale.
# Artefakty Actions bez přihlášení stáhnout nejdou a po 90 dnech expirují.
# Použití: ci-publish-apk-release.sh <tag> <titulek> <cilovy-commit> <poznamky.md> <apk...>
set -euo pipefail

tag=${1:?chybí tag}
title=${2:?chybí titulek}
target=${3:?chybí cílový commit}
notes=${4:?chybí soubor s poznámkami}
shift 4

[[ $tag =~ ^apk-[0-9]+$ ]] || { printf 'Neplatný tag %s.\n' "$tag" >&2; exit 1; }
[[ $target =~ ^[0-9a-f]{40}$ ]] || { printf 'Neplatný cílový commit.\n' >&2; exit 1; }
[[ -f $notes ]] || { printf 'Chybí poznámky %s.\n' "$notes" >&2; exit 1; }
[[ $# -ge 1 ]] || { printf 'Chybí APK k publikaci.\n' >&2; exit 1; }
for apk in "$@"; do
  [[ -f $apk ]] || { printf 'Chybí APK %s.\n' "$apk" >&2; exit 1; }
done
command -v gh >/dev/null || { printf 'Chybí gh.\n' >&2; exit 1; }

if gh release view "$tag" >/dev/null 2>&1; then
  printf 'Release %s existuje, assety se přepíšou.\n' "$tag"
  gh release upload "$tag" "$@" --clobber
  gh release edit "$tag" --title "$title" --notes-file "$notes"
else
  gh release create "$tag" "$@" --title "$title" --notes-file "$notes" --target "$target"
fi

gh release view "$tag" --json tagName,url,assets \
  --jq '"Release \(.tagName): \(.url)", (.assets[] | "  \(.name) \(.size) B \(.url)")'
