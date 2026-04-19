# CLAT Results Page Redesign — Implementation Brief

## What & where

Redesign the `isClat === true` branch of `nextjs/app/authenticated/exam/[sessionId]/results/page.tsx`. The generic VOXAM branch stays untouched for now.

Visual source of truth: `clat-results-mockup.html` (open in a browser). The mockup has a desktop/mobile toggle — build the React version responsive, not as two codepaths.

## Goals, in priority order

1. Lead with **section-level performance** (Constitutional, Criminal, Torts, etc.), not a Bloom radar.
2. **Group questions by passage** — each passage is its own card with its own score and a pattern callout at the bottom.
3. **Echo the student's spoken answer** on wrong questions. The field `user_answer_summary` already exists on `QuestionResult` — just use it.
4. **Typographic score treatment** — no trophy, no medal icon. Big serif mark (Source Serif 4), amber grade letter beside it.
5. **Demote Bloom** to a small collapsed card near the bottom.

## Data model additions

These don't exist on the backend yet. Extend the types, degrade gracefully when fields are absent, and leave TODOs for the Python side.

```ts
type QuestionResult = {
  // ...existing
  passage_id?: string
  passage_title?: string
  passage_text?: string
  section?: string   // "Constitutional Law" | "Criminal Law" | etc.
}

type ReportJson = {
  // ...existing
  section_breakdown?: Array<{
    section: string
    correct: number
    total: number
    note?: string
  }>
  top_line_insight?: string
  passage_patterns?: Record<string, string>  // passage_id -> one-line insight
}
```

Client-side, if `section_breakdown` is missing, derive it by grouping `question_results` on `section`. If `passage_patterns[id]` is missing, just omit the pattern strip for that passage.

## Structure, top to bottom

1. **Header + back** — already in place, keep.
2. **Title block** — "Your results" in display font, subtitle: `{date} · {duration} · {passage_count} passages, {question_count} questions`.
3. **Score card** — big serif `{correct}/{total}` (~88px desktop / 68px mobile), amber grade letter to the right with "GRADE" label, percentage + percentile + time delta beneath.
4. **Section performance card** — amber-tinted border. Top-line insight. Horizontal bars per section: label, `{correct}/{total} · {pct}%`, track, one-line note beneath.
5. **By passage** — one card per passage. Header = title + section tag + `{n}/{m} correct`. Body = passage preview in Source Serif 4 with gradient fade + "Show full passage". Question rows with pass/fail icons; wrong answers expand inline to show `user_answer_summary` in mono on a red-bordered block, then `feedback` with the correct option highlighted in amber. Bottom strip = amber-tinted "PATTERN" callout with a one-liner.
6. **What to work on next** — 3 numbered rows (01/02/03), each with title + one-line context. These come from `recommendations` but rendered as actionable items, not bullet points.
7. **Strengths / Focus areas** — 2-col grid desktop, stack on mobile. Emerald bullets for strengths, amber for focus.
8. **Cognitive breakdown (Bloom)** — small collapsed card, "Expand ↓" affordance, one-sentence explanation of why it's here. Horizontal mini-bars in a 6-col grid (3-col on mobile). Skip levels where score is null/undefined.
9. **Actions** — ghost "Back to CLAT" + primary amber "Take another exam".

## Tokens (already in the codebase)

- Surfaces: `bg-black`, `bg-white/5` (cards), `bg-white/[0.03]` (subtle cards), `bg-black/25` (passage preview)
- Borders: `border-white/10`, `border-amber-500/20` (accent card)
- Text: `text-white`, `text-white/70`, `text-white/50`, `text-white/40`, `text-white/30`
- Accent: `text-amber-400`, `bg-amber-400`, `text-amber-500`
- Semantic: `text-emerald-400` (correct), `text-red-400` (wrong)
- Fonts: Clash Display for headings via inline style, Source Serif 4 (already imported in `exam/page.tsx`) for score number + passage body
- Pattern strip uses `bg-amber-500/[0.06]` + `border-amber-500/15`

## Responsive rules

- Score card: 2-col grid → 1-col on mobile, grade row collapses to inline under the score
- Strengths/Focus: 2-col → 1-col stack
- Cognitive bars: 6-col → 3-col
- Score numeral: 88px → 68px
- Everything else just reflows

## Gotchas

- Only show the `user_answer_summary` block on wrong answers. Showing it on correct answers is noise.
- `key_points_covered` / `key_points_missed` / `improvement_tips` — roll these into the feedback paragraph rather than rendering them as separate sections. The old "Show details" expander is gone.
- The Recharts radar can be removed from this branch entirely. Keep the import guarded so the generic branch still works.
- Preserve the existing polling logic, loading states, and error states — those aren't changing.

## Out of scope

- Backend work to populate `passage_id`, `section`, `top_line_insight`, `passage_patterns` — leave TODOs.
- Percentile rank (no backend source yet) — render a placeholder like "percentile coming soon" or omit until wired up.
- The generic VOXAM (non-CLAT) branch.
- `results-preview/page.tsx` — update to mirror the new structure after the main page is done, not before.

## When you're done

- All existing tests still pass.
- The non-CLAT branch of the results page is visually unchanged.
- Mobile Safari / Chrome render the full page without horizontal overflow.
- The `report?.reportJson?.question_results` path still works when the backend returns the old shape (no passage_id / section).
