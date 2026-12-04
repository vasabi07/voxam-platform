"use client"

/**
 * Create a question paper and start a voice exam (or Socratic learn session) on it.
 *
 * Shared by every place that creates an exam: the exam list (choose any document) and a document's page
 * ("Start Exam" / "Learn Mode" for that document, so `lockedDocument` skips the document step). Before this the
 * wizard lived only in the exam list, and the document page sent students there and back.
 *
 * Flow: QuestionPaper row (PENDING -> PROCESSING) -> POST /create-qp (the API picks questions from the document's
 * graph and marks the paper READY) -> startExam() (session row, LiveKit room, examiner agent, /exam).
 */
import { useEffect, useState } from "react"
import { toast } from "sonner"
import { Dialog, DialogContent, DialogHeader, DialogTitle, DialogDescription } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Button } from "@/components/ui/button"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { cn } from "@/lib/utils"
import { ChevronLeft, ChevronRight, Check, FileText, Settings2, Sparkles, GraduationCap, Clock, BookOpen } from "lucide-react"
import { createQuestionPaper, updateQuestionPaperStatus } from "@/app/workspace/examlist/actions"
import { API_URL, getAccessToken, startExam, type ExamMode } from "@/lib/exam/start-exam"

type Doc = { id: string; title: string }

const ALL_STEPS = [
  { id: 1, title: "Document", icon: FileText },
  { id: 2, title: "Mode & length", icon: Settings2 },
  { id: 3, title: "Questions", icon: Sparkles },
] as const

const DEFAULTS = {
  documentId: "",
  // Voice answers plus follow-up probes take about 3 minutes a question, so 5 questions in 15 minutes.
  duration: "15",
  numQuestions: "5",
  difficultyLevels: ["basic", "intermediate", "advanced"] as string[],
  questionTypes: ["long_answer", "multiple_choice"] as string[],
  bloomLevels: ["remember", "understand", "apply", "analyze", "evaluate"] as string[],
  typeOfQp: "regular",
  mode: "exam" as ExamMode,
}

