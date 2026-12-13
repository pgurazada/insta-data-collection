#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
python="${PYTHON:-python3}"
if ! command -v "$python" >/dev/null && command -v apt-get >/dev/null; then
    sudo apt-get update
    sudo apt-get install -y python3 ca-certificates
fi
"$python" -c 'import ssl, sys
if sys.version_info < (3, 11):
    sys.exit("Python 3.11+ required. Set PYTHON to a supported interpreter.")'
mkdir -p data/raw data/processed
echo "Ready. Only the Python standard library is required."
