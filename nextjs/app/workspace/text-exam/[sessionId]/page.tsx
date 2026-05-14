"use client"

/**
 * Text mock exam — runner.
 *
 * Loads questions via `/text-exam/start` (idempotent: refresh preserves the
 * original startedAt, so the timer is wall-clock-accurate across reloads).
 *
 * Layout: top bar with timer + submit, left palette with per-question
 * status chips, right pane with current question + answer input. Auto-save
 * to Redis on navigate. Auto-submit on timer expiry.
 *
 * Styling mirrors `/workspace/chat` — theme-workspace tokens, serif
 * for question prose, mono for meta.
 */

import { useState, useEffect, useRef, useCallback, useMemo } from "react"
import { useParams, useSearchParams, useRouter } from "next/navigation"
import { toast } from "sonner"
import Link from "next/link"
import {
  Loader2,
  Flag,
  Clock,
  Send,
  ChevronLeft,
  ChevronRight,
  X,
  Maximize2,
} from "lucide-react"
import { createClient } from "@/lib/supabase/client"

type Question = {
  question_id: string
  text: string
  question_type: string
  difficulty?: string
  bloom_level?: string
  expected_time?: number
  options?: string[]
  context?: string
  image_url?: string | null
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

export default function TextExamRunnerPage() {
  const params = useParams<{ sessionId: string }>()
  const searchParams = useSearchParams()
  const router = useRouter()

  const sessionId = params.sessionId
  const qpId = searchParams.get("qp") || ""
  const threadId = searchParams.get("thread") || ""

  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)
  const [questions, setQuestions] = useState<Question[]>([])
  const [answers, setAnswers] = useState<Record<string, string>>({})
  const [flags, setFlags] = useState<Set<string>>(new Set())
  const [current, setCurrent] = useState(0)
  const [visited, setVisited] = useState<Set<number>>(new Set([0]))

  // Wall-clock timer state. We store startedAt + duration; the visible
  // countdown is computed on each tick from real time so refresh can't
  // cheat (and CPU pauses don't drift the clock).
  const [startedAt, setStartedAt] = useState<number | null>(null)
  const [durationSec, setDurationSec] = useState<number>(0)
  const [now, setNow] = useState(Date.now())
  const [submitting, setSubmitting] = useState(false)
  const [submitted, setSubmitted] = useState(false)

  // Per-question elapsed seconds. We track when the user landed on a
  // question and add (now - landed) to the running total on every
  // navigation. Includes time spent re-reading even if the answer wasn't
  // changed.
  const timeByQid = useRef<Record<string, number>>({})
  const landedAt = useRef<number>(Date.now())
  const lastSavedRef = useRef<string>("")

  // ────────────────────────────────────────────────────────
  // Load session
  // ────────────────────────────────────────────────────────
  useEffect(() => {
    if (!sessionId || !qpId) {
      setLoadError("Missing session or QP id")
      setLoading(false)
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
        setDurationSec((json.duration_minutes || 30) * 60)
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
    return () => {
      cancelled = true
    }
  }, [sessionId, qpId])

  // ────────────────────────────────────────────────────────
  // Clock tick — drives countdown + triggers auto-submit
  // ────────────────────────────────────────────────────────
  useEffect(() => {
    const id = setInterval(() => setNow(Date.now()), 1000)
    return () => clearInterval(id)
  }, [])

  const remainingSec = useMemo(() => {
    if (!startedAt || !durationSec) return 0
    const elapsed = Math.floor((now - startedAt) / 1000)
    return Math.max(0, durationSec - elapsed)
  }, [now, startedAt, durationSec])

  // ────────────────────────────────────────────────────────
  // Persist progress (Redis). Debounced via a simple change-key check —
  // we skip network when nothing changed since the last save.
  // ────────────────────────────────────────────────────────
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
      } catch {
        // Best-effort; don't disrupt the exam.
      }
    },
    [sessionId, answers, flags]
  )

  // Background save every 20s as a safety net for users who type for a
  // long time on one question without navigating.
  useEffect(() => {
    if (loading || submitted) return
    const id = setInterval(() => saveProgress(current), 20_000)
    return () => clearInterval(id)
  }, [loading, submitted, current, saveProgress])

  // ────────────────────────────────────────────────────────
  // Time-on-question tracker — accumulate elapsed seconds when leaving.
  // ────────────────────────────────────────────────────────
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
      setVisited((v) => {
        if (v.has(idx)) return v
        const next = new Set(v)
        next.add(idx)
        return next
      })
      setCurrent(idx)
    },
    [current, questions.length, stashTimeOnLeave, saveProgress]
  )

  // ────────────────────────────────────────────────────────
  // Submit
  // ────────────────────────────────────────────────────────
  const submit = useCallback(
    async (auto: boolean) => {
      if (submitting || submitted) return
      // Make sure we've credited time on the question currently visible.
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

  // Auto-submit when timer hits zero. Guard against double-fire by
  // requiring startedAt to be set AND we haven't already submitted.
  const autoSubmittedRef = useRef(false)
  useEffect(() => {
    if (loading || submitted || !startedAt) return
    if (remainingSec === 0 && !autoSubmittedRef.current) {
      autoSubmittedRef.current = true
      submit(true)
    }
  }, [remainingSec, loading, submitted, startedAt, submit])

  // ────────────────────────────────────────────────────────
  // Render
  // ────────────────────────────────────────────────────────
  if (loading) {
    return (
      <div
        className="theme-workspace flex items-center justify-center w-full h-full"
        style={{ background: "var(--ws-paper)" }}
      >
        <div className="flex flex-col items-center" style={{ gap: 10, color: "var(--ws-ink-faint)" }}>
          <Loader2 className="w-5 h-5 animate-spin" />
          <div className="ws-mono" style={{ fontSize: 12 }}>
            loading exam…
          </div>
        </div>
      </div>
    )
  }

  if (loadError) {
    return (
      <div
        className="theme-workspace flex items-center justify-center w-full h-full"
        style={{ background: "var(--ws-paper)" }}
      >
        <div
          className="flex flex-col items-center gap-3"
          style={{ color: "var(--ws-ink-soft)", fontSize: 13 }}
        >
          <div className="ws-mono" style={{ color: "var(--ws-ink-faint)", fontSize: 11 }}>
            could not start exam
          </div>
          <div>{loadError}</div>
          <Link
            href="/workspace/examlist"
            style={{ color: "var(--ws-accent-ink)", fontSize: 12 }}
          >
            ← Back to exams
          </Link>
        </div>
      </div>
    )
  }

  const q = questions[current]

  return (
    <div
      className="theme-workspace flex flex-col w-full h-full"
      style={{ background: "var(--ws-paper)" }}
    >
      <TopBar
        questionsTotal={questions.length}
        answeredCount={Object.values(answers).filter((v) => v && v.trim()).length}
        remainingSec={remainingSec}
        onSubmit={() => {
          if (confirm("Submit your exam? You can't change answers after submitting.")) {
            submit(false)
          }
        }}
        submitting={submitting}
      />

      <div className="flex-1 min-h-0 flex">
        <Palette
          questions={questions}
          current={current}
          answers={answers}
          flags={flags}
          visited={visited}
          onJump={goTo}
        />

        <div className="flex-1 min-w-0 flex flex-col" style={{ background: "var(--ws-paper)" }}>
          <QuestionPane
            index={current}
            total={questions.length}
            question={q}
            answer={answers[q.question_id] || ""}
            flagged={flags.has(q.question_id)}
            onAnswerChange={(val) =>
              setAnswers((a) => ({ ...a, [q.question_id]: val }))
            }
            onToggleFlag={() => {
              setFlags((s) => {
                const next = new Set(s)
                if (next.has(q.question_id)) next.delete(q.question_id)
                else next.add(q.question_id)
                return next
              })
            }}
          />

          <div
            className="flex items-center justify-between"
            style={{
              padding: "12px 24px",
              borderTop: "1px solid var(--ws-rule)",
              background: "var(--ws-paper-raised)",
            }}
          >
            <button
              onClick={() => goTo(current - 1)}
              disabled={current === 0}
              className="flex items-center gap-1.5 disabled:opacity-30"
              style={{ fontSize: 12, color: "var(--ws-ink-soft)" }}
            >
              <ChevronLeft className="w-3.5 h-3.5" />
              Previous
            </button>
            <div className="ws-mono" style={{ fontSize: 11, color: "var(--ws-ink-faint)" }}>
              {current + 1} / {questions.length}
            </div>
            <button
              onClick={() => goTo(current + 1)}
              disabled={current >= questions.length - 1}
              className="flex items-center gap-1.5 disabled:opacity-30"
              style={{ fontSize: 12, color: "var(--ws-ink-soft)" }}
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

// ────────────────────────────────────────────────────────
// Top bar
// ────────────────────────────────────────────────────────
function TopBar({
  questionsTotal,
  answeredCount,
  remainingSec,
  onSubmit,
  submitting,
}: {
  questionsTotal: number
  answeredCount: number
  remainingSec: number
  onSubmit: () => void
  submitting: boolean
}) {
  const mm = Math.floor(remainingSec / 60)
  const ss = remainingSec % 60
  const warning = remainingSec > 0 && remainingSec < 300 // <5 min
  return (
    <div
      className="flex items-center justify-between"
      style={{
        height: 48,
        padding: "0 20px",
        borderBottom: "1px solid var(--ws-rule)",
        background: "var(--ws-paper-raised)",
      }}
    >
      <div
        className="ws-mono"
        style={{
          fontSize: 11,
          color: "var(--ws-ink-faint)",
          letterSpacing: "0.12em",
          textTransform: "uppercase",
        }}
      >
        text mock exam
      </div>

      <div className="flex items-center gap-5">
        <div
          className="flex items-center gap-1.5 ws-mono"
          style={{
            fontSize: 12,
            color: warning ? "#b45309" : "var(--ws-ink)",
            fontWeight: warning ? 600 : 500,
          }}
        >
          <Clock className="w-3.5 h-3.5" />
          {String(mm).padStart(2, "0")}:{String(ss).padStart(2, "0")}
        </div>

        <div className="ws-mono" style={{ fontSize: 11, color: "var(--ws-ink-soft)" }}>
          {answeredCount}/{questionsTotal} answered
        </div>

        <button
          onClick={onSubmit}
          disabled={submitting}
          className="flex items-center gap-1.5 disabled:opacity-50"
          style={{
            padding: "6px 14px",
            fontSize: 12,
            fontWeight: 500,
            background: "var(--ws-ink)",
            color: "var(--ws-paper)",
            borderRadius: 4,
          }}
        >
          {submitting ? (
            <Loader2 className="w-3 h-3 animate-spin" />
          ) : (
            <Send className="w-3 h-3" />
          )}
          {submitting ? "Submitting…" : "Submit"}
        </button>
      </div>
    </div>
  )
}

// ────────────────────────────────────────────────────────
// Palette — question status chips
// ────────────────────────────────────────────────────────
function Palette({
  questions,
  current,
  answers,
  flags,
  visited,
  onJump,
}: {
  questions: Question[]
  current: number
  answers: Record<string, string>
  flags: Set<string>
  visited: Set<number>
  onJump: (i: number) => void
}) {
  return (
    <aside
      className="hidden md:flex flex-col flex-shrink-0"
      style={{
        width: 220,
        background: "var(--ws-paper-raised)",
        borderRight: "1px solid var(--ws-rule)",
      }}
    >
      <div style={{ padding: "14px 16px", borderBottom: "1px solid var(--ws-rule)" }}>
        <div
          className="ws-mono"
          style={{
            fontSize: 10,
            color: "var(--ws-ink-faint)",
            letterSpacing: "0.12em",
            textTransform: "uppercase",
          }}
        >
          questions
        </div>
      </div>

      <div className="flex-1 overflow-auto" style={{ padding: "12px 12px" }}>
        <div className="grid grid-cols-5" style={{ gap: 6 }}>
          {questions.map((qq, i) => {
            const isCurrent = i === current
            const answered = !!(answers[qq.question_id] && answers[qq.question_id].trim())
            const flagged = flags.has(qq.question_id)
            const seen = visited.has(i)

            const bg = isCurrent
              ? "var(--ws-ink)"
              : flagged
              ? "#fef3c7" // amber-100
              : answered
              ? "var(--ws-accent-soft)"
              : seen
              ? "var(--ws-paper-sunken)"
              : "var(--ws-paper-raised)"
            const color = isCurrent
              ? "var(--ws-paper)"
              : flagged
              ? "#92400e" // amber-800
              : answered
              ? "var(--ws-accent-ink)"
              : "var(--ws-ink-soft)"
            const border = isCurrent
              ? "1px solid var(--ws-ink)"
              : "1px solid var(--ws-rule)"

            return (
              <button
                key={qq.question_id}
                onClick={() => onJump(i)}
                className="ws-mono"
                style={{
                  fontSize: 11,
                  height: 30,
                  borderRadius: 3,
                  background: bg,
                  color,
                  border,
                  fontWeight: isCurrent ? 600 : 400,
                }}
                title={
                  flagged
                    ? "Flagged for review"
                    : answered
                    ? "Answered"
                    : seen
                    ? "Seen, no answer"
                    : "Not visited"
                }
              >
                {i + 1}
              </button>
            )
          })}
        </div>

        <div
          className="ws-mono"
          style={{
            marginTop: 16,
            fontSize: 10,
            color: "var(--ws-ink-faint)",
            lineHeight: 1.7,
          }}
        >
          <LegendDot color="var(--ws-accent-soft)" label="answered" />
          <LegendDot color="#fef3c7" label="flagged" />
          <LegendDot color="var(--ws-paper-sunken)" label="seen" />
          <LegendDot color="var(--ws-paper-raised)" label="unvisited" bordered />
        </div>
      </div>
    </aside>
  )
}

function LegendDot({
  color,
  label,
  bordered,
}: {
  color: string
  label: string
  bordered?: boolean
}) {
  return (
    <div className="flex items-center gap-2" style={{ marginBottom: 2 }}>
      <span
        style={{
          display: "inline-block",
          width: 10,
          height: 10,
          background: color,
          border: bordered ? "1px solid var(--ws-rule)" : "none",
          borderRadius: 2,
        }}
      />
      <span>{label}</span>
    </div>
  )
}

// ────────────────────────────────────────────────────────
// Question pane
// ────────────────────────────────────────────────────────
function QuestionPane({
  index,
  total,
  question,
  answer,
  flagged,
  onAnswerChange,
  onToggleFlag,
}: {
  index: number
  total: number
  question: Question
  answer: string
  flagged: boolean
  onAnswerChange: (v: string) => void
  onToggleFlag: () => void
}) {
  const [imageExpanded, setImageExpanded] = useState(false)
  const isMcq = question.question_type === "multiple_choice" && Array.isArray(question.options) && question.options.length > 0
  const isTF = question.question_type === "true_false"

  return (
    <div className="flex-1 min-h-0 overflow-auto" style={{ padding: "24px 32px 32px" }}>
      <div className="max-w-3xl mx-auto">
        <div
          className="flex items-center justify-between"
          style={{ marginBottom: 16 }}
        >
          <div
            className="ws-mono"
            style={{
              fontSize: 10,
              letterSpacing: "0.12em",
              textTransform: "uppercase",
              color: "var(--ws-ink-faint)",
            }}
          >
            question {index + 1} of {total}
            {question.difficulty && (
              <span style={{ marginLeft: 12, color: "var(--ws-ink-ghost)" }}>
                · {question.difficulty}
              </span>
            )}
            {question.bloom_level && (
              <span style={{ marginLeft: 8, color: "var(--ws-ink-ghost)" }}>
                · {question.bloom_level}
              </span>
            )}
          </div>

          <button
            onClick={onToggleFlag}
            className="flex items-center gap-1.5 ws-mono"
            style={{
              fontSize: 11,
              padding: "4px 10px",
              borderRadius: 4,
              border: "1px solid var(--ws-rule)",
              background: flagged ? "#fef3c7" : "transparent",
              color: flagged ? "#92400e" : "var(--ws-ink-soft)",
            }}
          >
            <Flag className="w-3 h-3" />
            {flagged ? "flagged" : "flag for review"}
          </button>
        </div>

        {question.passage_text && (
          <div
            className="ws-serif"
            style={{
              padding: "16px 18px",
              background: "var(--ws-paper-sunken)",
              border: "1px solid var(--ws-rule)",
              borderRadius: 4,
              fontSize: 14,
              lineHeight: 1.65,
              color: "var(--ws-ink)",
              marginBottom: 20,
              whiteSpace: "pre-wrap",
            }}
          >
            {question.passage_chapter && (
              <div
                className="ws-mono"
                style={{
                  fontSize: 10,
                  color: "var(--ws-ink-faint)",
                  letterSpacing: "0.1em",
                  textTransform: "uppercase",
                  marginBottom: 8,
                }}
              >
                {question.passage_chapter}
                {question.passage_section ? ` · ${question.passage_section}` : ""}
              </div>
            )}
            {question.passage_text}
          </div>
        )}

        {question.image_url && (
          <div style={{ marginBottom: 20 }}>
            <button
              onClick={() => setImageExpanded(true)}
              className="block w-full"
              style={{
                border: "1px solid var(--ws-rule)",
                borderRadius: 4,
                overflow: "hidden",
                background: "var(--ws-paper-sunken)",
                position: "relative",
              }}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={question.image_url}
                alt="Question figure"
                style={{
                  display: "block",
                  maxHeight: 360,
                  width: "100%",
                  objectFit: "contain",
                }}
              />
              <span
                className="absolute top-2 right-2 flex items-center gap-1 ws-mono"
                style={{
                  fontSize: 9,
                  padding: "3px 6px",
                  background: "rgba(0,0,0,0.55)",
                  color: "#fff",
                  borderRadius: 3,
                }}
              >
                <Maximize2 className="w-2.5 h-2.5" />
                expand
              </span>
            </button>
          </div>
        )}

        <div
          className="ws-serif"
          style={{
            fontSize: 17,
            lineHeight: 1.55,
            color: "var(--ws-ink)",
            marginBottom: 20,
            whiteSpace: "pre-wrap",
          }}
        >
          {question.text}
        </div>

        {/* Answer input */}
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
                    border: selected
                      ? "1px solid var(--ws-accent)"
                      : "1px solid var(--ws-rule)",
                    background: selected ? "var(--ws-accent-soft)" : "var(--ws-paper-raised)",
                    borderRadius: 4,
                  }}
                >
                  <span
                    className="ws-mono flex-shrink-0"
                    style={{
                      width: 22,
                      height: 22,
                      borderRadius: 11,
                      display: "inline-flex",
                      alignItems: "center",
                      justifyContent: "center",
                      fontSize: 11,
                      background: selected ? "var(--ws-accent-ink)" : "var(--ws-paper-sunken)",
                      color: selected ? "var(--ws-paper)" : "var(--ws-ink-soft)",
                    }}
                  >
                    {letter}
                  </span>
                  <span
                    className="ws-serif"
                    style={{
                      fontSize: 14,
                      lineHeight: 1.5,
                      color: selected ? "var(--ws-accent-ink)" : "var(--ws-ink)",
                    }}
                  >
                    {opt.replace(/^\s*[A-E][.)]\s*/, "")}
                  </span>
                </button>
              )
            })}
          </div>
        ) : isTF ? (
          <div className="flex gap-3">
            {["True", "False"].map((tf) => {
              const selected = answer === tf
              return (
                <button
                  key={tf}
                  onClick={() => onAnswerChange(tf)}
                  style={{
                    padding: "10px 24px",
                    fontSize: 13,
                    border: selected
                      ? "1px solid var(--ws-accent)"
                      : "1px solid var(--ws-rule)",
                    background: selected ? "var(--ws-accent-soft)" : "var(--ws-paper-raised)",
                    color: selected ? "var(--ws-accent-ink)" : "var(--ws-ink)",
                    borderRadius: 4,
                  }}
                >
                  {tf}
                </button>
              )
            })}
          </div>
        ) : (
          <textarea
            value={answer}
            onChange={(e) => onAnswerChange(e.target.value)}
            placeholder="Type your answer…"
            rows={question.question_type === "long_answer" ? 9 : 4}
            className="ws-serif w-full"
            style={{
              padding: "12px 14px",
              fontSize: 14,
              lineHeight: 1.55,
              border: "1px solid var(--ws-rule)",
              borderRadius: 4,
              background: "var(--ws-paper-raised)",
              color: "var(--ws-ink)",
              resize: "vertical",
              minHeight: 100,
            }}
          />
        )}
      </div>

      {imageExpanded && question.image_url && (
        <div
          className="fixed inset-0 flex items-center justify-center"
          style={{ background: "rgba(0,0,0,0.85)", zIndex: 50 }}
          onClick={() => setImageExpanded(false)}
        >
          <button
            onClick={() => setImageExpanded(false)}
            className="absolute top-4 right-4"
            style={{ color: "#fff" }}
            aria-label="Close"
          >
            <X className="w-6 h-6" />
          </button>
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={question.image_url}
            alt="Question figure"
            style={{ maxWidth: "92vw", maxHeight: "92vh", objectFit: "contain" }}
          />
        </div>
      )}
    </div>
  )
}
