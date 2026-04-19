# CLAT Exam Session Redesign — Implementation Brief

## What & where

Redesign the active-exam UI inside `nextjs/app/authenticated/exam/page.tsx` — specifically the `ExamRoomContent` component. Pre-exam screens (`app/clat/pre-exam/page.tsx`, the mode toggle on the non-CLAT flow) are out of scope.

Visual source of truth: `clat-exam-session-mockup.html` (open in a browser). The mockup has a desktop/mobile toggle — build the React version responsive, not as two codepaths.

## Goals, in priority order

1. **Confirm the student's answer visually, without transcribing their speech.** When the backend LLM processes a voice answer and determines which option was picked (A/B/C/D), highlight that option with amber border + tint + a "Your answer" marker. The student's raw words never appear on screen — STT is unreliable and ugly transcriptions destroy trust.
2. **Persistent probe strip for follow-ups.** When the examiner asks a probing question (not the main question), show it as a persistent quote above the voice controls in serif italic. Stays until the next probe or the next main question replaces it. This removes the need for students to ask the AI to repeat.
3. **Real audio-reactive waveform.** Replace the current uniform animated bars with a waveform driven by actual audio input. The project already has `useMultibandVolume` in `components/ui/bar-visualizer.tsx` — use it.
4. **Timer with live visual state.** Neutral at >5min, amber-tinted with pulsing dot at <5min, red-tinted with pulsing dot at <1min. Always visible. The existing toast warnings stay.
5. **Tighten mobile sizing.** Options 14.5px, passage body 15px, question text 15px. Current 13-14px is too small for sustained reading.

## Data model additions

### New data channel message (backend → frontend)

When the LLM processes a student's voice turn and determines which option they picked, emit:

```json
{
  "type": "answer_registered",
  "question_number": 3,
  "selected_option": "B",
  "confidence": "high"
}
```

Frontend state additions in `ExamRoomContent`:

```ts
const [selectedOption, setSelectedOption] = useState<string | null>(null)
// "A" | "B" | "C" | "D" | null
```

Add a case in the existing `useDataChannel` handler:

```ts
case "answer_registered":
  setSelectedOption(payload.selected_option)
  break
```

Clear `selectedOption` when a new `question` message arrives (alongside the existing `setCurrentProbe(null)`). Do **not** clear it when a `probe` arrives — probes are follow-ups on the same answer, the highlight must stay.

### Probe persistence

The existing `currentProbe` state already persists until replaced. The design change is purely visual:
- Style it as a distinct strip (amber-tinted background, serif italic, "EXAMINER ASKED" label)
- Keep it rendered between the main body and the control bar, not as a transient caption
- The old "agent caption" overlay (`state === "speaking" && agentCaption`) should be removed — probes now serve that role persistently, and captions mid-sentence were too noisy

### Waveform wiring

Import `useMultibandVolume` from `components/ui/bar-visualizer.tsx`. Feed it the MediaStream from the relevant participant:

- When `state === "listening"` or the agent is waiting: use local participant's mic track (student speaking)
- When `state === "speaking"`: use remote participant's audio track (agent speaking) — render bars in dimmer colour (white/40) to signal "agent, not you"
- When idle: render flat 3px bars in white/20

The tracks are available via `useLocalParticipant()` and `useRemoteParticipants()` — already imported in the file.

## Structure changes, top to bottom

### Header (existing, minor edits)
- Keep VOXAM brand, question counter, timer, connection dot
- Timer visual state: add `timer--warn` class when `timeRemaining < 300`, `timer--danger` when `< 60`. Both include a small pulsing dot before the time. Colour tokens: amber-400 / red-400.

### Body (split pane desktop, stacked mobile — unchanged structure)
- Passage pane header: add position context — `Passage 1 of 2 · Contract Act, s.10 · Competency`. Currently only shows chapter. Pull `passage_chapter` and add a section-count via new metadata on the `passage` data channel message (or derive it client-side from a counter).
- Question pane header: `Question 3/10 · Intermediate`. Drop the separate difficulty badge.

### Options block (main visual change)
Each option is a row with three parts:
- Key letter in a small pill (26px square, muted by default)
- Option text
- Marker slot (empty by default)

When `selectedOption === "B"`:
- That option's row: amber border (1px, not 0.5px), amber-tinted fill (`bg-amber-500/[0.07]`), amber key pill, amber check icon + `YOUR ANSWER` label in the marker slot
- Marker label text hides on mobile (`<640px`), check icon remains

