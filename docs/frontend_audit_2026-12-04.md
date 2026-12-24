# Front-end audit, 4 December 2026

Why this exists: everything tested on 4 December before this (deploy, chat latency, ingestion, the exam pipeline)
was tested from the backend. The first real use of voxam.in then hit front-end breaks the backend tests could not
see (Create Exam called `http://localhost:8000`). This audit went through every page of `nextjs/` for wiring
(backend URLs, environment variables, links) and for logic (does each button lead where a student expects).
Findings only; fixes are planned for one commit together with the chat and UI items.

Method: listed all 34 pages and 11 API routes; read every `process.env` use; matched every `href`, `router.push`,
`redirect` and `pathname =` target against the real routes; requested every public page on www.voxam.in; read the
buttons and URL handling of each workspace page. Not run in a browser; the flows were walked in code.

## A. Wiring: URLs and environment

| # | Finding | Effect | Fix |
|---|---|---|---|
| A1 | `NEXT_PUBLIC_APP_URL`, `RESEND_FROM_EMAIL`, `FEEDBACK_EMAIL` are not set on Vercel; the code falls back to `https://voxam.app` / `@voxam.app`. **voxam.app does not resolve.** (`auth/callback/route.ts:98,10`, `api/webhooks/payment/route.ts:180,8`, `api/feedback/route.ts:8-9`) | Welcome email and payment email buttons link to a dead domain; emails are sent from `@voxam.app`, which Resend rejects unless that domain is verified, and the sends are in try/catch, so new users may get no welcome email and feedback goes nowhere, silently | Set `NEXT_PUBLIC_APP_URL=https://www.voxam.in` and a verified sender on Vercel; change the code fallbacks to voxam.in; check the Resend dashboard for failed sends |
| A2 | Create Exam / Start Exam were hard-coded to `http://localhost:8000` | Exam creation failed on voxam.in ("Failed to fetch") | **Fixed** in 7cdb37b |
| A3 | Every other backend call uses `NEXT_PUBLIC_API_URL` with a localhost fallback for development | OK | none |
| A4 | `NEXT_PUBLIC_LIVEKIT_URL` is set on Vercel but no code reads it (the LiveKit URL comes from the backend) | Harmless | Remove from Vercel to avoid confusion |

## B. Dead links (target page does not exist)

| # | Link | Where | Effect |
|---|---|---|---|
| B1 | "Start Exam" after making a question paper in chat goes to `/exam/<qpId>` | `components/copilot/QPForm.tsx:61,162` (used by `Chat.tsx`) | 404. It also never creates an exam session or starts the voice agent, so the chat's create-exam flow dead-ends at its last click |
| B2 | Past-exam results arrow goes to `/exam/results/<id>` | `app/workspace/documents/[id]/page.tsx:490` | 404; the real page is `/exam/<id>/results` |
| B3 | Terms of Service and Privacy Policy on the login page | `app/login/page.tsx:398,402` | 404. The pages exist only in the uncommitted audit session (`unruffled-aryabhata-2f938a`) |
| B4 | `components/navbar.tsx` links to `/authenticated` (removed in May) | not imported anywhere | Dead file; delete |

## C. Flow logic

| # | Finding | What a student experiences | Direction |
|---|---|---|---|
| C1 | Document page "Learn Mode" opens `/workspace/learn?doc=<id>`; that page needs a live session (`room`, `token`, `url`) | Error: "Missing session parameters. Please start a new learning session from the chat." on every click | Start the learn flow for that document (the LearnPackForm path), or hide the button |
| C2 | Document page "Start Exam" goes to the general exam list (`/workspace/examlist?doc=`). 7cdb37b makes the list open the wizard with the document chosen, but the student still leaves the document they were on and passes a "select document" step | Feels wrong: from a document, "start an exam" should start an exam on *this* document | Create the exam from the document page itself (a dialog, or a route like `/workspace/documents/[id]/exam`), no document step |
| C3 | A document's ready question paper links to `/workspace/examlist?qp=<id>`; the list ignores `qp` | Clicking a ready paper shows an unrelated list | Start an exam from that paper, or show its sessions |
| C4 | Three entry points create exams, each differently: the exam list wizard (works), chat's QPForm (dead end, B1), the document page (detour, C2) | Inconsistent; two of three break | One shared create-and-start flow used by all three |
| C5 | Two different things are called "Learn": the Learn *mode* of an exam (Socratic, on a question paper, `/exam`) and a Learn *pack* (`/workspace/learn`, from chat) | Confusing; the document page's "Learn Mode" goes to the second, which then fails (C1) | Name and route them distinctly, or merge |
| C6 | After login students land on `/workspace`, a "Dashboard" page titled "Overview of your VoiceExam activity" (old product name), not in the nav; the logo goes to `/workspace/chat` | Lands on a page they can never navigate back to | Pick one home (chat or study) and make post-login, logo and nav agree |
| C7 | The exam list has no product filter and treats unfinished sessions as upcoming | CLAT beta exams from March appear under workspace "Upcoming" with "View Results"; the "Exam Title" column is empty | Filter `product = WORKSPACE`; show stale IN_PROGRESS sessions as past/abandoned; fill the title |
| C8 | Create Exam asks for duration and number of questions separately (to discuss, fix list item 17) | 15 min for 10 voice questions with probes is tight | Derive one from the other, or presets |

