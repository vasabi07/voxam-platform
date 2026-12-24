# 0001 - Two products on one codebase; product is a column, not a database

- **Status:** Accepted
- **Date:** 2026-05-12
- **Area:** data, payments, routing

## Context
VOXAM grew a second product. **CLAT** (law entrance prep: a ₹4,999 term
pass, curated content, voice exam plus mocks) sits beside **Workspace**
(upload your own notes; stacking credit packs at ₹399/699/1,299). They need
independent quotas, plans, prices and navigation, but share identity, the
voice exam runner, correction, the mastery graph and Razorpay. Quotas
lived as six columns on `User`, which can't express two products.

## Options considered
| Option | Trade-off | Verdict |
|---|---|---|
| Separate apps / databases per product | Clean isolation, but duplicate auth, runner, correction, payments | Rejected: most of the system is shared |
| Add CLAT columns next to the Workspace ones on `User` | Smallest change | Rejected: doesn't scale past two products; quotas and identity stay mixed |
| **`Plan` + `Entitlement(userId, product)`; a `product` enum on `ExamSession` and `Transaction`** | One schema, rows per product; routes split by prefix | **Chosen** |

## Decision
Two operating rules:
1. **Product is a column, not a database.** Every place the product
   matters (`Plan`, `Entitlement`, `Transaction`, `ExamSession`) carries a
   `product` enum. No second table, schema or Razorpay account.
2. **Product is a route prefix, not a route group.** `/clat/*` and
   `/workspace/*`; the shared exam runner is top-level `/exam/[sessionId]`
   and themes itself from `ExamSession.product`.

`User` became identity-only (quota columns dropped). `credits.py` takes a
`product` argument; voice sessions meter the entitlement named by
`ExamSession.product`.

## Consequences
- A third product is a new enum value plus plan rows.
- Every metering call site must pass the right product. A missed one
  silently bills WORKSPACE (the default). This is exactly the class of bug
  that broke voice start from May to October (`main()` rejected
  `product=`; fixed in `8a18f16`, with a regression test).

## Evidence
`docs/clat_workspace_architecture.md` (the split-vs-merged table),
`docs/clat_workspace_migration_log.md`, `nextjs/prisma/schema.prisma`,
`python/credits.py`, `tests/test_agent_entrypoints.py`.
