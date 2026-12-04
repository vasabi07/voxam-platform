"use client"

/**
 * /workspace/documents/[id]: one document in the library.
 *
 * Everything you can do with the document starts here and stays here: Chat opens a chat scoped to it; Start exam
 * and Learn open the shared CreateExamDialog for this document (no document step, no detour through the exam
 * list); a ready question paper can be started directly; finished exams link to their report.
 */
import { useState, useEffect, useTransition } from "react"
import { useParams, useRouter } from "next/navigation"
import Link from "next/link"
import { ArrowLeft, Trash2, RotateCcw, MessageSquare, PlayCircle, BookOpen, Loader2 } from "lucide-react"
import { toast } from "sonner"
import { getDocumentDetails, deleteDocument, retryDocument } from "@/app/actions/document"
import { Button } from "@/components/ui/button"
import { PageHeader } from "@/components/workspace/PageHeader"
import { CreateExamDialog } from "@/components/exam/CreateExamDialog"
import { startExam, type ExamMode } from "@/lib/exam/start-exam"

type DocumentStatus = "PENDING" | "PROCESSING" | "READY" | "FAILED"
type ExamStatus = "SCHEDULED" | "IN_PROGRESS" | "COMPLETED" | "ABANDONED"
type QPStatus = "PENDING" | "PROCESSING" | "READY" | "FAILED"

type DocumentDetails = {
  id: string
  title: string
  fileName: string | null
  fileSize: number | null
  mimeType: string | null
  status: DocumentStatus
  createdAt: Date
  pageCount: number | null
  questionPapers: {
    id: string
    status: QPStatus
    duration: number
    numQuestions: number
    difficulty: string[]
    questionTypes: string[]
    createdAt: Date
  }[]
  examSessions: {
    id: string
    mode: string
    status: ExamStatus
    startedAt: Date | null
    endedAt: Date | null
    createdAt: Date
    questionPaper: { id: string; numQuestions: number; duration: number }
    report: { id: string; score: number; grade: string } | null
  }[]
  learnSessions: {
    id: string
    title: string
    status: string
    topicsCompleted: number
    topicsPlanned: number
    overallUnderstanding: number
    createdAt: Date
    completedAt: Date | null
  }[]
}

const STATUS_LABEL: Record<DocumentStatus, { text: string; color: string }> = {
  READY: { text: "ready", color: "#059669" },
  PROCESSING: { text: "processing", color: "#d97706" },
  PENDING: { text: "queued", color: "#0284c7" },
  FAILED: { text: "failed", color: "#dc2626" },
}

function day(d: Date) {
  return new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", year: "numeric" }).format(new Date(d))
}
function dayTime(d: Date) {
  return new Intl.DateTimeFormat("en-IN", { day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }).format(new Date(d))
}

// A paper still PENDING or PROCESSING after 15 minutes was abandoned (generation takes seconds; before the
// 4 Dec fix a failed request left papers in these states for good), so say so instead of "processing".
function paperState(qp: { status: string; createdAt: Date }) {
  const stuck = (qp.status === "PENDING" || qp.status === "PROCESSING") && Date.now() - new Date(qp.createdAt).getTime() > 15 * 60 * 1000
  return stuck ? "did not finish" : qp.status.toLowerCase()
}

function Section({ label, count, children }: { label: string; count?: number; children: React.ReactNode }) {
  return (
    <section className="overflow-hidden" style={{ border: "1px solid var(--ws-rule)", borderRadius: 10, background: "var(--ws-paper-raised)" }}>
      <div
        className="ws-mono flex items-center justify-between px-4 py-2.5"
        style={{ fontSize: 11, letterSpacing: "0.1em", textTransform: "uppercase", color: "var(--ws-ink-soft)", borderBottom: "1px solid var(--ws-rule)", background: "var(--ws-paper-sunken)" }}
      >
        <span>{label}</span>
        {count !== undefined && <span style={{ color: "var(--ws-ink-faint)" }}>{count}</span>}
      </div>
      {children}
    </section>
  )
}

