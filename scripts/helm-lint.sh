#!/usr/bin/env bash
# Lint a render chartu bez připojení ke clusteru.
set -euo pipefail

chart=${1:-eudiplo}
release=${2:-default}
namespace=${3:-edw-sbx}

repo_root=$(git rev-parse --show-toplevel)
cd -- "$repo_root"

if [[ ! -f $chart/Chart.yaml ]]; then
  printf 'Chart %s neexistuje.\n' "$chart" >&2
  exit 1
fi

helm lint "$chart"
helm template "$release" "$chart" --namespace "$namespace" >/dev/null
printf 'Chart %s: lint i render prošly.\n' "$chart"
