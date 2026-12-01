# CLAT × Workspace Product Architecture

**Status:** Canonical plan as of 2026-05-12. Supersedes `docs/notes/PRICING.md`,
`docs/pricing_analysis.md`, `docs/razorpay_implementation.md`,
`docs/launch_checklist.md`.

VOXAM ships two products on one platform:

- **CLAT** — voice exam prep for the CLAT 2026/2027 syllabus. Curated KB only.
  No user ingestion, no doc-chat. 1 paid SKU (₹4,999 one-time, valid until
  CLAT 2027) + free trial. Beta in production today on `clat.voxam.in`.
- **Workspace** — general voice exam product on user-uploaded study material.
  Ingestion + doc-chat + voice exams. 4 credit-pack SKUs (₹399/699/1299 + top-up,
  geo-priced) + free tier. Not in production yet.

Both products share identity, infra, and the voice exam runtime. They split
at the entitlement layer and above.

---

## Mental model

```
                     ┌──────────────────────────────┐
                     │    SHARED IDENTITY LAYER     │
                     │    Supabase Auth · User      │
                     └──────────────┬───────────────┘
                                    │
                ┌───────────────────┴───────────────────┐
                │     PER-PRODUCT ENTITLEMENT LAYER     │
                │     Entitlement(userId, product)      │
                │     Plan (rows per product)           │
                └───────────────────┬───────────────────┘
                                    │
            ┌───────────────────────┴───────────────────────┐
            │                                               │
     ┌──────▼────────────┐                       ┌──────────▼─────────┐
     │  CLAT Product     │                       │  Workspace Product │
     │                   │                       │                    │
     │  /clat/*          │                       │  /workspace/*      │
     │  CLAT layout/nav  │                       │  Workspace layout  │
     │  Curated KB only  │                       │  User uploads      │
     │  No ingestion     │                       │  Doc chat          │
     │  No doc-chat      │                       │  Doc-based exams   │
     │  1 SKU ₹4,999     │                       │  4 credit packs    │
     │  Term-pass        │                       │  Stacking credits  │
     └──────┬────────────┘                       └──────────┬─────────┘
            │                                               │
            │      ┌─────────────────────────────────┐      │
            └─────►│   SHARED VOICE EXAM RUNNER      │◄─────┘
                   │   /exam/[sessionId]             │
                   │   themed by session.product     │
                   │   LiveKit · LangGraph · Redis   │
                   │   STT/TTS · correction agent    │
                   └─────────────────┬───────────────┘
                                     │
            ┌────────────────────────┴───────────────────────┐
            │            SHARED PLATFORM INFRA                │
            │  Postgres · Neo4j · Redis · R2 · LiveKit        │
            │  Razorpay Orders + single webhook handler       │
            │  Transaction ledger (product column attributes) │
            └─────────────────────────────────────────────────┘
```

---

## Split vs merged

| Layer | CLAT | Workspace | Merged? |
|---|---|---|---|
| **Auth / Identity** | Supabase | Supabase | **Merged** — one `User` row, one cookie scope (`.voxam.in`) |
| **Routes** | `/clat/*`, `clat.voxam.in` | `/workspace/*` (renamed from `/authenticated/*`) | Split |
| **Layout / Nav** | CLAT shell (exam, analytics, GK feed) | Workspace shell (chat, docs, examlist, learn, settings) | Split |
| **Entitlement** | `Entitlement(user, CLAT)` — term-pass with `validUntil` | `Entitlement(user, WORKSPACE)` — stacking credit pack, no expiry | Split rows, **shared schema** |
| **Plan SKUs** | 1 paid + 1 trial | 4 paid + 1 trial, geo-priced (INR/USD) | Split rows in `Plan`, **shared table** |
| **Razorpay** | Orders API | Orders API | **Merged** — same `create-order` + same `payment.captured` webhook, branches on `Plan.product` |
| **Transaction ledger** | `Transaction.product = CLAT` | `Transaction.product = WORKSPACE` | **Merged table**, attributed by column |
| **Content source** | Neo4j `system_document=true` (CLAT-LR + CLAT-GK) | Neo4j user-uploaded docs | **Merged Neo4j**, subgraph-isolated by label/edge |
| **Ingestion pipeline** | N/A (curated, no uploads) | `ingest_document_fast()` | CLAT doesn't use it |
| **Doc Chat** | N/A | LangGraph chat agent over user docs | CLAT doesn't expose it |
| **Voice exam runner** | LiveKit + exam_agent | LiveKit + exam_agent | **Merged code, merged endpoints**, `ExamSession.product` themes UI |
| **Question paper gen** | `qp_agent` over system_documents | `qp_agent` over user docs | **Merged code**, content selector branches on `product` |
| **Correction / mastery** | `correction_agent` + mastery graph | Same | **Merged** |
| **Pricing page** | `/clat#pricing` (one SKU) | `/workspace/pricing` (4 packs) | Split UI, **shared `Plan` data source** |
| **Onboarding** | Sign up → CLAT trial Entitlement → `/clat/pre-exam` | Sign up → Workspace trial Entitlement → `/workspace/documents` | Split flow, **shared signup endpoint** with a `product` param |

