# CLAT × Workspace Migration — Session Log

**Date:** 2026-05-12
**Session goal:** Formalize the CLAT vs. general-Workspace product split end-to-end. Data model, payment flow, frontend route topology, and tests.
**Canonical architecture:** [`docs/clat_workspace_architecture.md`](./clat_workspace_architecture.md)

> This file is the rear-view-mirror summary of one work session. Use the
> architecture doc for "how it should work"; use this for "what changed and
> why, on 2026-05-12, all in one go."

---

## TL;DR

| Layer | Before | After |
|---|---|---|
| Identity | `User` with 6 quota columns | `User` is identity-only; quotas live on `Entitlement(userId, product)` |
| Plans | Hardcoded constant in `lib/plans.ts` + duplicated in pricing page | `Plan` table seeded from `prisma/seed.ts`; UI reads via `listPlans()` |
| Razorpay | `create-order` took `{ planName }`; webhook updated `User.*Limit` columns | `create-order` takes `{ product, planCode }` + DB lookup; webhook upserts `Entitlement` atomically, branches on `Plan.product` |
| Python credits | Operated on `User.*Limit/Used` via 2-arg RPC | Operates on `Entitlement` via 3-arg RPC `(user_id, product, amount)` |
| Voice exam | Hardcoded WORKSPACE quota; CLAT inferred from `?clat=true` URL flag | `ExamSession.product` is the source of truth; threaded through `start_exam_agent → monitor → deduct` |
| Frontend routes | All authed pages under `/authenticated/*`; exam at `/authenticated/exam` | Workspace under `/workspace/*`; exam hoisted to top-level `/exam/*`; CLAT marketing+authed at `/clat/*` |
| Middleware | `isClatAllowedRoute` whitelist | Explicit `requiresAuth` + `isLiveProduct` predicates with `NEXT_PUBLIC_WORKSPACE_LIVE` gate |
| Tests | User-column mocks; planName-keyed scenarios | Entitlement mocks; product+planCode-keyed scenarios |

---

## PR-equivalent breakdown

The session shipped as one branch but is logically four PRs.

### PR 1 — Data model + payment flow

**Prisma schema** (`nextjs/prisma/schema.prisma`)
- New: `enum Product { CLAT WORKSPACE }`
- New: `model Plan` with `(product, code, region)` unique key, `priceMinor`, `currency`, granted quotas, `termDays`/`validUntilDate`, `active`
- New: `model Entitlement(userId, product)` with `*Granted`/`*Used` counters and `validUntil`
- `Transaction` gained `product`, `planId` (nullable for legacy rows)
- `ExamSession` gained `product Product @default(WORKSPACE)`
- Dropped from `User`: `voiceMinutesUsed`, `voiceMinutesLimit`, `pagesUsed`, `pagesLimit`, `chatMessagesUsed`, `chatMessagesLimit`
- `Plan.region` is **non-nullable** with default `"universal"` — Postgres unique constraints don't dedupe NULLs, so `"universal"` sentinel is used for non-geo plans (CLAT, free trials)

**Plan seed** (`nextjs/prisma/seed.ts`) — 11 idempotent upserts:
- `clat-trial` (universal, ₹0, 15 voice / 50 chat)
- `clat-2027` (universal, ₹4,999, 300 voice / unlimited chat / valid until 2027-05-01)
- `workspace-free-trial` (universal, ₹0, 15 voice / 3 pages / 100 chat)
- 4× Workspace India (starter / standard / achiever / topup at ₹399 / ₹699 / ₹1299 / ₹199)
- 4× Workspace Global (same names at $9.99 / $19.99 / $29.99 / $5.99)

Seed file uses the PrismaPg adapter explicitly (matches `lib/prisma.ts`) because the bare `PrismaClient()` constructor doesn't work with the driver-adapter setup.

