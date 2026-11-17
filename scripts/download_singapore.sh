#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/source
download_if_absent() {
  local feature_type="$1" output_path="$2"
  if [[ -f "$output_path" && -f "$output_path.state" ]]; then
    printf 'Retaining existing snapshot: %s\n' "$output_path"
  elif [[ -e "$output_path" || -e "$output_path.state" ]]; then
    printf 'Incomplete existing snapshot; inspect before replacing: %s\n' "$output_path" >&2
    exit 1
  else
    .venv/bin/overturemaps download --release=2026-10-21.0 --bbox=103.0,0.8,105.0,1.8 -f geoparquet --type="$feature_type" -o "$output_path"
  fi
}
download_if_absent division_area data/source/singapore-region-division-areas.parquet
download_if_absent building data/source/singapore-region-buildings.parquet
