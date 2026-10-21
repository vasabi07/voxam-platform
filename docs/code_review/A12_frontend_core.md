# A12 - Next.js core screens (functional review)

Reviewed 2026-10-21: landing (`app/page.tsx`), CLAT shell and home,
mock start and runner, voice exam room (`app/exam/page.tsx`), results,
login. The visual design is covered separately in D4. Fixed today: results
title and section labels for mocks, the marks display, FAILED-report
handling, and a JSX lint error on the mock page. Vitest is 229/229.

| # | Tag | Where | Issue | Suggested fix |
|---|---|---|---|---|
| 1 | bug | `app/login/page.tsx:118` | After password sign-in, anyone not on `clat.voxam.in` goes to `/coming-soon`. Locally (and on any other host) a signed-in user lands on a dead end. | Route by the `next` param or the user's entitlements, not the hostname. |
| 2 | bug | `app/login/page.tsx` vs `app/auth/callback/route.ts:77` | Only the OAuth callback upserts the `User` row and the trial entitlement. A password sign-up has no `User` row (and no trial grant) until a payment creates one. `ExamSession.userId` and `Entitlement.userId` are foreign keys to `User`, so starting an exam fails for these users. The local bootstrap creates the demo user's row directly, so this won't show in the demo, but any new sign-up hits it. | Do the upsert in a shared `ensureUser()` called from middleware or the first authed layout. |
| 3 | bug | `results/page.tsx:219` | "above median / at median / needs work" from fixed thresholds (70/50). There is no cohort data behind "median". | Remove, or compute it from real attempts once there are any. |
| 4 | risk | `lib/supabase/proxy.ts:60`, `app/clat/lawyer-review*` | The lawyer-review pages are public and render curated passages **with answers** from `nextjs/data/`. Fine for the beta, but it leaks the whole answer key of the mock pool. | Gate behind auth plus an allowlist, or remove now that the review is done. |
| 5 | bug | `app/auth/callback/route.ts:9,95` | The welcome-email fallback domain is `voxam.app` while the product lives on `voxam.in`. | One `APP_URL` from env, no fallback. |
| 6 | bug | `app/page.tsx:1360` | Workspace pricing buttons on the homepage go to `/clat/pre-exam`. | Link to `/workspace/pricing`. |
| 7 | bug | `app/page.tsx:1509` | `/privacy` is linked but has no page. | Add it, or remove the link. |
| 8 | gap | CLAT nav (`app/clat/(app)/layout.tsx`) | No history or progress page: a student can't see past mocks or reports except through the URL they were redirected to. This is also where D1's memory panel lives. | `/clat/progress`: past sessions, reports, the memory panel. |
| 9 | risk | `results/page.tsx:526-560` | Polling: 48 × 5 s (4 minutes) with no backoff and no use of the Celery progress the backend already writes (`task:{id}` hash). | Poll a small status endpoint (`correctionStatus` + progress %) with backoff; show real progress. |
| 10 | risk | `app/globals.css:13-20` | Clash Display is hotlinked from a personal GitHub repo through jsDelivr (`nicotordev/fonts`). That's an availability and licensing risk, and it bypasses `next/font`. | Self-host (Fontshare licence) through `next/font/local`, or drop it (D4). |
| 11 | smell | `results/page.tsx` | One 753-line file holds both the CLAT and Workspace results UIs with different design systems. | Split per product; share data hooks. |
| 12 | smell | `app/page.tsx` | 1,660-line landing page with inline style objects and 21 hard-coded hex colours. | Sections as components on shared tokens (D4). |
| 13 | test gap | `tests/security/*.test.ts` | The payment "route" tests exercise MSW handlers, not the real route handlers. They pass when the route is broken. | Import the route handler and call it with mocked Prisma/Razorpay, as `tests/api/payment.test.ts` partly does. |
| 14 | fixed | `eslint.config.mjs` | ESLint on the whole project linted `.next/` build output (546 errors). Ignores added on this branch; `eslint .` is now clean. | Done. |
| 15 | bug | `trial copy`, `page.tsx:1274` | The homepage says the trial is "10 chat msgs · 1 doc · 20 pp"; the seed grants 100 chat messages and 3 pages (`prisma/seed.ts:76-87`). | One source of truth: render plan limits from the `Plan` table. |

## Priority
**1** and **2** block a clean local demo login. **3** and **15** are claims
without code behind them. **8** is needed for the brain demo.
