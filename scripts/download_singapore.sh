#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p data/source
.venv/bin/overturemaps download --release=2026-10-21.0 --bbox=103.0,0.8,105.0,1.8 -f geoparquet --type=division_area -o data/source/singapore-region-division-areas.parquet
.venv/bin/overturemaps download --release=2026-10-21.0 --bbox=103.0,0.8,105.0,1.8 -f geoparquet --type=building -o data/source/singapore-region-buildings.parquet
