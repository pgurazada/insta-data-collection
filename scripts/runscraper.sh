#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")/.."
for arg in "$@"; do
    if [[ "$arg" == --help || "$arg" == -h ]]; then
        exec "${PYTHON:-.venv/bin/python}" src/insta-comment-scraper.py --help
    fi
done
"${PYTHON:-.venv/bin/python}" src/insta-comment-scraper.py "$@"

# Only stop an explicitly configured worker after successful collection.
if [[ -n "${WORKER_INSTANCE:-}" ]]; then
    gcloud compute instances stop "$WORKER_INSTANCE" --zone="${WORKER_ZONE:?Set WORKER_ZONE}"
fi
