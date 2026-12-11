#!/bin/sh
# Rerun the GlazeWash GSB acceptance flow: all unit tests plus the
# end-to-end CLI/HTTP scenario driver (real presses, ledger restart, replay).
set -eu
cd "$(CDPATH= cd -- "$(dirname -- "$0")/.." && pwd)"

PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1 python3 -B -m unittest discover -s tests -p 'test_*.py'
python3 -B scripts/verify_gsb.py
