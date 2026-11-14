#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
mkdir -p tmp
.venv/bin/python scripts/run_singapore.py
.venv/bin/python -m pytest -q --junitxml=tmp/pytest-review.xml
.venv/bin/python scripts/verify_pilot.py --pytest-report tmp/pytest-review.xml
.venv/bin/python scripts/write_pilot_report.py
