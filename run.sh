#!/usr/bin/env bash
# Local quickstart: installs deps, seeds the demo dataset, serves everything on :8000
set -e
cd "$(dirname "$0")/backend"
pip install -r requirements.txt
[ -f audit.db ] || python seed.py
exec uvicorn app.main:app --host 0.0.0.0 --port "${PORT:-8000}"