export function CreateExamDialog({
  open,
  onOpenChange,
  documents = [],
  lockedDocument,
  initialDocumentId,
  initialMode = "exam",
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  documents?: Doc[]
  /** Creating from a document's own page: no document step, and the dialog says which document. */
  lockedDocument?: Doc
  /** Preselect a document but still let the student change it (exam list opened with ?doc=). */
  initialDocumentId?: string
  initialMode?: ExamMode
}) {
  const steps = lockedDocument ? ALL_STEPS.filter((s) => s.id !== 1) : ALL_STEPS
  const firstStep = steps[0].id
  const lastStep = steps[steps.length - 1].id
  const [step, setStep] = useState<number>(firstStep)
  const [isCreating, setIsCreating] = useState(false)
  const [form, setForm] = useState({ ...DEFAULTS })

  // Reset every time the dialog opens, with the right document and mode.
  useEffect(() => {
    if (!open) return
    setForm({ ...DEFAULTS, mode: initialMode, documentId: lockedDocument?.id || initialDocumentId || "" })
    setStep(lockedDocument ? 2 : initialDocumentId ? 2 : 1)
  }, [open, lockedDocument, initialDocumentId, initialMode])

  const set = (name: string, value: string) => setForm((f) => ({ ...f, [name]: value }))
  const toggle = (name: "difficultyLevels" | "questionTypes" | "bloomLevels", value: string) =>
    setForm((f) => ({
      ...f,
      [name]: f[name].includes(value) ? f[name].filter((v) => v !== value) : [...f[name], value],
    }))

  const create = async () => {
    if (!form.documentId) {
      toast.error("Please choose a document")
      return
    }
    if (!form.difficultyLevels.length || !form.questionTypes.length || !form.bloomLevels.length) {
      toast.error("Choose at least one difficulty, question type and thinking level")
      return
    }
    const duration = parseInt(form.duration) || 15
    const numQuestions = parseInt(form.numQuestions) || 5
    setIsCreating(true)
    try {
      const accessToken = await getAccessToken()
      const qp = await createQuestionPaper({
        documentId: form.documentId,
        duration,
        numQuestions,
        typeOfQp: form.typeOfQp,
        difficulty: form.difficultyLevels,
        bloomLevel: form.bloomLevels,
        questionTypes: form.questionTypes,
      })
      if (!qp.success || !qp.questionPaper) throw new Error(qp.error || "Could not create the question paper")
      const qpId = qp.questionPaper.id
      await updateQuestionPaperStatus(qpId, "PROCESSING")

      const res = await fetch(`${API_URL}/create-qp`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` },
        body: JSON.stringify({
          qp_id: qpId,
          document_id: form.documentId,
          duration,
          num_questions: numQuestions,
          difficulty_levels: form.difficultyLevels,
          question_types: form.questionTypes,
          bloom_levels: form.bloomLevels,
          type_of_qp: form.typeOfQp || "regular",
        }),
      })
      // The API reports problems (e.g. no questions match these filters) as {"error": ...} with status 200.
      const data = await res.json().catch(() => ({}))
      if (!res.ok || data.error) {
        await updateQuestionPaperStatus(qpId, "FAILED")
        throw new Error(data.error || "Could not generate the question paper")
      }

      await startExam({ documentId: form.documentId, qpId, mode: form.mode, durationMins: duration })
    } catch (error) {
      console.error("Error creating exam:", error)
      toast.error("Could not start the exam", { description: error instanceof Error ? error.message : "Unknown error" })
      setIsCreating(false)
    }
  }

  const pill = (active: boolean) =>
    cn(
      "px-3 py-1.5 rounded-full text-sm font-medium transition-colors",
      active ? "bg-primary text-primary-foreground" : "bg-muted text-muted-foreground hover:bg-muted/80",
    )

  return (
    <Dialog open={open} onOpenChange={(o) => !isCreating && onOpenChange(o)}>
      <DialogContent className="theme-workspace sm:max-w-[550px] p-0 gap-0 overflow-hidden">
        <div className="px-6 pt-6 pb-4" style={{ borderBottom: "1px solid var(--ws-rule)" }}>
          <DialogHeader>
            <div className="ws-mono" style={{ fontSize: 11, color: "var(--ws-accent-ink)", letterSpacing: "0.14em", textTransform: "uppercase" }}>
              {form.mode === "learn" ? "new learn session" : "new exam"}
            </div>
            <DialogTitle className="ws-sans" style={{ fontSize: 20, fontWeight: 700, letterSpacing: "-0.01em" }}>
              {lockedDocument ? lockedDocument.title : "Create an exam"}
            </DialogTitle>
            <DialogDescription style={{ fontSize: 13, color: "var(--ws-ink-soft)" }}>
              {form.mode === "learn"
                ? "A spoken session with hints: the examiner helps you work towards each answer."
                : "A spoken exam: you answer aloud, the examiner asks follow-ups, and you get a report."}
            </DialogDescription>
          </DialogHeader>

          <div className="flex items-center justify-between mt-4">
            {steps.map((s, index) => {
              const Icon = s.icon
              const active = step === s.id
              const done = step > s.id
              return (
                <div key={s.id} className="flex items-center flex-1">
                  <div className="flex flex-col items-center flex-1">
                    <div
                      className={cn(
                        "w-9 h-9 rounded-full flex items-center justify-center transition-all",
                        active && "bg-primary text-primary-foreground",
                        done && "bg-accent text-accent-foreground",
                        !active && !done && "bg-muted text-muted-foreground",
                      )}
                    >
                      {done ? <Check className="w-4 h-4" /> : <Icon className="w-4 h-4" />}
                    </div>
                    <span className={cn("ws-mono text-[11px] mt-1.5 uppercase tracking-wider", active ? "text-foreground" : "text-muted-foreground")}>
                      {s.title}
                    </span>
                  </div>
                  {index < steps.length - 1 && (
                    <div className={cn("h-px flex-1 mx-2 -mt-5", step > s.id ? "bg-primary" : "bg-muted")} />
                  )}
                </div>
              )
            })}
          </div>
        </div>

        <div className="px-6 py-5 min-h-[260px]">
          {step === 1 && (
            <div className="space-y-2">
              <Label className="font-medium">Document</Label>
              <p className="text-xs text-muted-foreground">The exam is made from this material.</p>
              <Select value={form.documentId} onValueChange={(v) => set("documentId", v)}>
                <SelectTrigger className="h-11">
                  <SelectValue placeholder="Choose a document" />
                </SelectTrigger>
                <SelectContent className="theme-workspace">
                  {documents.length > 0 ? (
                    documents.map((doc) => (
                      <SelectItem key={doc.id} value={doc.id}>
                        <div className="flex items-center gap-2">
                          <FileText className="w-4 h-4 text-muted-foreground" />
                          {doc.title}
                        </div>
                      </SelectItem>
                    ))
                  ) : (
                    <div className="px-3 py-2 text-sm text-muted-foreground">No ready documents yet. Upload one in /study first.</div>
                  )}
                </SelectContent>
              </Select>
            </div>
          )}

          {step === 2 && (
            <div className="space-y-5">
              <div className="grid grid-cols-2 gap-3">
                {([
                  { v: "exam", label: "Exam", hint: "Timed, no hints, strict marking", Icon: GraduationCap },
                  { v: "learn", label: "Learn", hint: "Hints allowed, Socratic", Icon: BookOpen },
                ] as const).map(({ v, label, hint, Icon }) => (
                  <button
                    key={v}
                    type="button"
                    onClick={() => set("mode", v)}
                    className={cn(
                      "relative flex flex-col items-center gap-2 p-4 rounded-xl border-2 transition-all",
                      form.mode === v ? "border-primary bg-accent" : "border-border hover:border-muted-foreground/50",
                    )}
                  >
                    <Icon className="w-6 h-6" />
                    <span className="font-semibold">{label}</span>
                    <span className="text-xs text-muted-foreground text-center">{hint}</span>
                  </button>
                ))}
              </div>
              <div className="grid grid-cols-2 gap-4">
                <div className="space-y-2">
                  <Label htmlFor="duration" className="font-medium flex items-center gap-2">
                    <Clock className="w-4 h-4 text-muted-foreground" /> Minutes
                  </Label>
                  <Input id="duration" type="number" min="5" max="180" value={form.duration} onChange={(e) => set("duration", e.target.value)} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="numQuestions" className="font-medium">Questions</Label>
                  <Input id="numQuestions" type="number" min="1" max="50" value={form.numQuestions} onChange={(e) => set("numQuestions", e.target.value)} />
                </div>
              </div>
              <p className="text-xs text-muted-foreground">Allow about 3 minutes a question: you answer aloud and the examiner may ask follow-ups.</p>
            </div>
          )}

          {step === 3 && (
            <div className="space-y-5">
              <div className="space-y-2">
                <Label className="font-medium">Difficulty</Label>
                <div className="flex flex-wrap gap-2">
                  {["basic", "intermediate", "advanced"].map((level) => (
                    <button key={level} type="button" onClick={() => toggle("difficultyLevels", level)} className={pill(form.difficultyLevels.includes(level))}>
                      {level.charAt(0).toUpperCase() + level.slice(1)}
                    </button>
                  ))}
                </div>
              </div>
              <div className="space-y-2">
                <Label className="font-medium">Question types</Label>
                <div className="flex flex-wrap gap-2">
                  {[
                    { value: "multiple_choice", label: "Multiple choice" },
                    { value: "long_answer", label: "Long answer" },
                    { value: "short_answer", label: "Short answer" },
                    { value: "true_false", label: "True / false" },
                  ].map((t) => (
                    <button key={t.value} type="button" onClick={() => toggle("questionTypes", t.value)} className={pill(form.questionTypes.includes(t.value))}>
                      {t.label}
                    </button>
                  ))}
                </div>
              </div>
              <div className="space-y-2">
                <Label className="font-medium">Thinking levels (Bloom&apos;s)</Label>
                <div className="flex flex-wrap gap-2">
                  {["remember", "understand", "apply", "analyze", "evaluate", "create"].map((l) => (
                    <button key={l} type="button" onClick={() => toggle("bloomLevels", l)} className={pill(form.bloomLevels.includes(l))}>
                      {l.charAt(0).toUpperCase() + l.slice(1)}
                    </button>
                  ))}
                </div>
              </div>
            </div>
          )}
        </div>

        <div className="flex items-center justify-between px-6 py-4" style={{ borderTop: "1px solid var(--ws-rule)", background: "var(--ws-paper-sunken)" }}>
          <Button
            type="button"
            variant="ghost"
            onClick={() => (step === firstStep ? onOpenChange(false) : setStep(step - 1))}
            disabled={isCreating}
          >
            {step === firstStep ? "Cancel" : (<><ChevronLeft className="w-4 h-4 mr-1" />Back</>)}
          </Button>
          {step < lastStep ? (
            <Button
              type="button"
              onClick={() => {
                if (step === 1 && !form.documentId) {
                  toast.error("Please choose a document")
                  return
                }
                setStep(step + 1)
              }}
            >
              Next <ChevronRight className="w-4 h-4 ml-1" />
            </Button>
          ) : (
            <Button type="button" onClick={create} disabled={isCreating} className="font-semibold">
              {isCreating ? "Preparing your questions..." : form.mode === "learn" ? "Start learning" : "Start exam"}
            </Button>
          )}
        </div>
      </DialogContent>
    </Dialog>
  )
}
