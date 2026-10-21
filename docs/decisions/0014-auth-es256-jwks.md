# 0014 - Supabase auth with ES256 JWTs verified via JWKS

- **Status:** Accepted
- **Date:** 2025-12 (rebrand + auth)
- **Area:** auth, security

## Context
The Next.js app authenticates users with Supabase; the Python API has to
trust those users without its own login.

## Options considered
| Option | Trade-off | Verdict |
|---|---|---|
| Share Supabase's legacy HS256 JWT secret with the API | Simple, but a shared symmetric secret: anything that can verify can also mint tokens | Rejected |
| **Asymmetric ES256 signing keys; the API verifies against the project's JWKS endpoint** | No shared secret; key rotation without redeploying the API; standard | **Chosen** |

## Decision
`python/security.py`: `PyJWKClient(SUPABASE_JWKS_URL)` (cached), `jwt.decode`
with `algorithms=["ES256"]` and `audience="authenticated"`, as a FastAPI
dependency (`verify_token`) on every user route. Ownership is then checked
per resource (`ExamSession.userId`, the `UPLOADED` edge for documents).

## Consequences
- The local stack has to sign with ES256 too: `scripts/gen_supabase_signing_key.py`
  writes the key that `infra/supabase/config.toml` points at.
- Follow-ups (review A10): add an `iss` check, map JWKS fetch failures to
  503 instead of 401, and replace the hand-rolled `/chat/*` middleware with
  the same dependency.

## Evidence
`python/security.py`, `infra/supabase/config.toml`,
`scripts/gen_supabase_signing_key.py`, `docs/code_review/A10_credits_security_celery.md`.
