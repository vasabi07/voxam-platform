#!/usr/bin/env bash
# Run the backend processes on the host against the local stack:
# FastAPI (with the in-process voice agents), Celery worker, Celery beat.
# Ctrl-C stops all three. Logs are prefixed per process.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT/python"

pids=()
run() {  # name command...
  local name="$1"; shift
  ( "$@" 2>&1 | sed -u "s/^/[$name] /" ) &
  pids+=("$!")
}
cleanup() { kill "${pids[@]}" 2>/dev/null || true; wait 2>/dev/null || true; }
trap cleanup INT TERM EXIT

run api    uv run uvicorn api:app --reload --port 8000
run worker uv run celery -A celery_app worker --loglevel=info --concurrency=2
run beat   uv run celery -A celery_app beat --loglevel=info

wait