function Row({ title, meta, right, first }: { title: React.ReactNode; meta: React.ReactNode; right?: React.ReactNode; first?: boolean }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 px-4 py-3" style={{ borderTop: first ? undefined : "1px solid var(--ws-rule)" }}>
      <div className="min-w-0">
        <div style={{ fontSize: 14, fontWeight: 600, color: "var(--ws-ink)" }}>{title}</div>
        <div className="ws-mono mt-0.5" style={{ fontSize: 11, color: "var(--ws-ink-faint)" }}>{meta}</div>
      </div>
      {right && <div className="flex items-center gap-2">{right}</div>}
    </div>
  )
}

function Empty({ text, action }: { text: string; action?: React.ReactNode }) {
  return (
    <div className="px-4 py-8 text-center">
      <p className="text-sm" style={{ color: "var(--ws-ink-soft)" }}>{text}</p>
      {action && <div className="mt-3">{action}</div>}
    </div>
  )
}

export default function DocumentDetailsPage() {
  const params = useParams()
  const router = useRouter()
  const documentId = params.id as string

  const [document, setDocument] = useState<DocumentDetails | null>(null)
  const [loading, setLoading] = useState(true)
  const [isPending, startTransition] = useTransition()
  const [dialog, setDialog] = useState<{ open: boolean; mode: ExamMode }>({ open: false, mode: "exam" })
  const [startingQp, setStartingQp] = useState<string | null>(null)

  useEffect(() => {
    fetchDocument()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [documentId])

  async function fetchDocument() {
    setLoading(true)
    const result = await getDocumentDetails(documentId)
    if (result.success && result.document) {
      setDocument(result.document as DocumentDetails)
    } else {
      toast.error(result.error || "Document not found")
      router.push("/workspace/documents")
    }
    setLoading(false)
  }

  const handleDelete = () => {
    if (!document) return
    if (!confirm(`Delete "${document.title}"? Its chats, question papers and exams go with it. This cannot be undone.`)) return
    startTransition(async () => {
      const result = await deleteDocument(documentId)
      if (result.success) {
        toast.success("Document deleted")
        router.push("/workspace/documents")
      } else {
        toast.error(result.error || "Failed to delete document")
      }
    })
  }

  const handleRetry = () => {
    startTransition(async () => {
      const result = await retryDocument(documentId)
      if (result.success) {
        toast.success("Processing the document again")
        fetchDocument()
      } else {
        toast.error(result.error || "Failed to retry")
      }
    })
  }

  const startPaper = async (qp: DocumentDetails["questionPapers"][number]) => {
    setStartingQp(qp.id)
    try {
      await startExam({ documentId, qpId: qp.id, mode: "exam", durationMins: qp.duration })
    } catch (e) {
      toast.error("Could not start the exam", { description: e instanceof Error ? e.message : String(e) })
      setStartingQp(null)
    }
  }

  if (loading) {
    return (
      <div className="flex items-center justify-center min-h-[60vh]" style={{ background: "var(--ws-paper)" }}>
        <Loader2 className="w-7 h-7 animate-spin" style={{ color: "var(--ws-accent)" }} />
      </div>
    )
  }
  if (!document) return null

  const isReady = document.status === "READY"
  const status = STATUS_LABEL[document.status]
  const papers = document.questionPapers
  const exams = document.examSessions
  const completed = exams.filter((e) => e.status === "COMPLETED").length

  const summary = (
    <span className="ws-mono" style={{ fontSize: 12 }}>
      {document.fileName || "document"}
      {document.pageCount ? ` · ${document.pageCount} pages` : ""}
      {` · added ${day(document.createdAt)} · `}
      <span style={{ color: status.color }}>{status.text}</span>
    </span>
  )

  return (
    <div className="min-h-full" style={{ background: "var(--ws-paper)" }}>
      <div className="px-4 pt-3">
        <Link href="/workspace/documents" className="ws-mono inline-flex items-center gap-1.5" style={{ fontSize: 11, color: "var(--ws-ink-soft)" }}>
          <ArrowLeft className="w-3.5 h-3.5" /> /study
        </Link>
      </div>

      <PageHeader
        eyebrow="study · document"
        title={document.title}
        subtitle={summary}
        actions={
          <>
            {isReady && (
              <>
                <Link href={`/workspace/chat?doc=${documentId}`}>
                  <Button variant="outline" size="sm"><MessageSquare className="w-4 h-4 mr-1.5" />Chat</Button>
                </Link>
                <Button variant="outline" size="sm" onClick={() => setDialog({ open: true, mode: "learn" })}>
                  <BookOpen className="w-4 h-4 mr-1.5" />Learn
                </Button>
                <Button size="sm" onClick={() => setDialog({ open: true, mode: "exam" })}>
                  <PlayCircle className="w-4 h-4 mr-1.5" />Start exam
                </Button>
              </>
            )}
            {document.status === "FAILED" && (
              <Button variant="outline" size="sm" onClick={handleRetry} disabled={isPending}>
                <RotateCcw className="w-4 h-4 mr-1.5" />Retry
              </Button>
            )}
            <Button variant="ghost" size="sm" onClick={handleDelete} disabled={isPending} style={{ color: "#dc2626" }} aria-label="Delete document">
              <Trash2 className="w-4 h-4" />
            </Button>
          </>
        }
      />

      <CreateExamDialog
        open={dialog.open}
        onOpenChange={(open) => setDialog((d) => ({ ...d, open }))}
        lockedDocument={{ id: document.id, title: document.title }}
        initialMode={dialog.mode}
      />

      <div className="p-4 grid gap-4 max-w-5xl">
        {!isReady && (
          <div className="px-4 py-3 text-sm" style={{ border: `1px solid ${status.color}33`, borderRadius: 10, background: "var(--ws-paper-raised)", color: "var(--ws-ink)" }}>
            {document.status === "PROCESSING" && "Reading the document: text, figures, sections and practice questions. This takes about a minute for 10 pages; the page updates when it is ready."}
            {document.status === "PENDING" && "Queued. Processing starts in a moment."}
            {document.status === "FAILED" && "Processing failed. Try again with Retry; if it fails again, the file may be scanned at low quality or protected."}
          </div>
        )}

        <Section label="question papers" count={papers.length}>
          {papers.length === 0 ? (
            <Empty
              text={isReady ? "No question papers yet. Start an exam and one is made from this document." : "Question papers can be made once the document is ready."}
              action={isReady && <Button size="sm" onClick={() => setDialog({ open: true, mode: "exam" })}>Start exam</Button>}
            />
          ) : (
            papers.map((qp, i) => (
              <Row
                key={qp.id}
                first={i === 0}
                title={`${qp.numQuestions} questions · ${qp.duration} min`}
                meta={`${qp.difficulty.join(", ")} · ${day(qp.createdAt)} · ${paperState(qp)}`}
                right={qp.status === "READY" && (
                  <Button size="sm" variant="outline" disabled={startingQp === qp.id} onClick={() => startPaper(qp)}>
                    {startingQp === qp.id ? "Starting..." : "Start"}
                  </Button>
                )}
              />
            ))
          )}
        </Section>

        <Section label="exams" count={exams.length}>
          {exams.length === 0 ? (
            <Empty text={`No exams on this document yet.`} />
          ) : (
            exams.map((e, i) => (
              <Row
                key={e.id}
                first={i === 0}
                title={`${e.mode === "LEARN" ? "Learn session" : "Exam"} · ${e.questionPaper.numQuestions} questions`}
                meta={`${dayTime(e.startedAt || e.createdAt)} · ${e.report ? `${e.report.score}% · ${e.report.grade}` : e.status.toLowerCase().replace("_", " ")}`}
                right={e.status === "COMPLETED" && (
                  <Link href={`/exam/${e.id}/results`}>
                    <Button size="sm" variant="outline">{e.report ? "View report" : "Report in progress"}</Button>
                  </Link>
                )}
              />
            ))
          )}
          {completed > 0 && (
            <div className="ws-mono px-4 py-2" style={{ fontSize: 11, color: "var(--ws-ink-faint)", borderTop: "1px solid var(--ws-rule)" }}>
              {completed} completed
            </div>
          )}
        </Section>

        {document.learnSessions.length > 0 && (
          <Section label="learn packs" count={document.learnSessions.length}>
            {document.learnSessions.map((s, i) => (
              <Row
                key={s.id}
                first={i === 0}
                title={s.title}
                meta={`${s.topicsCompleted}/${s.topicsPlanned} topics · ${s.overallUnderstanding}% understanding · ${s.status.toLowerCase()}`}
              />
            ))}
          </Section>
        )}
      </div>
    </div>
  )
}
