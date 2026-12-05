"use client"

/**
 * /workspace/examlist ("/exams" in the nav): the student's workspace exams.
 *
 * Upcoming = scheduled, or in progress and started in the last 3 hours (can be rejoined). Past = completed, or
 * left unfinished (abandoned, or in progress for over 3 hours). New exams are created with the shared
 * CreateExamDialog and started with startExam(), the same code the document page and chat use.
 *
 * URL parameters: ?doc=<id> opens the create dialog with that document chosen; ?qp=<id> starts an exam on that
 * ready question paper (the document page's paper list links here).
 */
import { useEffect, useState } from "react"
import Link from "next/link"
import { toast } from "sonner"
import { Button } from "@/components/ui/button"
import { CreateExamDialog } from "@/components/exam/CreateExamDialog"
import { PageHeader } from "@/components/workspace/PageHeader"
import { startExam } from "@/lib/exam/start-exam"
import { getScheduledExams, getInProgressExams, getCompletedExams, getUserDocuments, cancelExamSession } from "./actions"

type Document = { id: string; title: string }

type Exam = {
  id: string
  documentId: string
  document?: { title: string } | null
  questionPaper?: { id: string; status: string; numQuestions: number; duration: number } | null
  questionPaperId?: string | null
  threadId?: string | null
  createdAt: Date
  startedAt?: Date | null
  endedAt?: Date | null
  status: string
  mode: string
  language?: string | null
  report?: { id: string; score?: number | null; grade?: string | null } | null
}

const STALE_MS = 3 * 60 * 60 * 1000

function examTitle(e: Exam) {
  const kind = e.mode === "LEARN" ? "Learn session" : "Exam"
  const qp = e.questionPaper
  return {
    title: e.document?.title || "Untitled document",
    detail: `${kind}${qp ? ` · ${qp.numQuestions} questions · ${qp.duration} min` : ""}`,
  }
}

function when(d?: Date | null) {
  if (!d) return "-"
  return new Date(d).toLocaleString("en-IN", { day: "numeric", month: "short", year: "numeric", hour: "numeric", minute: "2-digit" })
}