---

## Two operating rules

1. **Product is a column, not a database.** Wherever a product distinction
   matters in data (`Plan`, `Entitlement`, `Transaction`, `ExamSession`), it's
   a `product` enum column. Never a second table, never a second schema, never
   a second Razorpay account.
2. **Product is a route prefix, not a route group.** `/clat/*` and
   `/workspace/*` are the public surface. Layouts, nav, onboarding live under
   those prefixes. The shared exam runner lives at top-level `/exam/[sessionId]`
   and reads `ExamSession.product` to theme itself.

---

## Data model

```prisma
enum Product { CLAT WORKSPACE }

model User {
  id        String   @id   // Supabase auth UID
  email     String   @unique
  name      String?
  avatarUrl String?
  region    String   @default("india")
  createdAt DateTime @default(now())
  updatedAt DateTime @updatedAt

  // identity only — no quota / limit columns

  entitlements   Entitlement[]
  documents      Document[]
  questionPapers QuestionPaper[]
  examSessions   ExamSession[]
  chatThreads    ChatThread[]
  transactions   Transaction[]
}

model Plan {
  id            String   @id            // "clat-2027", "workspace-starter-in", ...
  product       Product
  code          String                   // "clat-2027", "starter", "topup", "free-trial"
  displayName   String
  region        String?                  // "india" | "global" | null (universal)
  priceMinor    Int                      // paise (INR) or cents (USD)
  currency      String                   // "INR" | "USD"

  // entitlements granted by this plan
  voiceMinutes      Int  @default(0)
  pages             Int  @default(0)     // workspace only
  chatMessages      Int  @default(0)     // -1 = unlimited (CLAT)
  termDays          Int?                 // term-pass duration; null = no expiry
  validUntilDate    DateTime?            // alternative: hard date (CLAT 2027)

  active        Boolean  @default(true)

  transactions  Transaction[]
  @@unique([product, code, region])
}

model Entitlement {
  id        String   @id @default(uuid())
  userId    String
  user      User     @relation(fields: [userId], references: [id], onDelete: Cascade)
  product   Product

  // stacking quotas — purchases add to *Granted; usage adds to *Used
  voiceMinutesGranted  Int @default(0)
  voiceMinutesUsed     Int @default(0)
  pagesGranted         Int @default(0)
  pagesUsed            Int @default(0)
  chatMessagesGranted  Int @default(0)   // -1 = unlimited
  chatMessagesUsed     Int @default(0)

  // CLAT term-pass: 2027-05-01. Workspace credit-pack: null.
  validUntil           DateTime?

  createdAt  DateTime @default(now())
  updatedAt  DateTime @updatedAt

  @@unique([userId, product])
  @@index([userId])
}

model Transaction {
  id                String        @id @default(uuid())
  userId            String
  user              User          @relation(fields: [userId], references: [id], onDelete: Cascade)
  product           Product                       // attribute purchase
  planId            String?
  plan              Plan?         @relation(fields: [planId], references: [id])

  razorpayPaymentId String?       @unique
  razorpayOrderId   String?
  amount            Int                           // minor units
  currency          String
  status            TransactionStatus
  type              TransactionType
  metadata          Json?
  createdAt         DateTime      @default(now())

  @@index([userId])
  @@index([razorpayOrderId])
}

model ExamSession {
  // ...existing fields
  product   Product                                // CLAT | WORKSPACE — drives runner theming + entitlement check
}
```