### Probe strip (new)
Sits inside `.voice-area` above `.controls`:
- Amber-tinted background (`bg-amber-500/[0.03]`)
- Small amber dot on the left, aligned with first line of text
- Label: `EXAMINER ASKED` in amber-400/75, uppercase, 9.5px, letter-spacing 0.14em
- Body: probe text in Source Serif 4 italic, 13.5px desktop / 14px mobile, white/82
- Render only when `currentProbe` is non-null
- Does not render during the initial question read — the question text is already in the right pane, no need to duplicate

### Control bar (existing, polish)
- Mic button: same pattern, slight styling tweak (34px square, rounded-lg)
- Waveform: see "Waveform wiring" above. Width ~68px, 12 bars, 2.5px wide, 2px gap
- Agent state pill: emerald-tinted when `Listening`, amber-tinted when `Examiner speaking`, muted when idle. Hidden on mobile (room is tight)
- End exam button: unchanged

## Tokens (already in codebase)

- Amber: `bg-amber-500/[0.03]`, `border-amber-500/[0.5]`, `text-amber-400`, `bg-amber-500/[0.15]`
- Surfaces: `bg-zinc-950`, `bg-white/[0.025]` (options), `bg-black/35` (voice area)
- Borders: `border-white/[0.08]` (default), amber variants for selected states
- Text: `text-white/[0.9]` (primary), `text-white/[0.75]` (options), `text-white/[0.5]` (muted), `text-white/[0.4]` (hints)
- Semantic: `text-emerald-400` (listening state), `text-amber-400` (speaking/warn), `text-red-400` (danger/end)
- Fonts: Clash Display inline for brand, Source Serif 4 (already imported) for passage text and probe italic

## Responsive rules

- Split pane: `md:grid-cols-2` → single column on mobile (already in place)
- Passage on mobile: collapsible, `max-height: 40dvh`, with expand/collapse button in header (already in place)
- Option text: 14.5px desktop, 14.5-15px mobile (was 13-14px)
- Question text: 14.5px desktop, 15px mobile
- Passage text: 14.5px desktop, 15px mobile
- Probe text: 13.5px desktop, 14px mobile
- Marker label (`YOUR ANSWER`) hides on mobile; check icon stays
- Agent state pill hides on mobile

## Gotchas

- **Don't clear `selectedOption` on probe arrival.** The probe is a follow-up on the same answer. Only clear on `question` or `exam_complete`.
- **Don't add a "deselect" or "change answer" button.** Voice exam, committing forward. If the student wants to revise, they say so verbally; the LLM can send another `answer_registered` with the new choice, overwriting state naturally.
- **The probe strip must not render during the initial question read.** Wire the check as `currentProbe && currentQuestion` both set — probes are follow-ups, so both states coexist. For the initial question read, `currentProbe` is null.
- **Waveform source swapping needs care.** When the agent finishes speaking and hands the turn over, the track source swaps from remote to local. Do this on `state` change from `"speaking"` to `"listening"` or equivalent — not on every render.
- **Agent captions are removed.** The existing `agentCaption` overlay (shown under the controls during `state === "speaking"`) should be deleted. The probe strip replaces its function for follow-ups; during initial question reads the question text in the right pane is enough.
- **Timer pulse animation** should be a simple 2s opacity cycle on the dot — not a scale pulse (looks cheap). Keep it subtle.

## Out of scope

- Pre-exam flow (`app/clat/pre-exam/page.tsx`) — not touched
- Backend changes to emit `answer_registered` — note as TODO, frontend gracefully skips highlight when not received
- "Say 'wait' to revise" behaviour — future feature, not this pass
- Agent captions during initial question read — deliberately removed, see Gotchas
- The non-CLAT (`isClat === false`) flow — the changes in this brief apply to both branches since they share `ExamRoomContent`, but the amber styling is already brand-agnostic so it works for both. Double-check nothing breaks for the `voxam` theme.

## When you're done

- Voice state transitions (speaking → listening → idle) swap the waveform source correctly
- The selected option highlight persists across probe cycles on the same question
- The selected option highlight clears when a new question arrives
- Timer colour-shifts at the 5-minute and 1-minute marks without re-triggering toast warnings
- Mobile Safari / Chrome render at 390px width without horizontal overflow or truncated option text
- The probe strip renders only when `currentProbe` is set, and never during initial question reads
- Existing `useDataChannel` handlers for `warning`, `force_end`, `exam_complete`, `instruction` are preserved unchanged
