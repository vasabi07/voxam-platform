"use client"

/**
 * Text mock exam — setup page.
 *
 * One-shot form to pick a document, set duration / question count / mix,
 * then create the QP + session and redirect to the runner. The page polls
 * QuestionPaper.status until READY before creating the session, so the
 * runner can always assume questions exist on first render.
 *
 * Styling follows the chat page (`/workspace/chat`): theme-workspace
 * tokens, monospace labels, sunken/raised paper cards. No shadcn Dialog —
 * this is a real page, not a modal.
 */

import { useState, useEffect, useMemo } from "react"
import { useRouter } from "next/navigation"
import { toast } from "sonner"
import Link from "next/link"
import { Loader2, FileText, ChevronLeft } from "lucide-react"
import {
  createQuestionPaper,
  updateQuestionPaperStatus,
  createExamSession,
  getUserDocuments,
} from "../../examlist/actions"
import { useSession } from "@/lib/auth-client"

type Doc = { id: string; title: string }

const DIFFICULTIES = ["basic", "intermediate", "advanced"] as const
const QUESTION_TYPES = [
  { value: "multiple_choice", label: "MCQ" },
  { value: "short_answer", label: "Short answer" },
  { value: "long_answer", label: "Long answer" },
  { value: "true_false", label: "True/False" },
] as const
const BLOOM_LEVELS = [
  { value: "remember", label: "Remember" },
  { value: "understand", label: "Understand" },
  { value: "apply", label: "Apply" },
  { value: "analyze", label: "Analyze" },
  { value: "evaluate", label: "Evaluate" },
] as const