**What is dropped from `User`:** `voiceMinutesUsed`, `voiceMinutesLimit`,
`pagesUsed`, `pagesLimit`, `chatMessagesUsed`, `chatMessagesLimit`. All quotas
live on `Entitlement` going forward.

---

## Razorpay flow (single path)

Same `create-order` + `payment.captured` webhook for both products.

```
User clicks "Buy" on /clat#pricing or /workspace/pricing
  → POST /api/payment/create-order { planCode, region }
  → look up Plan by (product, code, region)
  → razorpay.orders.create({ amount, currency, notes: {userId, planId, product} })
  → return orderId + keyId to client
  → client opens Razorpay Checkout
  → on success → Razorpay → webhook → payment.captured

handlePaymentCaptured(payload):
  plan = Plan.findUnique(planId from notes)
  assert payment.amount == plan.priceMinor
  upsertEntitlement(userId, plan.product, {
    voiceMinutesGranted += plan.voiceMinutes,
    pagesGranted        += plan.pages,
    chatMessagesGranted += plan.chatMessages,   // -1 wins (unlimited)
    validUntil = plan.validUntilDate ?? (plan.termDays ? now + termDays : null),
  })
  Transaction.create({ userId, product, planId, status: SUCCESS, ... })
```

Branch lives in business logic (`upsertEntitlement` consults `plan.product`).
No second Razorpay account, no second webhook route.

---

## Entitlement check (single helper)

Backend Python:

```python
def require_entitlement(
    user_id: str,
    product: Product,
    feature: Literal["voice", "pages", "chat"],
    cost: int = 1,
) -> None:
    ent = db.entitlement(user_id=user_id, product=product)
    if not ent:
        raise PaymentRequired()
    if ent.valid_until and ent.valid_until < now():
        raise EntitlementExpired()
    granted, used = ent.grant_used_for(feature)
    if granted == -1:
        return  # unlimited
    if used + cost > granted:
        raise QuotaExhausted()
    ent.deduct(feature, cost)
```

Every protected endpoint calls this with its product enum. No path-sniffing.

---

## Route topology

```
nextjs/app/
├── clat/                          # CLAT product (public + authed)
│   ├── page.tsx                   # public landing (unchanged URL, SEO preserved)
│   ├── layout.tsx                 # marketing metadata
│   ├── pre-exam/                  # auth gate
│   ├── (app)/                     # route group for authed CLAT pages
│   │   ├── layout.tsx             #   CLAT-branded shell
│   │   ├── analytics/             #   future
│   │   └── settings/
│   ├── beta/
│   └── lawyer-review*/
├── workspace/                     # renamed from /authenticated
│   ├── layout.tsx                 # workspace nav
│   ├── chat/  documents/  examlist/  learn/  analytics/  settings/  text-exam/
│   └── pricing/
├── exam/                          # SHARED runner
│   └── [sessionId]/
│       ├── page.tsx               # auto-themes from ExamSession.product
│       └── results/page.tsx       # back-target derived from session.product
└── coming-soon/
```

Subdomain split (`clat.voxam.in` already exists) stays in middleware as a
rewrite. Workspace will eventually live on `app.voxam.in` or stay on the
root `voxam.in`.

---

## Middleware rewrite (`nextjs/lib/supabase/proxy.ts`)

Replace the `isClatAllowedRoute` whitelist with explicit predicates:

```ts
const WORKSPACE_LIVE = process.env.NEXT_PUBLIC_WORKSPACE_LIVE === "true"

const isPublicMarketing = (p: string) =>
  p === "/" || p === "/clat" || p.startsWith("/clat/lawyer-review")

const requiresAuth = (p: string) =>
  p.startsWith("/workspace/") ||
  p.startsWith("/exam/") ||
  (p.startsWith("/clat/") && !isPublicMarketing(p))

const isLiveProduct = (p: string) =>
  p.startsWith("/clat/") ||
  p.startsWith("/exam/") ||
  (p.startsWith("/workspace/") && WORKSPACE_LIVE)
```

