#!/usr/bin/env bash
set -euo pipefail

DIR="$(cd "$(dirname "$0")" && pwd)"
PORT="${PORT:-8000}"
export HF_HUB_DISABLE_XET="${HF_HUB_DISABLE_XET:-1}"

echo "Starting Docling v2 Studio at http://127.0.0.1:${PORT}"
exec "${DIR}/.venv/bin/uvicorn" backend.app:app --app-dir "${DIR}" --host 127.0.0.1 --port "${PORT}"
