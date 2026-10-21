# D4 - UI audit and design direction

Draft 2026-10-21, for review. Scope: the screens in the demo video only.
Those are the landing hero, CLAT home (new: history + memory), voice exam
room, mock runner, and results/report. Workspace screens later.

## Why it reads as AI-generated (measured, not vibes)
| Signal | Evidence |
|---|---|
| No type scale | **35 distinct pixel font sizes** across 333 uses (`text-[10.5px]`, `text-[9.5px]`, `text-[13px]`...). |
| The "tiny tracked uppercase label" tic | 43 uses of `uppercase` + `tracking-[0.1x em]` micro-labels ("EXAMINER ASKED", "YOUR ANSWER"). |
| Five palettes for one product | Landing: cyan `#7dd3fc` on `#0b0c0e`. Mock: gold `#E8C547` on `#0A0A0A`. Exam room: zinc + amber-400. Results: `#0a0a0b` + amber + emerald. Workspace: light "Apple blue" shadcn. 324 hard-coded hex values in `app/`. |
| Seven font families | Geist, Geist Mono, Inter, IBM Plex Mono, Source Serif 4, Outfit, Clash Display (hotlinked). |
| Template copy and devices | Code-comment section labels (`// 10 — cta`), "Start knowing.", bento grids and glows, 26 em dashes on the landing page alone, a fake "above median" stat. |
| Every screen dark | Dark-on-dark cards with 8% white borders is the default look of generated dashboards. It's also wrong for the job: reading long CLAT passages. |

None of this is about effort. The exam room in particular is careful work
(serif passage pane, live waveform, examiner subtitle). The problem is the
lack of one system, so every screen invents its own.

## What the product should feel like
A **serious exam that listens**. CLAT students read dense passages for two
hours; they need calm, high-contrast reading. The voice examiner is the
novel part and should feel alive, but not gamified. The brain should feel
like a tutor's notebook: specific, dated, evidence-backed.

## Three directions (pick one; I can render all three as clickable mockups)

### A. "Exam paper" (recommended)
- Warm off-white paper (`#F7F5F0`), near-black ink, **one** accent: a
  red-pencil red used only for the examiner and corrections.
- Source Serif for passages and report prose, Inter for UI, IBM Plex Mono
  for numbers (marks, timers). Three families, all via `next/font`.
- A strict scale: 12 / 14 / 16 / 20 / 28 / 40, 4-px spacing grid, one radius.
- Reports read like a marked answer script: marks in the margin, the
  examiner's notes in red, memory items as dated margin notes ("Mock 3,
  Q41: treated silence as consent").
- **Why:** it's the opposite of the generic dark SaaS look, fits long
  reading, and makes the brain legible (margin notes are a natural visual
  for "what I remember about you").
- **Cost:** the biggest change, since every screen gets re-skinned. Mitigated by
  doing it as tokens + 10 components.

### B. "Studio"
- Keep dark, but one palette (zinc + a single amber), one type scale, no
  glow or bento. The live voice waveform becomes the hero element
  everywhere (landing, exam room, report replay).
- **Why:** closest to the current exam room, so least work, and very
  "voice product".
- **Risk:** still reads like many AI products; reading long passages
  on dark for two hours is tiring.

### C. "Coach's notebook"
- Light, friendlier: graph-paper texture, handwritten-style annotations
  for memory items, softer colours.
- **Why:** leans hardest into the brain story.
- **Risk:** easy to tip into cute; less "serious exam".

**Recommendation:** A everywhere, with a **focus mode** inside the live
voice room only: the same tokens inverted to dark, so it's one system with
two surfaces, like a reader's night mode. That keeps the exam room's
current strengths.

## System (whichever direction)
- `app/styles/tokens.css`: colour roles (`--ink`, `--paper`, `--rule`,
  `--accent`, `--ok`, `--warn`), type scale, spacing, radius, as CSS
  variables wired into Tailwind v4 `@theme`. No hex in components.
- Ten components cover the demo screens: `Page`, `Section`, `Heading`,
  `Stat`, `Passage`, `OptionList`, `ExaminerLine`, `MemoryNote`, `MarkSheet`,
  `Timer`. Each gets a story or preview route (`/dev/ui`).
- Copy rules: no em dashes (use hyphens or full stops), no code-comment
  labels, no unbacked stats, sentence case, numbers in mono.

## Screen by screen (demo order)
| Screen | Change |
|---|---|
| Landing hero | One sentence, one 20-second loop of a real voice exchange with the examiner's probe highlighted, one button. Remove the bento/feature walls from the demo path. |
| CLAT home (new) | Three blocks: "Continue" (next voice session chosen by the brain, with its reason), "Your record" (mocks, voice sessions, trend), "What your examiner remembers" (D1 panel). |
| Voice exam room | Keep the layout (passage left, question right, examiner line bottom). Adopt tokens; add the memory chip; replace micro-labels with real headings; focus-mode dark. |
| Mock runner | Paper styling (it's a two-hour reading task); a calmer question palette; section tabs; the timer in mono. |
| Results | A mark sheet: marks with −0.25 shown, per-section bars, then per-question rows with the examiner's notes, then the memory diff ("fixed", "new", "still open"). Remove "above median". |

## Plan
1. Tokens + 10 components + `/dev/ui` preview (1 day).
2. Results + CLAT home (1 day): most of the demo value, plus the D1 panel.
3. Voice room + mock runner (1 day).
4. Landing hero (0.5 day).

## Your call
1. Direction A, B or C (or A with focus mode, as recommended)?
2. Want me to render the three directions as a clickable HTML comparison
   of the results page before deciding?
