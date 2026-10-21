# 0016 - Local-first stack: Docker services, Supabase CLI, MinIO; backend on host

- **Status:** Accepted (not yet run end to end)
- **Date:** 2026-10-21
- **Area:** infra

## Context
VOXAM became a portfolio project. The cloud services it ran on (Supabase
cloud, Neo4j Aura, Redis Cloud, an Azure VM whose trial ended 2026-05-05)
were gone or paused. It has to run on one laptop from a fresh clone, for
development and for a demo recording.

## Options considered
| Option | Trade-off | Verdict |
|---|---|---|
| Re-provision cloud services | Closest to production; costs money; slow to iterate | Rejected for now |
| Everything in Docker, backend included | One command, but WebRTC and presigned uploads break: LiveKit advertises an address the browser and the container see differently, and MinIO presigned URLs would contain a hostname the browser can't reach | Rejected |
| **Backing services in Docker; Supabase via its CLI; API, Celery and Next.js on the host** | Everyone reaches every service at the same `localhost` address; hot reload | **Chosen** |

## Decision
`docker-compose.dev.yml` runs Redis Stack (RedisJSON + RediSearch, needed
by the LangGraph checkpointer), Neo4j 5, the LiveKit dev server and MinIO
(standing in for R2 via boto3 `endpoint_url`). The Supabase CLI runs
Postgres, Auth and Studio with an **ES256** signing key (0014). One
idempotent `scripts/bootstrap_local.sh` does env files, schema, RLS SQL,
plans, Neo4j indexes, a demo user and CLAT content.
`scripts/dev_processes.sh` runs the API, a correction worker and an
ingestion worker (separate queues) and beat.

## Consequences
- AI providers stay cloud (OpenAI, DeepInfra, Deepgram, Mistral): keys needed.
- Things to verify on first boot are listed in `docs/local_setup.md`
  (Supabase signing keys, LiveKit UDP through Docker Desktop, image tags).
- The deploy-style `python/docker-compose*.yml` files are kept unchanged.

## Evidence
`docker-compose.dev.yml`, `infra/supabase/config.toml`,
`scripts/bootstrap_local.sh`, `scripts/dev_processes.sh`, `docs/local_setup.md`.