## D. Pages that should not be public

| # | Page | Finding |
|---|---|---|
| D1 | `/clat/lawyer-review`, `-english`, `-lr`, `-qt` | **Public (200, no login) and bundle the full CLAT question bank with correct answers** (`data/clat-legal/passages.json`: 80 passages, 400 questions, for legal alone) into the site's JavaScript. Internal review tools for the content lawyers; anyone can read or scrape the paid product's answers. Remove from production builds or put behind an admin check. The audit session deletes them |
| D2 | `/exam-preview`, `/results-preview` | Public design mock-ups. Harmless, but look unfinished to a visitor or interviewer. Remove or gate |

## E. Look and feel (from the live test, fix list)

Document page (`/workspace/documents/[id]`), the exam list, exam and results pages look like generic templates and
do not match the workspace's terminal style (fix list items 10, 16); PDF viewer should scroll (6); source chips
should jump to their page (7); hard-coded "haiku-4.5 · grounded · low latency" and "p50 = 312ms" labels (8).

## Not covered

- The CLAT flows (pre-exam, mock, daily) were checked for wiring only (all use `NEXT_PUBLIC_API_URL`), not walked.
- Payments (Razorpay order and webhook) were not exercised.
- Nothing here was clicked in a browser; a browser pass after the fixes is the real check.

## F. CLAT side (logged-in browser pass on voxam.in, 4 December, late)

Login: one page for both products, themed CLAT (amber) or workspace by the `next` target or host; one account
and one Postgres database, a separate Entitlement per product.

| # | Page | Finding |
|---|---|---|
| F1 | Daily GK feed | **Stale.** Only 24 Nov 2026 exists (11 nuggets): the daily 4 AM scrape needs `celery-beat` and the card renderer, which are not in the production Compose stack, so nothing has been scraped since deploy. The CLAT landing says it is "rebuilt every morning". Instagram posting also needs a new long-lived token |
| F2 | Daily GK viewer (`components/clat/GKStoryViewer.tsx`) | **Answers are not saved.** Quiz state lives in `useState`; a reload starts again at story 1 with every quiz unanswered (confirmed on voxam.in), and going back to an answered quiz clears it (`goPrev`). Wanted: an answered quiz shows read-only (the slides and the earlier answer), and the viewer resumes where the student stopped. Needs saved answers: localStorage (quick, one device) or a Postgres table (all devices, and a record for progress) |
| F3 | Daily GK viewer | Quiz card has a fixed height: at a 900 px tall window option D and the "Correct!" explanation sit below the fold inside the card |
| F4 | Daily GK entry | Only a "Daily GK" text link in the CLAT nav; no story-style icon/ring showing that today's stories are new or unread |
| F5 | GK content | First 24 Nov card: headline about the **2027** UP polls, key fact says "elections scheduled for February-March **2025**". Generator consistency check needed (same family as fix-list item 18) |
| F6 | `/clat/mock` | Title "CLAT 2026 — Full Mock Paper" (landing says CLAT 2027; em dash in copy). No list of past mocks or their scores on the CLAT side. Mock runner not exercised (opens a 120-minute timed paper). **Title fixed 5 Dec** (CLAT 2027, no em dash); past-mock list still open |
| F7 | `/clat/pre-exam` (voice) | Own header without the CLAT app nav (no way to Daily/Mock/Pass except the logo); heading in Clash Display while the other CLAT app pages use a light sans; copy says "Say the option letter", but speech-to-text drops spoken letters (voice eval), tapping is the reliable path. Good: Start stays disabled until the microphone is allowed. **Fixed 5 Dec**: moved into the CLAT app shell (same header and nav, URL unchanged), CLAT theme, copy says tap the option |
| F8 | `/clat/pricing` | Promises **"Unlimited chat with your AI tutor"**; CLAT has no chat (workspace only). Untrue claim on a paid page. Shows Buy even to an account that already holds a CLAT entitlement (to check). **Chat line replaced 5 Dec** with Daily GK stories and quizzes |

### F10. One CLAT theme (5 December)

The CLAT app pages (Get Pass, Daily GK, Mock) set the look the user chose: near-black `#0A0A0A`, one amber `#E8C547`,
greys, Inter, light headings, small spaced uppercase labels. Found: those pages asked for `'Inter'` but no font of that
name was loaded, so they rendered in each machine's system sans-serif. Now Inter is self-hosted under its own name
(`public/fonts`, `@font-face` in `globals.css`) and a `.theme-clat` class (base layer; maps Tailwind's amber shades to
`#E8C547`) wraps every CLAT page: the landing (`/clat`, now with the app's VO(X)AM CLAT header), the voice pre-exam,
the beta page, the mock runner, CLAT exams in the shared exam room (`/exam?product=CLAT`), CLAT results (shared
`components/clat/ClatHeader.tsx`), and the login page when it is headed to CLAT. Clash Display, Source Serif and the
mono faces are gone from CLAT; workspace pages were already on the workspace theme and are unchanged (the login page
now uses the workspace sans for workspace sign-ins).