export default function ExamListPage() {
  const [tab, setTab] = useState<"upcoming" | "past">("upcoming")
  const [loading, setLoading] = useState(true)
  const [documents, setDocuments] = useState<Document[]>([])
  const [upcoming, setUpcoming] = useState<Exam[]>([])
  const [past, setPast] = useState<Exam[]>([])
  const [busy, setBusy] = useState<string | null>(null)
  const [dialogOpen, setDialogOpen] = useState(false)
  const [initialDocumentId, setInitialDocumentId] = useState<string | undefined>()
  const [paramsHandled, setParamsHandled] = useState(false)
  // Unfinished sessions (left mid-exam, or never connected) are hidden from Past unless asked for: there were
  // 31 old beta sessions burying the real history.
  const [showUnfinished, setShowUnfinished] = useState(false)

  const load = async () => {
    setLoading(true)
    try {
      const [docs, scheduled, inProgress, done] = await Promise.all([
        getUserDocuments(), getScheduledExams(), getInProgressExams(), getCompletedExams(),
      ])
      if (docs.success && docs.documents) setDocuments(docs.documents)
      const now = Date.now()
      const live = (inProgress.sessions || []).filter((s) => s.startedAt && now - new Date(s.startedAt).getTime() < STALE_MS)
      const stale = (inProgress.sessions || []).filter((s) => !s.startedAt || now - new Date(s.startedAt).getTime() >= STALE_MS)
      setUpcoming([...(scheduled.sessions || []), ...live] as Exam[])
      setPast([...(done.sessions || []), ...stale] as Exam[])
    } catch (error) {
      console.error("Error loading exams:", error)
      toast.error("Could not load your exams")
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => { load() }, [])

  // ?doc=<id>: open the create dialog for that document. ?qp=<id>: start an exam on that ready paper.
  // window.location instead of useSearchParams, so the page needs no Suspense boundary.
  useEffect(() => {
    if (paramsHandled || loading) return
    setParamsHandled(true)
    const params = new URLSearchParams(window.location.search)
    const docId = params.get("doc")
    const qpId = params.get("qp")
    if (qpId && docId) {
      setBusy(qpId)
      startExam({ documentId: docId, qpId, mode: "exam", durationMins: 15 }).catch((e) => {
        toast.error("Could not start the exam", { description: e instanceof Error ? e.message : String(e) })
        setBusy(null)
      })
    } else if (docId && documents.some((d) => d.id === docId)) {
      setInitialDocumentId(docId)
      setDialogOpen(true)
    }
  }, [paramsHandled, loading, documents])

  const start = async (e: Exam) => {
    if (!e.questionPaperId || !e.threadId) {
      toast.error("This exam is missing its question paper. Please create a new one.")
      return
    }
    setBusy(e.id)
    try {
      await startExam({
        documentId: e.documentId,
        qpId: e.questionPaperId,
        mode: e.mode === "LEARN" ? "learn" : "exam",
        durationMins: e.questionPaper?.duration || 15,
        existingSession: { id: e.id, threadId: e.threadId },
        language: e.language || "en",
      })
    } catch (err) {
      toast.error("Could not start the exam", { description: err instanceof Error ? err.message : String(err) })
      setBusy(null)
    }
  }

  const cancel = async (e: Exam) => {
    setBusy(e.id)
    const res = await cancelExamSession(e.id)
    setBusy(null)
    if (!res.success) {
      toast.error(res.error || "Could not cancel")
      return
    }
    toast.success("Exam cancelled")
    load()
  }

  const isUnfinished = (e: Exam) => e.status === "ABANDONED" || e.status === "IN_PROGRESS"
  const unfinishedCount = past.filter(isUnfinished).length
  const finishedPast = past.filter((e) => !isUnfinished(e))
  const rows = tab === "upcoming" ? upcoming : showUnfinished ? past : finishedPast

  return (
    <div className="min-h-full" style={{ background: "var(--ws-paper)" }}>
      <PageHeader
        eyebrow="exams"
        title="Your exams"
        subtitle={loading ? "Loading..." : `${upcoming.length} upcoming · ${finishedPast.length} finished`}
        actions={<Button onClick={() => { setInitialDocumentId(undefined); setDialogOpen(true) }}>New exam</Button>}
      />

      <CreateExamDialog open={dialogOpen} onOpenChange={setDialogOpen} documents={documents} initialDocumentId={initialDocumentId} />

      <div className="px-4 pt-4 flex items-center">
        <div className="flex gap-1 w-fit" style={{ padding: 3, background: "var(--ws-paper-sunken)", borderRadius: 8, border: "1px solid var(--ws-rule)" }}>
          {(["upcoming", "past"] as const).map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className="ws-mono"
              style={{
                padding: "6px 12px", borderRadius: 5, fontSize: 11, textTransform: "uppercase", letterSpacing: "0.08em",
                fontWeight: tab === t ? 600 : 400,
                background: tab === t ? "var(--ws-paper-raised)" : "transparent",
                color: tab === t ? "var(--ws-ink)" : "var(--ws-ink-soft)",
              }}
            >
              {t} {t === "upcoming" ? upcoming.length : finishedPast.length}
            </button>
          ))}
        </div>
        {tab === "past" && unfinishedCount > 0 && (
          <label className="ws-mono inline-flex items-center gap-2 ml-3 align-middle" style={{ fontSize: 11, color: "var(--ws-ink-soft)" }}>
            <input type="checkbox" checked={showUnfinished} onChange={(ev) => setShowUnfinished(ev.target.checked)} />
            show {unfinishedCount} not finished
          </label>
        )}
      </div>

      <div className="p-4">
        <div className="overflow-hidden" style={{ border: "1px solid var(--ws-rule)", borderRadius: 10, background: "var(--ws-paper-raised)" }}>
          {loading ? (
            <div className="py-12 text-center text-sm" style={{ color: "var(--ws-ink-soft)" }}>Loading your exams...</div>
          ) : rows.length === 0 ? (
            <div className="py-12 text-center">
              <p className="text-sm" style={{ color: "var(--ws-ink)" }}>{tab === "upcoming" ? "No upcoming exams" : "No past exams yet"}</p>
              <p className="text-xs mt-1" style={{ color: "var(--ws-ink-soft)" }}>
                {tab === "upcoming" ? "Start one with New exam, or from a document in your Library." : "Finished exams and their reports appear here."}
              </p>
            </div>
          ) : (
            rows.map((e, i) => {
              const { title, detail } = examTitle(e)
              const unfinished = e.status === "ABANDONED" || e.status === "IN_PROGRESS"
              return (
                <div
                  key={e.id}
                  className="flex flex-wrap items-center justify-between gap-3 px-4 py-3"
                  style={{ borderTop: i ? "1px solid var(--ws-rule)" : undefined }}
                >
                  <div className="min-w-0">
                    <div className="truncate" style={{ fontSize: 14, fontWeight: 600, color: "var(--ws-ink)" }}>{title}</div>
                    <div className="ws-mono mt-0.5" style={{ fontSize: 11, color: "var(--ws-ink-faint)" }}>
                      {detail} · {when(e.startedAt || e.createdAt)}
                    </div>
                  </div>
                  <div className="flex items-center gap-2">
                    {tab === "upcoming" && (
                      <>
                        <Button size="sm" disabled={busy === e.id} onClick={() => start(e)}>
                          {busy === e.id ? "Starting..." : e.status === "IN_PROGRESS" ? "Rejoin" : "Start"}
                        </Button>
                        {e.status === "SCHEDULED" && (
                          <Button size="sm" variant="ghost" disabled={busy === e.id} onClick={() => cancel(e)}>Cancel</Button>
                        )}
                      </>
                    )}
                    {tab === "past" && (unfinished ? (
                      <span className="ws-mono" style={{ fontSize: 11, color: "var(--ws-ink-faint)" }}>not finished</span>
                    ) : (
                      <>
                        {e.report?.score != null && (
                          <span className="ws-mono" style={{ fontSize: 12, color: "var(--ws-ink-soft)" }}>
                            {Math.round(e.report.score)}%{e.report.grade ? ` · ${e.report.grade}` : ""}
                          </span>
                        )}
                        <Link href={`/exam/${e.id}/results`}>
                          <Button size="sm" variant="outline">{e.report ? "View report" : "Report in progress"}</Button>
                        </Link>
                      </>
                    ))}
                  </div>
                </div>
              )
            })
          )}
        </div>
      </div>
    </div>
  )
}