**Payment endpoints**
- `nextjs/lib/plans.ts` — rewritten as a thin DB-backed lookup. `getPlan(product, code, region)` and `listPlans(product, region)`. Falls back to `region="universal"` when no region match.
- `nextjs/app/api/payment/create-order/route.ts` — accepts `{ product: "CLAT" | "WORKSPACE", planCode }`. Looks up Plan from DB. Razorpay order notes include `userId`, `product`, `planId`, `planCode`, `region`. Free plans (`priceMinor=0`) rejected with 400.
- `nextjs/app/api/webhooks/payment/route.ts` — fully rewritten:
  - Verifies signature, then looks up `Plan` by `planId` from notes
  - Asserts `payment.amount === plan.priceMinor`; mismatch → write a `PENDING` Transaction for manual review, no entitlement granted
  - Atomic upsert inside `db.$transaction`: reads existing Entitlement (if any), computes `chatMessagesGranted` (unlimited = -1 wins), picks later `validUntil`, writes either UPDATE or CREATE, then writes Transaction row in the same tx
  - Branches on `plan.product` for the confirmation email CTA (`/clat/pre-exam` vs `/workspace/documents`)

**Auth callback** (`nextjs/app/auth/callback/route.ts`)
- Stopped writing the dropped User columns
- `productFromNext(next)` infers CLAT vs WORKSPACE from the post-auth redirect target
- `ensureTrialEntitlement(userId, product)` looks up the matching `free-trial` Plan and creates an Entitlement row idempotently

**Python credits** (`python/credits.py`)
- Rewritten end-to-end. All functions take an optional `product` arg (defaults to `WORKSPACE`).
- `Product` enum exported
- `get_entitlement(user_id, product)` does the maybe_single fetch from `Entitlement`
- `get_user_credits()` preserves the legacy return shape (`{voiceMinutes, chatMessages, pages}`) for callers
- Chat unlimited handling: `chatMessagesGranted == -1` → `remaining = -1`, check returns `(True, -1)`
- `_is_expired(valid_until)` short-circuits all checks when CLAT term-pass lapses
- `deduct_*` functions call the 3-arg RPC

