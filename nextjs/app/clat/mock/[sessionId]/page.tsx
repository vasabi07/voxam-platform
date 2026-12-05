"use client"

/**
 * CLAT Mock Exam — runner.
 *
 * Fullscreen text-mode exam runner for the CLAT product. Uses the shared
 * `/text-exam/start`, `/text-exam/save-progress`, `/text-exam/submit`
 * backend endpoints (originally built for the workspace text-mock runner,
 * which was removed pre-v1 — endpoints live on for CLAT).
 *
 * CLAT-specific shape:
 *   - Questions arrive pre-grouped by section (`q.section`) and passage
 *     (`q.passage_id`). The palette renders section dividers; the question
 *     pane renders the passage block once per passage (the first Q of each
 *     passage carries the visible passage card; subsequent Qs share it).
 *   - Timer is wall-clock from `started_at`; refresh-safe.
 *   - On submit, redirects to `/exam/{sessionId}/results` — the existing
 *     shared results page, which themes by `examSession.product`.
 *
 * Outside the `/clat/(app)/` route group on purpose: this is a fullscreen
 * runner with its own auth check, no app header/nav.
 */

import { useState, useEffect, useRef, useCallback, useMemo } from "react"
import { useParams, useSearchParams, useRouter } from "next/navigation"
import { toast } from "sonner"
import Link from "next/link"
import { Loader2, Flag, Clock, Send, ChevronLeft, ChevronRight } from "lucide-react"
import { createClient } from "@/lib/supabase/client"

type Question = {
  question_id: string
  text: string
  question_type: string
  difficulty?: string
  bloom_level?: string
  options?: string[]
  section?: string                  // CLAT mock-specific
  context?: string
  passage_id?: string
  passage_text?: string
  passage_chapter?: string
  passage_section?: string
}

type StartResponse = {
  success?: boolean
  error?: string
  session_id: string
  qp_id: string
  started_at: string
  duration_minutes: number
  questions: Question[]
  saved_answers?: Record<string, string>
  saved_flags?: string[]
}

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"

const SECTION_LABEL: Record<string, string> = {
  english_language:    "English Language",
  current_affairs_gk:  "Current Affairs & GK",
  legal_reasoning:     "Legal Reasoning",
  logical_reasoning:   "Logical Reasoning",
  quantitative:        "Quantitative",
}
const SECTION_ORDER = [
  "english_language",
  "current_affairs_gk",
  "legal_reasoning",
  "logical_reasoning",
  "quantitative",
]

// CLAT palette (matches /clat/(app)/layout.tsx)
const C = {
  bg:       "#0A0A0A",
  surface:  "#111114",
  surface2: "#1A1A1F",
  rule:     "rgba(255,255,255,0.08)",
  ruleSoft: "rgba(255,255,255,0.04)",
  ink:      "#FFFFFF",
  inkSoft:  "#BFBFBF",
  inkFaint: "#7A7A7A",
  accent:   "#E8C547",
  accentSoft: "rgba(232,197,71,0.12)",
  warn:     "#F97316",
}

const INTER: React.CSSProperties = { fontFamily: "'Inter', sans-serif" }
// Numbers (timer, question numbers) in Inter with fixed-width digits; the CLAT theme uses no monospace face.
const MONO: React.CSSProperties = { fontFamily: "'Inter', sans-serif", fontVariantNumeric: "tabular-nums" }