export default function TextExamSetupPage() {
  const router = useRouter()
  const { data: session } = useSession()

  const [docs, setDocs] = useState<Doc[]>([])
  const [docsLoading, setDocsLoading] = useState(true)

  const [form, setForm] = useState({
    documentId: "",
    duration: 30,
    numQuestions: 15,
    difficulty: ["basic", "intermediate", "advanced"] as string[],
    questionTypes: ["multiple_choice", "short_answer"] as string[],
    bloomLevels: ["remember", "understand", "apply", "analyze"] as string[],
    typeOfQp: "regular",
  })

  const [submitting, setSubmitting] = useState(false)
  const [phase, setPhase] = useState<"idle" | "creating-qp" | "generating" | "starting">("idle")

  useEffect(() => {
    let cancelled = false
    async function load() {
      const r = await getUserDocuments()
      if (cancelled) return
      if (r.success && r.documents) setDocs(r.documents as Doc[])
      setDocsLoading(false)
    }
    load()
    return () => {
      cancelled = true
    }
  }, [])

  const toggleArr = (key: keyof typeof form, value: string) => {
    setForm((f) => {
      const arr = (f[key] as string[]) || []
      const next = arr.includes(value) ? arr.filter((x) => x !== value) : [...arr, value]
      return { ...f, [key]: next.length ? next : arr } as typeof f
    })
  }

  const docTitle = useMemo(
    () => docs.find((d) => d.id === form.documentId)?.title,
    [docs, form.documentId]
  )

  const canSubmit =
    !!form.documentId &&
    form.duration >= 5 &&
    form.numQuestions >= 1 &&
    form.difficulty.length > 0 &&
    form.questionTypes.length > 0 &&
    form.bloomLevels.length > 0

  const handleStart = async () => {
    if (!session?.user?.id) {
      toast.error("Not signed in")
      return
    }
    if (!canSubmit) return

    setSubmitting(true)
    try {
      setPhase("creating-qp")
      const qpResult = await createQuestionPaper({
        documentId: form.documentId,
        duration: form.duration,
        numQuestions: form.numQuestions,
        typeOfQp: form.typeOfQp,
        difficulty: form.difficulty,
        bloomLevel: form.bloomLevels,
        questionTypes: form.questionTypes,
      })
      if (!qpResult.success || !qpResult.questionPaper) {
        throw new Error("Could not create question paper record")
      }
      const qpId = qpResult.questionPaper.id

      await updateQuestionPaperStatus(qpId, "PROCESSING")

      setPhase("generating")
      const accessToken = session.session?.access_token
      if (!accessToken) throw new Error("No auth token")

      const apiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
      const genRes = await fetch(`${apiUrl}/create-qp`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${accessToken}`,
        },
        body: JSON.stringify({
          qp_id: qpId,
          document_id: form.documentId,
          duration: form.duration,
          num_questions: form.numQuestions,
          difficulty_levels: form.difficulty,
          question_types: form.questionTypes,
          bloom_levels: form.bloomLevels,
          type_of_qp: form.typeOfQp,
        }),
      })
      if (!genRes.ok) {
        await updateQuestionPaperStatus(qpId, "FAILED")
        throw new Error("QP generation failed")
      }
      const genData = await genRes.json()
      if (genData.error) {
        await updateQuestionPaperStatus(qpId, "FAILED")
        throw new Error(genData.error)
      }

      setPhase("starting")
      const threadId = `thread_text_${Date.now()}_${Math.random().toString(36).slice(2)}`
      const sessionResult = await createExamSession({
        documentId: form.documentId,
        questionPaperId: qpId,
        threadId,
        mode: "EXAM",
        interface: "TEXT",
      })
      if (!sessionResult.success || !sessionResult.examSession) {
        throw new Error("Could not create exam session")
      }

      router.push(`/workspace/text-exam/${sessionResult.examSession.id}?qp=${qpId}&thread=${threadId}`)
    } catch (e) {
      console.error(e)
      toast.error(e instanceof Error ? e.message : "Could not start exam")
      setPhase("idle")
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div
      className="theme-workspace flex flex-col w-full min-h-full"
      style={{ background: "var(--ws-paper)" }}
    >
      <div
        className="flex items-center gap-2"
        style={{
          height: 44,
          padding: "0 24px",
          borderBottom: "1px solid var(--ws-rule)",
          background: "var(--ws-paper-raised)",
          fontSize: 13,
          color: "var(--ws-ink-soft)",
        }}
      >
        <Link
          href="/workspace/examlist"
          className="flex items-center gap-1.5"
          style={{ color: "var(--ws-ink-faint)" }}
        >
          <ChevronLeft className="w-3.5 h-3.5" />
          Exams
        </Link>
        <span style={{ color: "var(--ws-ink-ghost)" }}>/</span>
        <span style={{ color: "var(--ws-ink)", fontWeight: 500 }}>New text mock</span>
      </div>

      <div className="flex-1 overflow-auto">
        <div
          className="mx-auto"
          style={{ maxWidth: 720, padding: "32px 24px 64px" }}
        >
          <div style={{ marginBottom: 24 }}>
            <h1
              className="ws-serif"
              style={{ fontSize: 28, color: "var(--ws-ink)", fontWeight: 600, letterSpacing: "-0.01em" }}
            >
              Text mock exam
            </h1>
            <p
              className="ws-mono"
              style={{ fontSize: 12, color: "var(--ws-ink-faint)", marginTop: 6 }}
            >
              written, timed, auto-graded. no voice.
            </p>
          </div>

          <Section label="document">
            {docsLoading ? (
              <div className="ws-mono" style={{ fontSize: 12, color: "var(--ws-ink-faint)" }}>
                loading documents…
              </div>
            ) : docs.length === 0 ? (
              <div className="ws-mono" style={{ fontSize: 12, color: "var(--ws-ink-faint)" }}>
                no ready documents.{" "}
                <Link href="/workspace/documents" style={{ color: "var(--ws-accent-ink)" }}>
                  upload one
                </Link>{" "}
                first.
              </div>
            ) : (
              <div className="flex flex-col" style={{ gap: 6 }}>
                {docs.map((d) => {
                  const active = d.id === form.documentId
                  return (
                    <button
                      key={d.id}
                      type="button"
                      onClick={() => setForm((f) => ({ ...f, documentId: d.id }))}
                      className="flex items-center gap-2 text-left"
                      style={{
                        padding: "10px 12px",
                        borderRadius: 4,
                        border: active
                          ? "1px solid var(--ws-accent)"
                          : "1px solid var(--ws-rule)",
                        background: active ? "var(--ws-accent-soft)" : "var(--ws-paper-raised)",
                        color: active ? "var(--ws-accent-ink)" : "var(--ws-ink)",
                        fontSize: 13,
                      }}
                    >
                      <FileText className="w-3.5 h-3.5" style={{ opacity: 0.7 }} />
                      <span className="truncate">{d.title}</span>
                    </button>
                  )
                })}
              </div>
            )}
          </Section>

          <Section label="length">
            <div className="grid grid-cols-2 gap-4">
              <NumField
                label="duration (minutes)"
                value={form.duration}
                min={5}
                max={180}
                onChange={(v) => setForm((f) => ({ ...f, duration: v }))}
              />
              <NumField
                label="questions"
                value={form.numQuestions}
                min={1}
                max={50}
                onChange={(v) => setForm((f) => ({ ...f, numQuestions: v }))}
              />
            </div>
          </Section>

          <Section label="difficulty">
            <Chips
              items={DIFFICULTIES.map((d) => ({ value: d, label: d }))}
              selected={form.difficulty}
              onToggle={(v) => toggleArr("difficulty", v)}
            />
          </Section>

          <Section label="question types">
            <Chips
              items={[...QUESTION_TYPES]}
              selected={form.questionTypes}
              onToggle={(v) => toggleArr("questionTypes", v)}
            />
          </Section>

          <Section label="bloom levels">
            <Chips
              items={[...BLOOM_LEVELS]}
              selected={form.bloomLevels}
              onToggle={(v) => toggleArr("bloomLevels", v)}
            />
          </Section>

          <div
            className="flex items-center justify-between"
            style={{
              marginTop: 24,
              padding: "16px 16px",
              borderTop: "1px solid var(--ws-rule)",
            }}
          >
            <div className="ws-mono" style={{ fontSize: 11, color: "var(--ws-ink-faint)" }}>
              {docTitle ? (
                <>
                  {form.numQuestions} questions · {form.duration} min · {docTitle}
                </>
              ) : (
                "select a document to continue"
              )}
            </div>
            <button
              type="button"
              disabled={!canSubmit || submitting}
              onClick={handleStart}
              className="flex items-center gap-2 disabled:opacity-40 disabled:cursor-not-allowed"
              style={{
                padding: "8px 16px",
                fontSize: 13,
                fontWeight: 500,
                background: "var(--ws-ink)",
                color: "var(--ws-paper)",
                borderRadius: 4,
              }}
            >
              {submitting ? (
                <>
                  <Loader2 className="w-3.5 h-3.5 animate-spin" />
                  <span>
                    {phase === "creating-qp" && "preparing…"}
                    {phase === "generating" && "generating questions…"}
                    {phase === "starting" && "starting…"}
                  </span>
                </>
              ) : (
                "start mock exam"
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

function Section({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div style={{ marginBottom: 20 }}>
      <div
        className="ws-mono"
        style={{
          fontSize: 10,
          color: "var(--ws-ink-faint)",
          letterSpacing: "0.12em",
          textTransform: "uppercase",
          marginBottom: 8,
        }}
      >
        {label}
      </div>
      {children}
    </div>
  )
}

function NumField({
  label,
  value,
  min,
  max,
  onChange,
}: {
  label: string
  value: number
  min: number
  max: number
  onChange: (v: number) => void
}) {
  return (
    <label className="flex flex-col" style={{ gap: 6 }}>
      <span className="ws-mono" style={{ fontSize: 11, color: "var(--ws-ink-faint)" }}>
        {label}
      </span>
      <input
        type="number"
        value={value}
        min={min}
        max={max}
        onChange={(e) => onChange(parseInt(e.target.value || "0", 10))}
        style={{
          padding: "8px 10px",
          fontSize: 14,
          border: "1px solid var(--ws-rule)",
          borderRadius: 4,
          background: "var(--ws-paper-raised)",
          color: "var(--ws-ink)",
        }}
      />
    </label>
  )
}

function Chips({
  items,
  selected,
  onToggle,
}: {
  items: { value: string; label: string }[]
  selected: string[]
  onToggle: (v: string) => void
}) {
  return (
    <div className="flex flex-wrap" style={{ gap: 6 }}>
      {items.map((item) => {
        const active = selected.includes(item.value)
        return (
          <button
            key={item.value}
            type="button"
            onClick={() => onToggle(item.value)}
            style={{
              padding: "5px 10px",
              fontSize: 12,
              borderRadius: 999,
              border: active
                ? "1px solid var(--ws-accent)"
                : "1px solid var(--ws-rule)",
              background: active ? "var(--ws-accent-soft)" : "var(--ws-paper-raised)",
              color: active ? "var(--ws-accent-ink)" : "var(--ws-ink-soft)",
            }}
          >
            {item.label}
          </button>
        )
      })}
    </div>
  )
}