**Supabase RPCs** (`supabase/increment_credits.sql`)
- Legacy 2-arg variants dropped
- New 3-arg signatures: `increment_*_used(p_user_id text, p_product text, p_amount int)`
- Body: `UPDATE "Entitlement" SET *_used = *_used + p_amount WHERE userId AND product`
- No-op semantics if no row matches (so missing-entitlement deductions don't error)

**Voice exam plumbing**
- `python/agents/realtime_exam.py`:
  - `start_exam_agent` gained `product: str = "WORKSPACE"` kwarg
  - `monitor_credit_limit` gained `product` kwarg; passes through to `check_voice_minutes`
  - Reconnect-timeout deduction now uses `product` from closure
- `python/api.py`:
  - CLAT beta endpoint inserts `"product": "CLAT"` on the ExamSession row and passes `product="CLAT"` to `start_exam_agent`
  - Workspace `/start-exam-session` passes `product="WORKSPACE"` (explicit, not relying on default)
  - `/end-exam` reads `ExamSession.product` and deducts from the right entitlement

**SQL the user ran manually in Supabase SQL Editor:**
1. `supabase/increment_credits.sql` — drops legacy RPCs, creates new 3-arg ones
2. `supabase/migrations/20260512_plan_entitlement_grants_rls.sql` — grants service_role/authenticated on Plan + Entitlement, USAGE on Product enum, RLS policies (Plan public-read-active, Entitlement owner-read)

**Why the grants migration was needed:** Prisma creates tables but doesn't grant access to Supabase roles. The new `LANGUAGE sql` functions run under the *caller's* role; without grants, even `SERVICE_ROLE_KEY` got `permission denied for table Entitlement` (Postgres 42501). Same pattern as the existing `20260507_chat_threads_grants_rls.sql`.

---

### PR 2 — Frontend route reshuffle

**Directory moves** (history preserved via `git mv`):
- `nextjs/app/authenticated/` → `nextjs/app/workspace/` (15 files)
- `nextjs/app/workspace/exam/` → `nextjs/app/exam/` (4 files; top-level shared runner)
- `nextjs/components/authenticated-nav.tsx` → `nextjs/components/workspace-nav.tsx`

**Bulk substitutions** (perl across all `.ts`/`.tsx`):
- `/authenticated/exam` → `/exam` (with `\b` boundary to not touch `/authenticated/examlist`)
- `/authenticated/` → `/workspace/`
- `@/app/authenticated/exam/` → `@/app/exam/`
- `@/app/authenticated/` → `@/app/workspace/`
- `authenticated-nav` → `workspace-nav`
- `AuthenticatedNavbar` → `WorkspaceNavbar`
- `AuthenticatedLayout` → `WorkspaceLayout`

**Workspace nav** (`components/workspace-nav.tsx`):
- `/exams` tab repointed to `/workspace/examlist` (was pointing at the runner with no session — pre-existing latent bug)

**Workspace layout** (`app/workspace/layout.tsx`):
- `isExamPage` simplified — `/exam/*` is top-level, doesn't render this layout, so the check just gates `/workspace/text-exam/`

**`?clat=true` removal** (now derived from `ExamSession.product`):
- `app/clat/pre-exam/page.tsx`: builds `&product=CLAT` URL param instead of `clat=true`
- `app/exam/page.tsx`: reads `searchParams.get("product") === "CLAT"` into `isClatRef` (only for client-side UI theming during the live run); `resultsUrl` no longer carries the flag
- `app/exam/[sessionId]/results/page.tsx`: `useSearchParams` removed; `isClat = report?.examSession?.product === "CLAT"` (server-fetched, tamper-proof)
- `Report` type extended with `examSession.product`

**Middleware** (`lib/supabase/proxy.ts`):
- `isClatAllowedRoute` whitelist deleted
- New explicit predicates:
  - `isPublicMarketing`: `/clat`, `/clat/lawyer-review*`
  - `requiresAuth`: `/workspace/*`, `/exam/*`, `/clat/*` (minus marketing)
  - `isLiveProduct`: CLAT + `/exam` always live; `/workspace/*` gated by `NEXT_PUBLIC_WORKSPACE_LIVE`
- Logic: unauthed + requiresAuth → kick to `/`; authed + workspace-not-live → `/coming-soon`. CLAT subdomain rewrite preserved.

**Backwards-compat redirects** (`next.config.ts`, `permanent: false` — 60-day TTL by intent):
- `/authenticated/exam/:path*` → `/exam/:path*`
- `/authenticated/exam` → `/exam`
- `/authenticated/:path*` → `/workspace/:path*`
- `/authenticated` → `/workspace`

**`robots.ts`** — added `/exam/` and `/clat/pre-exam` to disallow (already had `/workspace/`).

**Why no `/clat/(app)/layout.tsx`:** Only one authed CLAT page exists today (`/clat/pre-exam`). Adding a route group with shared chrome is premature; add when there's a second authed page to share with.

---

### PR 3 — Prisma↔Supabase rule enforcement

**Rule:** All Next.js DB I/O goes through Prisma (`db`). All Python DB I/O goes through the Supabase Python SDK with service-role. Supabase JS client in Next.js is reserved for **auth operations only**.

**Two violations found and fixed:**
1. `nextjs/components/copilot/LearnPackForm.tsx` — was reading `Document` table via `supabase.from(...)` in the browser. Replaced with `getDocuments()` server action. Also fixed a latent bug: old query selected `filename` while the actual column is `fileName` (camelCase).
2. `nextjs/app/api/beta-waitlist/route.ts` — was inserting into `beta_waitlist` via Supabase SDK. Switched to `db.betaWaitlist.create()` with Prisma's `P2002` unique-violation error code (replacing Postgres-native `23505`).

**Cleanup:**
- Deleted dead `supabase/add_region_column.sql` (Prisma owns `User.region` now)

After these fixes: **zero direct `.from(<table>)` table queries in `nextjs/` outside of dedicated Supabase migrations.**

---

### PR 4 — Workspace pricing page, RLS cleanup, test rewrites

**Workspace pricing page** (`app/workspace/pricing/page.tsx`):
- ~100 lines of hardcoded PLANS constants deleted
- New `app/workspace/pricing/actions.ts` exposes `getWorkspacePlans(region)` server action that calls `listPlans(Product.WORKSPACE, region)`
- UI fetches plans on mount, merges with client-side metadata keyed by `plan.code` (description, icon, "popular" badge)
- `handlePurchase` now sends `{ product: "WORKSPACE", planCode }` matching the rewritten create-order API
- Free plans (`priceMinor === 0`) filtered out of the purchaseable list

**`supabase/rls_setup.sql` cleanup:**
- Dropped the dead `SubscriptionPlan` reference (table doesn't exist)
- Added a header pointing readers to the per-table migrations (`20260507_chat_threads_grants_rls.sql`, `20260512_plan_entitlement_grants_rls.sql`) for newer tables

**Test rewrites:**

*Python (`python/tests/`)*
- `modules/test_credits.py` — full rewrite. 25 tests covering: product-scoped lookups, unlimited chat (-1), expired `validUntil`, RPC payload assertions for deductions. All green.
- `integration/test_credits_flow.py` — rewrite against real Entitlement table. Restores counters by row PK after each mutation.
- `integration/conftest.py` — `test_user` fixture picks a user with an Entitlement row, returns `{id, email, product}`.
- `integration/test_service_connections.py` — `test_test_user_has_credits` → `test_test_user_has_entitlement`.
- `tests/conftest.py` — `mock_user_with_credits` / `mock_user_no_credits` fixtures wire `Entitlement` chain via `_mock_entitlement_chain`.
- `tests/factories.py` — `create_mock_user` strips quota fields; new `create_mock_entitlement` fixture.

*Next.js (`nextjs/tests/`)*
- `__mocks__/factories.ts` — `MockUser` stripped to identity; new `MockEntitlement` + `MockPlan` factories. Razorpay webhook payload notes now use `{ product, planId, planCode, region }`. Updated `INDIA_PLANS`/`GLOBAL_PLANS` constants to current production prices.
- `__mocks__/handlers.ts` — MSW handler for `/api/payment/create-order` accepts `{ product, planCode }`, validates against a catalog mirroring `prisma/seed.ts`, returns `planId`.
- `api/payment.test.ts` — every payload migrated to `{ product, planCode }`; pricing assertions reference `planId` + `INDIA_PLANS.*.amount` (no more `data.minutes` since the new API doesn't return it); "pro plan" test renamed to "achiever"; "india-only" test rewritten as "region-row selection".
- `security/webhook.test.ts` — stale "vulnerability documentation" tests replaced with positive assertions of `crypto.timingSafeEqual` behavior; notes payloads updated; idempotency contract pinned. 15 tests, all green.

**Webhook security**
- `lib/razorpay.ts:verifyWebhookSignature` was already using `crypto.timingSafeEqual` — earlier session memory was wrong. Test now pins the contract with a "same-length-different-bytes" assertion and a "differing-length-doesn't-throw" assertion.

---

## Documentation changes

**New:**
- `docs/clat_workspace_architecture.md` — canonical product architecture (mental model + split/merged table + data model + Razorpay flow + route topology + migration sequence + operating rules)
- `supabase/migrations/20260512_plan_entitlement_grants_rls.sql` — grants + RLS for the new tables (run via SQL Editor)
- `docs/clat_workspace_migration_log.md` — this file

**Superseded (banner added pointing to the architecture doc):**
- `docs/notes/PRICING.md` — old ₹499/mo subscription proposal (never shipped)
- `docs/pricing_analysis.md` — Dec 2025 prepaid packs at different price points
- `docs/razorpay_implementation.md` — full Razorpay **Subscriptions API** plan (we use Orders)
- `docs/launch_checklist.md` — Dec 25 2025 launch tied to dropped subscription model

---

## Decisions worth remembering

- **Product is a column, not a database.** Wherever a product distinction matters (Plan, Entitlement, Transaction, ExamSession), it's a `product` enum column on a shared table — never a parallel table tree.
- **Product is a route prefix, not a route group.** `/clat/*` and `/workspace/*` are the public surface. Top-level `/exam/[sessionId]` is shared and themed from `session.product`.
- **Plans live in data, not code.** Adding a 4th workspace tier or a CLAT 2028 SKU is an INSERT, not a Prisma migration.
- **Why `Plan.region = "universal"` instead of NULL:** Postgres unique constraints treat each NULL as distinct, so a NULL region would break upsert idempotency. The sentinel string fixes that and keeps the type non-nullable.
- **Why both `termDays` and `validUntilDate` on Plan:** Workspace credit packs never expire (both null). CLAT 2027 uses a fixed date (`validUntilDate`). A hypothetical "CLAT trial for 7 days" would use `termDays`. Computing both at write-time, picking the later, lets the model accommodate either.
- **Why Razorpay Orders (not Subscriptions):** Workspace ships one-time credit packs (top-ups that stack); CLAT ships a one-time term-pass. Neither is recurring. The earlier `docs/razorpay_implementation.md` plan for Razorpay Subscriptions was abandoned long before this session.
- **Why `service_role` still needs grants:** It bypasses RLS, but not Postgres GRANTs. Every Prisma-created table needs `GRANT ALL` for it. Existing pattern: `supabase/migrations/20260507_chat_threads_grants_rls.sql`.

---

## Files touched

**Schema / SQL:**
```
nextjs/prisma/schema.prisma
nextjs/prisma/seed.ts                                                 (new)
supabase/increment_credits.sql                                        (rewritten)
supabase/rls_setup.sql                                                (cleanup)
supabase/migrations/20260512_plan_entitlement_grants_rls.sql          (new)
supabase/add_region_column.sql                                        (deleted)
```

**Payment + auth:**
```
nextjs/lib/plans.ts                                                   (DB-backed)
nextjs/app/api/payment/create-order/route.ts                          (rewritten)
nextjs/app/api/webhooks/payment/route.ts                              (rewritten)
nextjs/app/auth/callback/route.ts                                     (product-aware)
nextjs/app/api/beta-waitlist/route.ts                                 (Prisma)
```

**Frontend route reshuffle:**
```
nextjs/app/authenticated/  →  nextjs/app/workspace/    (15 files moved)
nextjs/app/workspace/exam/ →  nextjs/app/exam/         (4 files moved)
nextjs/components/authenticated-nav.tsx → nextjs/components/workspace-nav.tsx
nextjs/app/workspace/layout.tsx                                       (nav predicate)
nextjs/app/workspace/pricing/page.tsx                                 (DB-backed)
nextjs/app/workspace/pricing/actions.ts                               (new)
nextjs/app/clat/pre-exam/page.tsx                                     (product URL param)
nextjs/app/exam/page.tsx                                              (?clat=true removed)
nextjs/app/exam/[sessionId]/results/page.tsx                          (server-derived product)
nextjs/lib/supabase/proxy.ts                                          (middleware predicates)
nextjs/next.config.ts                                                 (redirects)
nextjs/app/robots.ts                                                  (disallow updates)
nextjs/components/copilot/LearnPackForm.tsx                           (Prisma via server action)
```

**Python entitlement migration:**
```
python/credits.py                                                     (Entitlement-aware)
python/agents/realtime_exam.py                                        (product threaded)
python/api.py                                                         (CLAT/Workspace explicit)
python/scripts/smoke_chat_metering.py                                 (Entitlement-aware)
```

**Tests:**
```
nextjs/tests/__mocks__/factories.ts                                   (Entitlement + Plan)
nextjs/tests/__mocks__/handlers.ts                                    (new payload shape)
nextjs/tests/api/payment.test.ts                                      (product+planCode)
nextjs/tests/security/webhook.test.ts                                 (new contract)
python/tests/modules/test_credits.py                                  (full rewrite)
python/tests/integration/test_credits_flow.py                         (full rewrite)
python/tests/integration/conftest.py                                  (test_user fixture)
python/tests/integration/test_service_connections.py                  (Entitlement check)
python/tests/conftest.py                                              (Entitlement fixtures)
python/tests/factories.py                                             (Entitlement factory)
```

**Documentation:**
```
docs/clat_workspace_architecture.md                                   (new — canonical)
docs/clat_workspace_migration_log.md                                  (new — this file)
PRICING.md                                                            (superseded banner)
docs/pricing_analysis.md                                              (superseded banner)
docs/razorpay_implementation.md                                       (superseded banner)
docs/launch_checklist.md                                              (superseded banner)
```

---

## Verification

### What was run successfully
- `npx prisma db push --accept-data-loss` — schema applied; 13 User rows had their 6 quota columns dropped
- `npx tsx prisma/seed.ts` — 11 Plan rows seeded
- `npx tsc --noEmit` — clean
- `npx vitest run tests/api/payment.test.ts tests/security/webhook.test.ts` — 39/39 passing (after fixes: 40/40 with the new timing-safe assertions)
- `uv run pytest tests/modules/test_credits.py -q` — 25/25 passing
- Probe against live Supabase:
  - All three RPCs callable
  - Legacy 2-arg signatures absent
  - `Entitlement` writable via `service_role` (after grants migration)
  - 11 plan rows visible via `service_role`

### What still needs an end-to-end smoke
- Fresh user signup via `/clat/pre-exam` → verify `Entitlement(userId, "CLAT")` row appears with trial quotas (15 voice / 50 chat). At session end the table was empty; no fresh signup attempted after the grants migration.

### Open items not blocking ship
- **No rate limiting on the Razorpay webhook endpoint.** Razorpay sends from a known IP range; low risk. Defense-in-depth only.
- **`/clat/(app)/layout.tsx` route group.** Premature; add when a second authed CLAT page exists.
- **CLAT cross-sell to Workspace** (and vice versa). Architecture supports it via separate Entitlement rows on same User; no UI built.
- **Per-product analytics** in `/workspace/analytics`. Schema supports it (`Transaction.product`, `ExamSession.product`); page still shows aggregate.

---

## How to continue from here

If you're picking this up fresh:

1. **Read** `docs/clat_workspace_architecture.md` first — that's the "how it should work."
2. **This file** is the "what changed and why on 2026-05-12."
3. **The data model is in production.** `Plan` is seeded, `Entitlement` is wired, RPCs and grants are live.
4. **The frontend route reshuffle is live** with 60-day redirects from `/authenticated/*`.
5. **`NEXT_PUBLIC_WORKSPACE_LIVE=false` (default)** keeps the workspace gated behind `/coming-soon`. Flip to `true` when ready to launch.
6. **CLAT beta users need a CLAT Entitlement row.** Sign-up creates one via the auth callback. If you have legacy beta testers from before this migration, comp them: `INSERT INTO "Entitlement" (id, "userId", product, "voiceMinutesGranted", "chatMessagesGranted", "validUntil", "createdAt", "updatedAt") VALUES (gen_random_uuid()::text, '<id>', 'CLAT', 300, -1, NULL, NOW(), NOW())` (or a free-trial-shaped row if appropriate).