export default function CLATMockRunnerPage() {
  const params = useParams<{ sessionId: string }>()
  const searchParams = useSearchParams()
  const router = useRouter()

  const sessionId = params.sessionId
  const qpId = searchParams.get("qp") || ""
  const threadId = searchParams.get("thread") || ""

  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [authReady, setAuthReady] = useState(false)

  const [questions, setQuestions] = useState<Question[]>([])
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [flags, setFlags] = useState<Set<string>>(new Set())
  const [current, setCurrent] = useState(0)
  const [visited, setVisited] = useState<Set<number>>(new Set([0]))

  const [startedAt, setStartedAt] = useState<number | null>(null)
  const [durationSec, setDurationSec] = useState<number>(0)
  const [now, setNow] = useState(Date.now())
  const [submitting, setSubmitting] = useState(false)
  const [submitted, setSubmitted] = useState(false)

  const timeByQid = useRef<Record<string, number>>({})
  const landedAt = useRef<number>(Date.now())
  const lastSavedRef = useRef<string>("")

  // ── Auth gate (mirrors /clat/(app)/layout.tsx pattern, since this route
  // sits outside the (app) group). ──
  useEffect(() => {
    const check = async () => {
      const supabase = createClient()
      const { data: { session } } = await supabase.auth.getSession()
      if (!session) {
        router.push(`/login?next=${encodeURIComponent(`/clat/mock/${sessionId}`)}`)
        return
      }
      setAuthReady(true)
    }
    check()
  }, [router, sessionId])

  // ── Load session ──
  useEffect(() => {
    if (!authReady || !sessionId || !qpId) {
      if (authReady && (!sessionId || !qpId)) {
        setLoadError("Missing session or QP id")
        setLoading(false)
      }
      return
    }
    let cancelled = false
    async function load() {
      try {
        const supabase = createClient()
        const { data } = await supabase.auth.getSession()
        const token = data.session?.access_token
        if (!token) throw new Error("Not authenticated")

        const res = await fetch(`${API_URL}/text-exam/start`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({ qp_id: qpId, session_id: sessionId }),
        })
        const json: StartResponse = await res.json()
        if (cancelled) return
        if (!res.ok || json.error) {
          setLoadError(json.error || "Failed to start exam")
          setLoading(false)
          return
        }
        setQuestions(json.questions || [])
        setStartedAt(new Date(json.started_at).getTime())
        setDurationSec((json.duration_minutes || 120) * 60)
        if (json.saved_answers) setAnswers(json.saved_answers)
        if (json.saved_flags) setFlags(new Set(json.saved_flags))
        setLoading(false)
        landedAt.current = Date.now()
      } catch (e) {
        if (!cancelled) {
          setLoadError(e instanceof Error ? e.message : "Failed to load exam")
          setLoading(false)
        }
      }
    }
    load()
    return () => { cancelled = true }
  }, [authReady, sessionId, qpId])

  // ── Clock ──
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])

  const remainingSec = useMemo(() => {
    if (!startedAt || !durationSec) return 0
    const elapsed = Math.floor((now - startedAt) / 1000)
    return Math.max(0, durationSec - elapsed)
  }, [now, startedAt, durationSec])

  // ── Group questions by section + passage (for palette + pane) ──
  type Group = {
    section: string
    passages: { passage_id: string; questions: { q: Question; index: number }[] }[]
  }
  const grouped: Group[] = useMemo(() => {
    const bySection = new Map<string, Map<string, { q: Question; index: number }[]>>()
    questions.forEach((q, idx) => {
      const sec = q.section || "uncategorized"
      const pid = q.passage_id || `__no_passage_${idx}`
      if (!bySection.has(sec)) bySection.set(sec, new Map())
      const passages = bySection.get(sec)!
      if (!passages.has(pid)) passages.set(pid, [])
      passages.get(pid)!.push({ q, index: idx })
    })
    // Preserve real CLAT section order; unknown sections fall to the end.
    const order = [...SECTION_ORDER, ...[...bySection.keys()].filter(s => !SECTION_ORDER.includes(s))]
    return order
      .filter(sec => bySection.has(sec))
      .map(sec => ({
        section: sec,
        passages: [...bySection.get(sec)!.entries()].map(([pid, qs]) => ({
          passage_id: pid,
          questions: qs.sort((a, b) => a.index - b.index),
        })),
      }))
  }, [questions])

  // ── Save progress ──
  const saveProgress = useCallback(
    async (currentIdx: number) => {
      if (!sessionId) return
      const key = JSON.stringify({ answers, flags: [...flags], currentIdx })
      if (key === lastSavedRef.current) return
      lastSavedRef.current = key
      try {
        const supabase = createClient()
        const { data } = await supabase.auth.getSession()
        const token = data.session?.access_token
        if (!token) return
        await fetch(`${API_URL}/text-exam/save-progress`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({
            session_id: sessionId,
            answers,
            flags: [...flags],
            current_index: currentIdx,
          }),
        })
      } catch { /* best-effort */ }
    },
    [sessionId, answers, flags]
  )

  useEffect(() => {
    if (loading || submitted) return
    const id = setInterval(() => saveProgress(current), 20_000)
    return () => clearInterval(id)
  }, [loading, submitted, current, saveProgress])

  // ── Time-on-question ──
  const stashTimeOnLeave = useCallback(
    (leavingIdx: number) => {
      const q = questions[leavingIdx]
      if (!q) return
      const dt = Math.max(0, Math.round((Date.now() - landedAt.current) / 1000))
      timeByQid.current[q.question_id] = (timeByQid.current[q.question_id] || 0) + dt
      landedAt.current = Date.now()
    },
    [questions]
  )

  const goTo = useCallback(
    (idx: number) => {
      if (idx < 0 || idx >= questions.length) return
      stashTimeOnLeave(current)
      saveProgress(idx)
      setVisited(v => {
        if (v.has(idx)) return v
        const next = new Set(v); next.add(idx); return next
      })
      setCurrent(idx)
    },
    [current, questions.length, stashTimeOnLeave, saveProgress]
  )

  // ── Submit ──
  const submit = useCallback(
    async (auto: boolean) => {
      if (submitting || submitted) return
      stashTimeOnLeave(current)
      setSubmitting(true)
      try {
        const supabase = createClient()
        const { data } = await supabase.auth.getSession()
        const token = data.session?.access_token
        if (!token) throw new Error("Not authenticated")
        const res = await fetch(`${API_URL}/text-exam/submit`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Authorization: `Bearer ${token}`,
          },
          body: JSON.stringify({
            session_id: sessionId,
            qp_id: qpId,
            thread_id: threadId,
            answers,
            time_per_question: timeByQid.current,
            flags: [...flags],
          }),
        })
        const json = await res.json()
        if (!res.ok || json.error) throw new Error(json.error || "Submit failed")
        setSubmitted(true)
        toast.success(auto ? "Time's up — submitted automatically" : "Submitted")
        router.push(`/exam/${sessionId}/results`)
      } catch (e) {
        toast.error(e instanceof Error ? e.message : "Submit failed")
        setSubmitting(false)
      }
    },
    [submitting, submitted, current, sessionId, qpId, threadId, answers, stashTimeOnLeave, router]
  )

  const autoSubmittedRef = useRef(false)
  useEffect(() => {
    if (loading || submitted || !startedAt) return
    if (remainingSec === 0 && !autoSubmittedRef.current) {
      autoSubmittedRef.current = true
      submit(true)
    }
  }, [remainingSec, loading, submitted, startedAt, submit])

  // ── Render ──
  if (!authReady || loading) {
    return (
      <div className="flex h-screen items-center justify-center" style={{ background: C.bg }}>
        <div className="flex flex-col items-center gap-3">
          <Loader2 className="w-5 h-5 animate-spin" style={{ color: C.accent }} />
          <div style={{ ...MONO, fontSize: 11, color: C.inkFaint, letterSpacing: "0.15em" }}>
            LOADING MOCK
          </div>
        </div>
      </div>
    )
  }

  if (loadError) {
    return (
      <div className="flex h-screen items-center justify-center" style={{ background: C.bg }}>
        <div className="flex flex-col items-center gap-3" style={{ color: C.inkSoft }}>
          <div style={{ ...MONO, fontSize: 10, color: C.inkFaint, letterSpacing: "0.15em" }}>
            COULD NOT START MOCK
          </div>
          <div style={{ ...INTER, fontSize: 13 }}>{loadError}</div>
          <Link href="/clat/mock" style={{ color: C.accent, fontSize: 12, ...INTER }}>
            ← Back to mock setup
          </Link>
        </div>
      </div>
    )
  }

  if (questions.length === 0) {
    return (
      <div className="flex h-screen items-center justify-center" style={{ background: C.bg }}>
        <div style={{ ...INTER, color: C.inkSoft, fontSize: 13 }}>
          This mock has no questions yet. Content for some sections may still be in curation.
        </div>
      </div>
    )
  }

  const q = questions[current]
  const answeredCount = Object.values(answers).filter(v => v && v.trim()).length

  return (
    <div className="flex flex-col w-full h-screen" style={{ background: C.bg, color: C.ink }}>
      <TopBar
        total={questions.length}
        answered={answeredCount}
        remainingSec={remainingSec}
        submitting={submitting}
        onSubmit={() => {
          if (confirm("Submit your mock? You can't change answers after submitting.")) {
            submit(false)
          }
        }}
      />

      <div className="flex-1 min-h-0 flex">
        <SectionPalette
          grouped={grouped}
          current={current}
          answers={answers}
          flags={flags}
          visited={visited}
          onJump={goTo}
        />

        <div className="flex-1 min-w-0 flex flex-col" style={{ background: C.bg }}>
          <QuestionPane
            index={current}
            total={questions.length}
            question={q}
            answer={answers[q.question_id] || ""}
            flagged={flags.has(q.question_id)}
            onAnswerChange={(val) => setAnswers(a => ({ ...a, [q.question_id]: val }))}
            onToggleFlag={() => {
              setFlags(s => {
                const next = new Set(s)
                if (next.has(q.question_id)) next.delete(q.question_id)
                else next.add(q.question_id)
                return next
              })
            }}
          />

          {/* Footer nav */}
          <div
            className="flex items-center justify-between px-6 py-3 border-t"
            style={{ borderColor: C.rule, background: C.surface }}
          >
            <button
              onClick={() => goTo(current - 1)}
              disabled={current === 0}
              className="flex items-center gap-1.5 disabled:opacity-30"
              style={{ ...INTER, fontSize: 12, color: C.inkSoft }}
            >
              <ChevronLeft className="w-3.5 h-3.5" />
              Previous
            </button>
            <div style={{ ...MONO, fontSize: 11, color: C.inkFaint }}>
              {current + 1} / {questions.length}
            </div>
            <button
              onClick={() => goTo(current + 1)}
              disabled={current >= questions.length - 1}
              className="flex items-center gap-1.5 disabled:opacity-30"
              style={{ ...INTER, fontSize: 12, color: C.inkSoft }}
            >
              Next
              <ChevronRight className="w-3.5 h-3.5" />
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

// ────────────────────────────────────────────────────────────────────────
// Top bar
// ────────────────────────────────────────────────────────────────────────
function TopBar({
  total, answered, remainingSec, onSubmit, submitting,
}: {
  total: number; answered: number; remainingSec: number
  onSubmit: () => void; submitting: boolean
}) {
  const mm = Math.floor(remainingSec / 60)
  const ss = remainingSec % 60
  const warning = remainingSec > 0 && remainingSec < 300
  return (
    <div
      className="flex items-center justify-between px-5"
      style={{ height: 52, borderBottom: `1px solid ${C.accent}33`, background: C.surface }}
    >
      <div className="flex items-baseline gap-3">
        <span
          className="text-base font-black tracking-[0.15em]"
          style={{ ...INTER, color: C.ink }}
        >
          VO<span style={{ color: C.accent }}>X</span>AM
        </span>
        <span
          className="text-[10px] tracking-[0.2em] font-semibold"
          style={{ ...INTER, color: C.inkSoft }}
        >
          CLAT MOCK
        </span>
      </div>

      <div className="flex items-center gap-5">
        <div
          className="flex items-center gap-1.5"
          style={{ ...MONO, fontSize: 13, color: warning ? C.warn : C.ink, fontWeight: warning ? 600 : 500 }}
        >
          <Clock className="w-3.5 h-3.5" />
          {String(mm).padStart(2, "0")}:{String(ss).padStart(2, "0")}
        </div>
        <div style={{ ...MONO, fontSize: 11, color: C.inkSoft }}>
          {answered}/{total}
        </div>
        <button
          onClick={onSubmit}
          disabled={submitting}
          className="flex items-center gap-1.5 disabled:opacity-50"
          style={{
            ...INTER, fontSize: 12, fontWeight: 600, letterSpacing: "0.05em",
            padding: "6px 14px",
            background: C.accent, color: C.bg, borderRadius: 3,
          }}
        >
          {submitting ? <Loader2 className="w-3 h-3 animate-spin" /> : <Send className="w-3 h-3" />}
          {submitting ? "SUBMITTING…" : "SUBMIT"}
        </button>
      </div>
    </div>
  )
}

// ────────────────────────────────────────────────────────────────────────
// Section-aware palette
// ────────────────────────────────────────────────────────────────────────
function SectionPalette({
  grouped, current, answers, flags, visited, onJump,
}: {
  grouped: { section: string; passages: { passage_id: string; questions: { q: Question; index: number }[] }[] }[]
  current: number
  answers: Record<string, string>
  flags: Set<string>
  visited: Set<number>
  onJump: (i: number) => void
}) {
  return (
    <aside
      className="hidden md:flex flex-col flex-shrink-0 overflow-auto"
      style={{ width: 240, background: C.surface, borderRight: `1px solid ${C.rule}` }}
    >
      {grouped.map((g) => {
        const sectionAnswered = g.passages.reduce(
          (s, p) => s + p.questions.filter(qx => !!(answers[qx.q.question_id] && answers[qx.q.question_id].trim())).length,
          0
        )
        const sectionTotal = g.passages.reduce((s, p) => s + p.questions.length, 0)
        return (
          <div key={g.section} style={{ borderBottom: `1px solid ${C.ruleSoft}` }}>
            <div
              className="flex items-center justify-between px-4 py-2.5"
              style={{ background: C.surface2 }}
            >
              <span
                style={{
                  ...INTER, fontSize: 10, letterSpacing: "0.15em",
                  color: C.accent, fontWeight: 600,
                }}
              >
                {(SECTION_LABEL[g.section] || g.section).toUpperCase()}
              </span>
              <span style={{ ...MONO, fontSize: 10, color: C.inkFaint }}>
                {sectionAnswered}/{sectionTotal}
              </span>
            </div>
            <div className="px-3 py-2 grid grid-cols-5" style={{ gap: 5 }}>
              {g.passages.flatMap(p => p.questions).map(({ q, index }) => {
                const isCurrent = index === current
                const answered = !!(answers[q.question_id] && answers[q.question_id].trim())
                const flagged = flags.has(q.question_id)
                const seen = visited.has(index)
                const bg = isCurrent
                  ? C.accent
                  : flagged
                  ? "#92400e"
                  : answered
                  ? C.accentSoft
                  : seen
                  ? C.surface2
                  : "transparent"
                const color = isCurrent
                  ? C.bg
                  : flagged
                  ? "#fed7aa"
                  : answered
                  ? C.accent
                  : seen
                  ? C.inkSoft
                  : C.inkFaint
                return (
                  <button
                    key={q.question_id}
                    onClick={() => onJump(index)}
                    style={{
                      ...MONO, fontSize: 11, fontWeight: isCurrent ? 600 : 400,
                      height: 28, borderRadius: 3, background: bg, color,
                      border: `1px solid ${isCurrent ? C.accent : C.rule}`,
                    }}
                    title={
                      flagged ? "Flagged" : answered ? "Answered" : seen ? "Seen" : "Not visited"
                    }
                  >
                    {index + 1}
                  </button>
                )
              })}
            </div>
          </div>
        )
      })}
    </aside>
  )
}

// ────────────────────────────────────────────────────────────────────────
// Question pane (with passage card)
// ────────────────────────────────────────────────────────────────────────
function QuestionPane({
  index, total, question, answer, flagged, onAnswerChange, onToggleFlag,
}: {
  index: number; total: number
  question: Question
  answer: string; flagged: boolean
  onAnswerChange: (v: string) => void
  onToggleFlag: () => void
}) {
  const isMcq = question.question_type === "multiple_choice" && Array.isArray(question.options) && question.options.length > 0

  return (
    <div className="flex-1 min-h-0 overflow-auto" style={{ padding: "24px 32px 32px" }}>
      <div className="max-w-3xl mx-auto">
        {/* Section/meta + flag */}
        <div className="flex items-center justify-between mb-5">
          <div style={{ ...INTER, fontSize: 10, letterSpacing: "0.15em", color: C.inkFaint, fontWeight: 600 }}>
            {(SECTION_LABEL[question.section || ""] || "QUESTION").toUpperCase()}
            <span style={{ color: C.inkFaint, marginLeft: 12 }}>
              · Q {index + 1} of {total}
            </span>
            {question.difficulty && (
              <span style={{ color: C.inkFaint, marginLeft: 8 }}>· {question.difficulty}</span>
            )}
          </div>
          <button
            onClick={onToggleFlag}
            className="flex items-center gap-1.5"
            style={{
              ...INTER, fontSize: 11,
              padding: "4px 10px", borderRadius: 3,
              border: `1px solid ${flagged ? C.warn : C.rule}`,
              background: flagged ? `${C.warn}1f` : "transparent",
              color: flagged ? C.warn : C.inkSoft,
            }}
          >
            <Flag className="w-3 h-3" />
            {flagged ? "flagged" : "flag for review"}
          </button>
        </div>

        {/* Passage card */}
        {question.passage_text && (
          <div
            style={{
              padding: "16px 18px",
              background: C.surface,
              border: `1px solid ${C.rule}`,
              borderRadius: 4, marginBottom: 22,
            }}
          >
            {question.passage_chapter && (
              <div
                style={{
                  ...INTER, fontSize: 10, letterSpacing: "0.1em",
                  color: C.accent, textTransform: "uppercase",
                  marginBottom: 6, fontWeight: 600,
                }}
              >
                {question.passage_chapter}
                {question.passage_section ? ` · ${question.passage_section}` : ""}
              </div>
            )}
            <div
              style={{
                ...INTER, fontSize: 14, lineHeight: 1.7,
                color: C.inkSoft, whiteSpace: "pre-wrap",
              }}
            >
              {question.passage_text}
            </div>
          </div>
        )}

        {/* Question stem */}
        <div
          style={{
            ...INTER, fontSize: 16, lineHeight: 1.55,
            color: C.ink, marginBottom: 20, whiteSpace: "pre-wrap",
          }}
        >
          {question.text}
        </div>

        {/* Options */}
        {isMcq ? (
          <div className="flex flex-col" style={{ gap: 8 }}>
            {question.options!.map((opt, i) => {
              const letter = String.fromCharCode(65 + i)
              const selected = answer === letter
              return (
                <button
                  key={i}
                  onClick={() => onAnswerChange(letter)}
                  className="flex items-start gap-3 text-left"
                  style={{
                    padding: "11px 14px",
                    border: `1px solid ${selected ? C.accent : C.rule}`,
                    background: selected ? C.accentSoft : C.surface,
                    borderRadius: 4,
                  }}
                >
                  <span
                    className="flex-shrink-0 inline-flex items-center justify-center"
                    style={{
                      ...MONO, width: 22, height: 22, borderRadius: 11,
                      fontSize: 11,
                      background: selected ? C.accent : C.surface2,
                      color: selected ? C.bg : C.inkSoft,
                    }}
                  >
                    {letter}
                  </span>
                  <span
                    style={{
                      ...INTER, fontSize: 14, lineHeight: 1.5,
                      color: selected ? C.ink : C.inkSoft,
                    }}
                  >
                    {opt.replace(/^\s*[A-E][.)]\s*/, "")}
                  </span>
                </button>
              )
            })}
          </div>
        ) : (
          <textarea
            value={answer}
            onChange={(e) => onAnswerChange(e.target.value)}
            placeholder="Type your answer…"
            rows={6}
            style={{
              ...INTER, width: "100%",
              padding: "12px 14px", fontSize: 14, lineHeight: 1.55,
              border: `1px solid ${C.rule}`, borderRadius: 4,
              background: C.surface, color: C.ink, resize: "vertical",
              minHeight: 100,
            }}
          />
        )}
      </div>
    </div>
  )
}