Unauthenticated + `requiresAuth(p)` → `/login?next=…`. Authenticated +
`!isLiveProduct(p)` → `/coming-soon`. Keep the `clat.voxam.in` subdomain
rewrite as-is.

---

## Migration sequence

No production data to preserve. Workspace has no real users; CLAT beta
testers don't have payment history (they were comped via manual voice-minute
bumps on the old `User.voiceMinutesLimit` column, which is being dropped).
Beta testers can be wiped or re-comped via fresh `Entitlement` rows.

1. **Prisma migration** in one diff:
   - Add `Product` enum
   - Add `Plan` table
   - Add `Entitlement` table
   - Add `product`, `planId` columns to `Transaction`
   - Add `product` column to `ExamSession`
   - Drop `voiceMinutesUsed/Limit`, `pagesUsed/Limit`, `chatMessagesUsed/Limit` from `User`
2. **Seed `Plan` rows**:
   - CLAT: `clat-2027` (₹4,999 / 300 voice min / unlimited chat / validUntilDate=2027-05-01), `clat-trial` (15 voice min)
   - Workspace: port `nextjs/lib/plans.ts` verbatim (4 plans × 2 regions = 8 rows) + `workspace-free-trial`
3. **Rewrite payment endpoints**:
   - `nextjs/app/api/payment/create-order/route.ts` — look up `Plan` from DB instead of inline `PLANS` constant; include `planId` and `product` in Razorpay notes
   - `nextjs/app/api/webhooks/payment/route.ts` — upsert `Entitlement` instead of updating `User.*Limit` columns; branch on `Plan.product`
4. **Update read sites**: chat, exam, ingestion limit checks — straight swap from `User.*Limit` → `Entitlement.*`
5. **Comp beta testers**: one-shot script creates `Entitlement(user, CLAT)` rows with whatever quota they need (`voiceMinutesGranted=300`, `chatMessagesGranted=-1`, `validUntil=null` for unlimited beta, or short windows for fresh trials)
6. **Frontend route reshuffle** (separate PR):
   - `mv nextjs/app/authenticated → nextjs/app/workspace`
   - `mv nextjs/app/authenticated/exam → nextjs/app/exam`
   - Update internal links and `AuthenticatedNavbar` → `WorkspaceNavbar`
   - Replace `?clat=true` query param reads with `examSession.product` from server
   - Replace 5 hardcoded `/clat` back-links in `exam/[sessionId]/results/page.tsx` with `product`-derived navigation
   - Add `nextjs/app/clat/(app)/layout.tsx` for CLAT-branded authed shell
   - Update middleware predicates (see above)
7. **Next.js `redirects()`** for `/authenticated/* → /workspace/*` and `/authenticated/exam* → /exam/*` (60 days).

---

## What this enables later

- **Add a 3rd product (`/jee`, `/neet`, …):** new enum value, new route prefix,
  new `Plan` rows. Zero infra changes.
- **Switch CLAT to recurring billing:** webhook handler grows; entitlement
  schema already has `validUntil` for windowed access.
- **Cross-sell:** logged-in CLAT user visiting `/workspace` gets a soft upsell;
  one click adds a `WORKSPACE` Entitlement on the same identity.
- **Per-product analytics:** `Transaction.product` and `ExamSession.product`
  attribute revenue and usage without join gymnastics.

---

## Files this supersedes

The following docs predate this plan and contradict it. They contain
historical pricing math worth keeping for reference, but the plans they
describe are not what we're building.

| File | Why superseded |
|---|---|
| `docs/notes/PRICING.md` | Proposes ₹499/month *subscription* tiers; we shipped one-time packs. |
| `docs/pricing_analysis.md` | Dec 2025 prepaid packs at different price points; no CLAT, no product split. |
| `docs/razorpay_implementation.md` | Full Razorpay **Subscriptions API** plan; we use Razorpay **Orders** (one-time). |
| `docs/launch_checklist.md` | Dec 25 2025 launch sequence tied to the dropped subscription model. |

Each of those files now starts with a `SUPERSEDED` banner pointing here.
