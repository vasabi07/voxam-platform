#!/usr/bin/env bash
# Bring up and seed the full local VOXAM stack. Safe to re-run: every step
# checks before it writes.
#
#   scripts/bootstrap_local.sh            # everything
#   SKIP_CONTENT=1 scripts/bootstrap_local.sh   # skip the CLAT Neo4j ingest
#
# Needs: docker (compose v2), supabase CLI, pnpm, uv. See docs/local_setup.md.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"

PY_ENV="python/.env"
NEXT_ENV="nextjs/.env.local"
PYRUN=(uv run --project python python)
LOCAL_MARKER="for the LOCAL stack"

step() { printf '\n\033[1m==> %s\033[0m\n' "$*"; }
die()  { printf '\033[31mERROR:\033[0m %s\n' "$*" >&2; exit 1; }

# --- 0. Prerequisites ---------------------------------------------------------
step "Checking prerequisites"
for bin in docker supabase pnpm uv; do
  command -v "$bin" >/dev/null || die "$bin not found (see docs/local_setup.md)"
done
docker info >/dev/null 2>&1 || die "Docker daemon is not running"

# --- 1. Env files -------------------------------------------------------------
# Never overwrite an env file that points at cloud services.
step "Env files"
for pair in "$PY_ENV:python/.env.example" "$NEXT_ENV:nextjs/.env.example"; do
  target="${pair%%:*}"; example="${pair##*:}"
  if [[ ! -f "$target" ]]; then
    cp "$example" "$target"
    echo "created $target from $example"
  elif ! grep -q "$LOCAL_MARKER" "$target"; then
    die "$target exists and is not a local-stack env. Move it aside first, e.g.
       mv $target $target.cloud
     then re-run. Copy your AI provider keys into the new file afterwards."
  else
    echo "$target ok"
  fi
done

# --- 2. Supabase signing key (ES256) ------------------------------------------
step "Supabase ES256 signing key"
"${PYRUN[@]}" scripts/gen_supabase_signing_key.py

# --- 3. Docker services -------------------------------------------------------
step "Starting redis, neo4j, livekit, minio"
docker compose -f docker-compose.dev.yml up -d --wait redis neo4j minio livekit
docker compose -f docker-compose.dev.yml run --rm minio-init

# --- 4. Supabase --------------------------------------------------------------
step "Starting local Supabase"
supabase start --workdir infra
SB_ENV="$(supabase status --workdir infra -o env)"
sb_get() { printf '%s\n' "$SB_ENV" | sed -n "s/^$1=\"\{0,1\}\([^\"]*\)\"\{0,1\}$/\1/p" | head -1; }
ANON_KEY="$(sb_get ANON_KEY)"; [[ -n "$ANON_KEY" ]] || ANON_KEY="$(sb_get PUBLISHABLE_KEY)"
SERVICE_KEY="$(sb_get SERVICE_ROLE_KEY)"; [[ -n "$SERVICE_KEY" ]] || SERVICE_KEY="$(sb_get SECRET_KEY)"
[[ -n "$ANON_KEY" && -n "$SERVICE_KEY" ]] || die "could not read keys from 'supabase status'"
"${PYRUN[@]}" scripts/bootstrap_local.py set-env "$PY_ENV" SUPABASE_ANON_KEY "$ANON_KEY"
"${PYRUN[@]}" scripts/bootstrap_local.py set-env "$PY_ENV" SUPABASE_SERVICE_ROLE_KEY "$SERVICE_KEY"
"${PYRUN[@]}" scripts/bootstrap_local.py set-env "$NEXT_ENV" NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY "$ANON_KEY"
echo "wrote Supabase keys to $PY_ENV and $NEXT_ENV"

# --- 5. Postgres schema -------------------------------------------------------
step "Postgres schema (prisma db push)"
(cd nextjs && pnpm install --frozen-lockfile >/dev/null && pnpm exec prisma db push && pnpm exec prisma generate >/dev/null)

step "Supabase SQL: credit RPCs, RLS, grants"
DB_CONTAINER="supabase_db_voxam"
for f in supabase/increment_credits.sql supabase/rls_setup.sql supabase/migrations/*.sql; do
  echo "applying $f"
  docker exec -i "$DB_CONTAINER" psql -q -U postgres -d postgres -v ON_ERROR_STOP=1 < "$f"
done

step "Seeding plans"
(cd nextjs && pnpm exec tsx prisma/seed.ts)

# --- 6. Neo4j indexes ---------------------------------------------------------
step "Neo4j indexes"
(cd python && uv run python setup_vector_index.py && uv run python scripts/setup_neo4j_indexes.py)

# --- 7. Demo user + CLAT voice beta paper ------------------------------------
step "Demo user and grants"
"${PYRUN[@]}" scripts/bootstrap_local.py demo-user

step "CLAT voice beta paper"
"${PYRUN[@]}" scripts/bootstrap_local.py clat-beta

# --- 8. CLAT curated content into Neo4j ---------------------------------------
# Each generator MERGEs, so re-running a batch is harmless, but it re-embeds
# (OpenAI cost), so sections that already have questions are skipped.
if [[ "${SKIP_CONTENT:-0}" == "1" ]]; then
  step "Skipping CLAT content ingest (SKIP_CONTENT=1)"
else
  step "CLAT curated content"
  grep -q '^OPENAI_API_KEY=..*' "$PY_ENV" || die "OPENAI_API_KEY is empty in $PY_ENV (needed for embeddings). Set it or use SKIP_CONTENT=1."
  STATUS="$("${PYRUN[@]}" scripts/bootstrap_local.py content-status)"
  echo "$STATUS"
  ingest() {  # section generator batch-glob
    local section="$1" gen="$2" glob="$3"
    if [[ "$(printf '%s\n' "$STATUS" | sed -n "s/^$section=//p")" != "0" ]]; then
      echo "$section already ingested; skipping"; return
    fi
    for batch in $(ls python/scripts/$glob | sort -V); do
      echo "ingesting $batch"
      (cd python && uv run python "scripts/$gen" --batch "scripts/$(basename "$batch")")
    done
  }
  ingest legal_reasoning   clat_content_generator.py         'clat_legal_reasoning_batch*.json'
  ingest english           clat_english_content_generator.py 'clat_english_batch*.json'
  ingest logical_reasoning clat_lr_content_generator.py      'clat_lr_batch*.json'
  ingest quantitative      clat_qt_content_generator.py      'clat_qt_batch*.json'
  ingest current_affairs_gk clat_gk_content_generator.py     'clat_gk_batch*.json'
  "${PYRUN[@]}" scripts/bootstrap_local.py content-status
fi

# --- Done ---------------------------------------------------------------------
step "Local stack ready"
cat <<EOF
  App processes:  scripts/dev_processes.sh      (API :8000, Celery worker, beat)
  Frontend:       cd nextjs && pnpm dev         (http://localhost:3000)
  Demo login:     demo@voxam.local / voxam-demo-1234   then open /clat
  Supabase Studio http://127.0.0.1:54323   Mail: http://127.0.0.1:54324
  Neo4j browser   http://localhost:7474 (neo4j / voxam-local-pw)
  MinIO console   http://localhost:9001 (minioadmin / minioadmin)

  Still needed in $PY_ENV: OPENAI_API_KEY, DEEPINFRA_API_KEY, DEEPGRAM_API_KEY
  (plus GOOGLE_APPLICATION_CREDENTIALS for India TTS, MISTRAL_API_KEY for uploads).
EOF
