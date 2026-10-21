# Local setup

Run all of VOXAM on one machine: databases and services in Docker, the
Python backend and Next.js on the host. Written 2026-10-21 and **not yet
run end to end**. The first boot is the test, and the steps marked
*verify* are where it is most likely to need a tweak.

## What runs where

| Piece | Runs as | Address |
|---|---|---|
| Postgres + Auth + Studio | Supabase CLI (its own containers) | API `127.0.0.1:54321`, DB `:54322`, Studio `:54323`, mail `:54324` |
| Neo4j 5 | `docker-compose.dev.yml` | bolt `localhost:7687`, browser `:7474` |
| Redis Stack (JSON + Search) | `docker-compose.dev.yml` | `localhost:6379` |
| LiveKit (dev mode) | `docker-compose.dev.yml` | `ws://localhost:7880` (+ 7881/tcp, 7882/udp) |
| MinIO (stands in for R2) | `docker-compose.dev.yml` | S3 `localhost:9000`, console `:9001` |
| FastAPI + voice agents, Celery workers (correction, ingestion), beat | host, `scripts/dev_processes.sh` | `localhost:8000` |
| Next.js | host, `pnpm dev` | `localhost:3000` |
| OpenAI, DeepInfra, Deepgram, Mistral (Sarvam for Indic voice) | cloud | your keys |

**Why the backend isn't in Docker:** the voice agent runs inside the API
process and does WebRTC with LiveKit. LiveKit advertises `127.0.0.1`, and
the browser uploads to MinIO through presigned URLs. Both only work when the
browser and the API reach the services at the same `localhost` addresses.
The deploy-style compose files in `python/` are unchanged.

## One-time installs
- Docker Desktop (compose v2)
- Supabase CLI: `brew install supabase/tap/supabase`
- `pnpm` and `uv` (already used by the repo)

## First run

```bash
# Keep your old cloud env files; the bootstrap refuses to overwrite them.
mv python/.env python/.env.cloud
mv nextjs/.env.local nextjs/.env.local.cloud   # if present

scripts/bootstrap_local.sh
```

Then paste your AI keys into `python/.env` (at least `OPENAI_API_KEY`,
`DEEPINFRA_API_KEY` and `DEEPGRAM_API_KEY`). The bootstrap needs
`OPENAI_API_KEY` before step 8 to embed the CLAT content, so either set it
before running, or run once with `SKIP_CONTENT=1` and again after.

What the bootstrap does (re-runnable; every step checks first):
1. Creates `python/.env` and `nextjs/.env.local` from the `.env.example`
   files.
2. Generates an ES256 signing key at `infra/supabase/signing_keys.json`
   (gitignored). `python/security.py` only accepts ES256 tokens verified
   against JWKS.
3. Starts Redis, Neo4j, LiveKit and MinIO, and creates the buckets.
4. Starts Supabase (`supabase start --workdir infra`) and writes its keys
   into both env files.
5. `prisma db push`, then the SQL in `supabase/` (credit RPCs, RLS,
   grants), then `prisma/seed.ts` (plans).
6. Creates the Neo4j vector and fulltext indexes.
7. Creates the demo user `demo@voxam.local` / `voxam-demo-1234` with CLAT
   and Workspace grants, and seeds the CLAT voice beta paper.
8. Ingests the curated CLAT content (legal x9, english x10, logical x10,
   quant x10, GK x1 batches). Sections that already have questions are
   skipped. GK has 6 passages, exactly one mock's quota, so every mock
   gets the same GK section until more batches are curated.

## Every day

```bash
docker compose -f docker-compose.dev.yml up -d
supabase start --workdir infra
scripts/dev_processes.sh          # terminal 1
cd nextjs && pnpm dev             # terminal 2
```

Sign in at `http://localhost:3000/login` and go to `/clat` directly (see
the known issues below).

Stop: `supabase stop --workdir infra` and
`docker compose -f docker-compose.dev.yml down`. Add `-v` to the compose
command to wipe Neo4j, Redis and MinIO data.

## Tests

```bash
cd python && uv run --extra dev pytest                     # unit, offline
cd python && uv run --extra dev pytest --run-integration   # needs this stack
cd python && uv run --extra dev pytest --run-live          # real LLM calls
cd nextjs && pnpm exec vitest run
```

## Verify on first boot
- **Supabase asymmetric keys.** `infra/supabase/config.toml` sets
  `[auth] signing_keys_path`. Check that
  `curl http://127.0.0.1:54321/auth/v1/.well-known/jwks.json` lists an
  `ES256` key and that a signed-in request to the API is not a 401. If the
  CLI version predates signing keys, upgrade it.
- **`supabase status -o env` key names.** The bootstrap reads `ANON_KEY` /
  `SERVICE_ROLE_KEY` and falls back to `PUBLISHABLE_KEY` / `SECRET_KEY`.
- **LiveKit over Docker Desktop.** If audio never connects, the UDP port
  is the usual suspect; LiveKit falls back to TCP 7881. Running the
  `livekit-server` binary on the host (`brew install livekit`,
  `livekit-server --dev`) removes Docker from the path.
- **Image tags.** `livekit-server`, `minio` and `mc` are on `latest`; pin
  them to the versions that worked.

## Known issues for local use
- Password sign-in redirects to `/coming-soon` unless the hostname is
  `clat.voxam.in` (`nextjs/app/login/page.tsx:118`). Open `/clat` manually.
  To be fixed in the UI pass.
- Celery beat schedules the daily GK scrape (`celery_app.py:58`), which needs
  `TAVILY_API_KEY`. Without the key the job just fails; nothing else
  depends on it.
- The CLAT voice exam still uses the single seeded beta paper
  (`CLAT_BETA_QP_ID`). A per-session paper is design doc D2.
