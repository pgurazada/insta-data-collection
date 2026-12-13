#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python="${PYTHON:-python3}"
if command -v apt-get >/dev/null && ! "$python" -c 'import venv, ensurepip' 2>/dev/null; then
    sudo apt-get update
    sudo apt-get install -y python3 python3-venv ca-certificates
fi
"$python" -c 'import sys
if sys.version_info < (3, 11):
    sys.exit("Python 3.11+ required. Set PYTHON to a supported interpreter.")'
"$python" -m venv .venv
.venv/bin/python -m pip install --disable-pip-version-check -r requirements.txt
mkdir -p data/raw data/processed
