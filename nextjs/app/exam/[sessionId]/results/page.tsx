"use client"

import { useState, useEffect, useMemo, Suspense } from "react"
import { WorkspaceNavbar } from "@/components/workspace-nav"
import { WorkspaceReport, type WorkspaceReportData } from "@/components/exam/WorkspaceReport"
import { useParams, useRouter } from "next/navigation"
import Link from "next/link"
import { ClatHeader } from "@/components/clat/ClatHeader"
import { Button } from "@/components/ui/button"
import {
    Loader2,
    Check,
    X,
    ArrowRight,
} from "lucide-react"
import { getExamReport } from "../../actions"



// CLAT results use the CLAT theme font (Inter) for headings, body and numbers alike.
const clash: React.CSSProperties = { fontFamily: "'Inter', sans-serif" }
const serifStyle: React.CSSProperties = { fontFamily: "'Inter', sans-serif" }
const monoStyle: React.CSSProperties = { fontFamily: "'Inter', sans-serif", fontVariantNumeric: "tabular-nums" }

type BloomBreakdown = {
    remember?: number
    understand?: number
    apply?: number
    analyze?: number
    evaluate?: number
    create?: number
}

type QuestionResult = {
    question_index: number
    question_text: string
    bloom_level?: string
    difficulty?: string
    user_answer_summary?: string
    score: number
    feedback: string
    is_correct: boolean | null
    key_points_covered?: string[]
    key_points_missed?: string[]
    improvement_tips?: string
    passage_id?: string
    passage_title?: string
    passage_text?: string
    section?: string
}

type SectionBreakdown = {
    section: string
    correct: number
    total: number
    note?: string
}

type Report = {
    id: string
    score: number
    grade: string
    strengths: string[]
    weaknesses: string[]
    recommendations: string[]
    summary: string
    reportJson: {
        bloom_breakdown?: BloomBreakdown
        basic_score?: number
        intermediate_score?: number
        advanced_score?: number
        question_results?: QuestionResult[]
        questions_attempted?: number
        questions_correct?: number
        marks_obtained?: number | null
        max_marks?: number | null
        questions_wrong?: number | null
        section_breakdown?: SectionBreakdown[]
        top_line_insight?: string
        passage_patterns?: Record<string, string>
    } | null
    examSession: {
        product: "CLAT" | "WORKSPACE"
        document: { id: string; title: string }
        questionPaper: { numQuestions: number; duration: number }
    }
}

const BLOOM_LEVELS = [
    { key: "remember", label: "Remember", description: "Recall facts and basic concepts" },
    { key: "understand", label: "Understand", description: "Explain ideas or concepts" },
    { key: "apply", label: "Apply", description: "Use information in new situations" },
    { key: "analyze", label: "Analyze", description: "Draw connections among ideas" },
    { key: "evaluate", label: "Evaluate", description: "Justify a decision or course of action" },
    { key: "create", label: "Create", description: "Produce new or original work" },
]

const SECTION_LABELS: Record<string, string> = {
    english_language: "English",
    current_affairs_gk: "Current Affairs & GK",
    legal_reasoning: "Legal Reasoning",
    logical_reasoning: "Logical Reasoning",
    quantitative: "Quantitative Techniques",
}

function sectionLabel(key: string): string {
    return SECTION_LABELS[key] ?? key
}

function deriveSections(questions: QuestionResult[], provided?: SectionBreakdown[]): SectionBreakdown[] {
    if (provided && provided.length > 0) return provided
    const map = new Map<string, { correct: number; total: number }>()
    for (const q of questions) {
        const sec = sectionLabel(q.section ?? "legal_reasoning")
        if (!map.has(sec)) map.set(sec, { correct: 0, total: 0 })
        const s = map.get(sec)!
        s.total++
        if (q.is_correct) s.correct++
    }
    return Array.from(map.entries()).map(([section, v]) => ({ section, ...v }))
}

/* ═══════════════════════════════════════════════════════
   CLAT Results — A1 "Debrief Sheet" design
   ═══════════════════════════════════════════════════════ */
function ClatResults({ report }: { report: Report }) {
    const router = useRouter()

    const questions = report.reportJson?.question_results ?? []
    const correct = report.reportJson?.questions_correct ?? questions.filter(q => q.is_correct).length
    const total = report.reportJson?.questions_attempted ?? questions.length
    const pct = total > 0 ? Math.round((correct / total) * 100) : 0
    const duration = report.examSession.questionPaper.duration
    const marks = report.reportJson?.marks_obtained ?? null
    const maxMarks = report.reportJson?.max_marks ?? null
    const durationStr = duration >= 60 ? `${Math.floor(duration / 60)} min` : `${duration} s`

    const sections = useMemo(() => deriveSections(questions, report.reportJson?.section_breakdown), [questions, report.reportJson?.section_breakdown])
    const bloomBreakdown = report.reportJson?.bloom_breakdown
    const hasBloomData = bloomBreakdown && Object.values(bloomBreakdown).some(v => v != null && v > 0)

    // Derive strongest / weakest sections
    const sortedSections = [...sections].sort((a, b) => (b.correct / b.total) - (a.correct / a.total))
    const strongest = sortedSections[0]
    const weakest = sortedSections[sortedSections.length - 1]

    const sectionColor = (correct: number, total: number) => {
        const pct = total > 0 ? (correct / total) * 100 : 0
        if (pct >= 75) return "#34d399"
        if (pct >= 40) return "#fbbf24"
        return "#f87171"
    }

    return (
        <div className="theme-clat min-h-screen bg-[#0A0A0A] text-white">
            <ClatHeader />

            <div className="max-w-[1200px] mx-auto px-5 md:px-10 py-8 md:py-9">
                {/* Title row */}
                <div className="flex flex-col md:flex-row md:justify-between md:items-end mb-6">
                    <div>
                        <span className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-400">
                            {new Date().toLocaleDateString("en-IN", { month: "short", day: "numeric" })} · {durationStr}
                        </span>
                        <h1 className="text-[28px] md:text-[40px] font-light tracking-tight leading-tight mt-1.5" style={clash}>
                            {sections.length > 1 ? "CLAT Mock" : (sections[0]?.section ?? "Legal Reasoning")} <span className="text-amber-400">· debrief</span>
                        </h1>
                    </div>
                    <div className="text-right mt-4 md:mt-0">
                        <div className="text-[44px] font-medium leading-none" style={{ ...monoStyle, color: "#FFFFFF", fontWeight: 300 }}>
                            {pct}<span className="text-[18px] text-white/30">/100</span>
                        </div>
                        <div className="text-[11px] text-white/45 tracking-[0.12em] uppercase mt-1" style={monoStyle}>
                            {pct >= 70 ? "above median" : pct >= 50 ? "at median" : "needs work"}
                        </div>
                    </div>
                </div>

                {/* Scorecard row */}
                <div className="grid grid-cols-2 md:grid-cols-5 gap-2 mb-8">
                    {[
                        ["Correct", `${correct} / ${total}`, "#FFFFFF"],
                        marks != null && maxMarks != null
                            ? ["Marks (-0.25)", `${marks} / ${maxMarks}`, "#FFFFFF"]
                            : ["Duration", durationStr, "#FFFFFF"],
                        ["Strongest", strongest?.section || "-", "#FFFFFF"],
                        ["Weakest", weakest?.section || "-", "#FFFFFF"],
                        ["Grade", report.grade, "#E8C547"],
                    ].map(([k, v, c]) => (
                        <div key={k as string} className="px-4 py-3.5 border border-white/[0.08] rounded-md bg-white/[0.025]">
                            <div className="text-[10px] text-white/45 uppercase tracking-[0.14em]">{k}</div>
                            <div className="text-[15px] md:text-[17px] font-medium mt-1" style={{ ...monoStyle, color: c as string }}>{v}</div>
                        </div>
                    ))}
                </div>

                {/* Section breakdown + Bloom profile */}
                <div className="grid grid-cols-1 md:grid-cols-[1.4fr_1fr] gap-4 mb-8">
                    {/* Section breakdown */}
                    <div className="border border-white/[0.08] rounded-md p-5">
                        <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-white/50 mb-3.5">Section breakdown</div>
                        {/* Top-line insight */}
                        {(report.reportJson?.top_line_insight || report.summary) && (
                            <p className="text-[14px] leading-relaxed text-white/75 mb-4" style={serifStyle}>
                                {report.reportJson?.top_line_insight || report.summary}
                            </p>
                        )}
                        {sections.map((sec, i) => (
                            <div key={sec.section} className={`grid grid-cols-[1fr_auto] gap-3 items-center py-2.5 ${i > 0 ? "border-t border-dashed border-white/[0.08]" : ""}`}>
                                <div className="space-y-1.5">
                                    <span className="text-[13px]">{sec.section}</span>
                                    <div className="h-[6px] bg-white/[0.06] rounded-sm overflow-hidden">
                                        <div className="h-full rounded-sm" style={{ width: `${sec.total > 0 ? (sec.correct / sec.total) * 100 : 0}%`, background: sectionColor(sec.correct, sec.total) }} />
                                    </div>
                                </div>
                                <span className="text-[12px] text-right" style={monoStyle}>{sec.correct}/{sec.total}</span>
                            </div>
                        ))}
                    </div>

                    {/* Bloom profile */}
                    {hasBloomData && (
                        <div className="border border-white/[0.08] rounded-md p-5">
                            <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-white/50 mb-3.5">Bloom profile</div>
                            {BLOOM_LEVELS.filter(l => bloomBreakdown?.[l.key as keyof BloomBreakdown] != null).map(level => {
                                const val = bloomBreakdown?.[level.key as keyof BloomBreakdown] || 0
                                return (
                                    <div key={level.key} className="grid grid-cols-[80px_1fr_34px] gap-2.5 items-center py-1.5">
                                        <span className="text-[12px] text-white/70">{level.label}</span>
                                        <div className="h-[4px] bg-white/[0.06] rounded-sm overflow-hidden">
                                            <div className="h-full bg-amber-400 rounded-sm" style={{ width: `${val}%` }} />
                                        </div>
                                        <span className="text-[11px] text-right text-white/60" style={monoStyle}>{Math.round(val)}%</span>
                                    </div>
                                )
                            })}
                        </div>
                    )}

                    {/* Strengths / Focus areas (when no bloom data, fill the right column) */}
                    {!hasBloomData && (report.strengths.length > 0 || report.weaknesses.length > 0) && (
                        <div className="space-y-4">
                            {report.strengths.length > 0 && (
                                <div className="border border-white/[0.08] rounded-md p-5">
                                    <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-[#BFBFBF] mb-3">Strengths</div>
                                    <ul className="space-y-1.5">
                                        {report.strengths.map((s, i) => (
                                            <li key={i} className="text-[13px] text-white/70 leading-relaxed pl-3 relative">
                                                <span className="absolute left-0 top-[9px] w-1 h-1 rounded-full bg-[#BFBFBF]" />{s}
                                            </li>
                                        ))}
                                    </ul>
                                </div>
                            )}
                            {report.weaknesses.length > 0 && (
                                <div className="border border-white/[0.08] rounded-md p-5">
                                    <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-500 mb-3">Focus areas</div>
                                    <ul className="space-y-1.5">
                                        {report.weaknesses.map((w, i) => (
                                            <li key={i} className="text-[13px] text-white/70 leading-relaxed pl-3 relative">
                                                <span className="absolute left-0 top-[9px] w-1 h-1 rounded-full bg-amber-500" />{w}
                                            </li>
                                        ))}
                                    </ul>
                                </div>
                            )}
                        </div>
                    )}
                </div>

                {/* Strengths / Focus areas (when bloom data exists, show below) */}
                {hasBloomData && (report.strengths.length > 0 || report.weaknesses.length > 0) && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mb-8">
                        {report.strengths.length > 0 && (
                            <div className="border border-white/[0.08] rounded-md p-5">
                                <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-[#BFBFBF] mb-3">Strengths</div>
                                <ul className="space-y-1.5">
                                    {report.strengths.map((s, i) => (
                                        <li key={i} className="text-[13px] text-white/70 leading-relaxed pl-3 relative">
                                            <span className="absolute left-0 top-[9px] w-1 h-1 rounded-full bg-[#BFBFBF]" />{s}
                                        </li>
                                    ))}
                                </ul>
                            </div>
                        )}
                        {report.weaknesses.length > 0 && (
                            <div className="border border-white/[0.08] rounded-md p-5">
                                <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-500 mb-3">Focus areas</div>
                                <ul className="space-y-1.5">
                                    {report.weaknesses.map((w, i) => (
                                        <li key={i} className="text-[13px] text-white/70 leading-relaxed pl-3 relative">
                                            <span className="absolute left-0 top-[9px] w-1 h-1 rounded-full bg-amber-500" />{w}
                                        </li>
                                    ))}
                                </ul>
                            </div>
                        )}
                    </div>
                )}

                {/* Per-question breakdown */}
                {questions.length > 0 && (
                    <div className="mb-8">
                        <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-400 mb-3">Per-question breakdown</div>
                        {questions.slice(0, 3).map((q) => (
                            <div key={q.question_index} className="border border-white/[0.08] rounded-md mb-2 px-4 md:px-5 py-3.5 bg-white/[0.025] grid grid-cols-[28px_1fr_auto] gap-3 md:gap-4 items-start">
                                <div className={`w-[26px] h-[26px] md:w-8 md:h-8 rounded-lg flex items-center justify-center mt-0.5 ${q.is_correct ? "bg-emerald-400/[0.12] text-emerald-400" : "bg-red-400/10 text-red-400"}`}>
                                    {q.is_correct ? <Check className="h-[13px] md:h-[15px] w-[13px] md:w-[15px]" /> : <X className="h-[13px] md:h-[15px] w-[13px] md:w-[15px]" />}
                                </div>
                                <div className="min-w-0">
                                    <div className="text-[12.5px] md:text-[13.5px] font-medium leading-snug">
                                        <span className="text-white/35 mr-1.5 md:mr-2" style={monoStyle}>Q{q.question_index + 1}</span>
                                        {q.question_text}
                                    </div>
                                    <div className="text-[10.5px] text-white/45 mt-0.5" style={monoStyle}>
                                        {q.section || "General"}{q.difficulty ? ` · ${q.difficulty}` : ""}
                                    </div>
                                    {q.feedback && (
                                        <p className="text-[12.5px] md:text-[13px] italic text-white/65 mt-1.5 leading-relaxed" style={serifStyle}>{q.feedback}</p>
                                    )}
                                </div>
                                <div className="text-right">
                                    <div className="text-[12px] md:text-[15px] font-medium" style={{ ...monoStyle, color: q.is_correct ? "#34d399" : "#f87171" }}>
                                        {q.is_correct ? "1/1" : "0/1"}
                                    </div>
                                </div>
                            </div>
                        ))}
                        {questions.length > 3 && (
                            <p className="text-[12px] text-white/40 text-center py-2.5">+ {questions.length - 3} more questions</p>
                        )}
                    </div>
                )}

                {/* Recommended next */}
                {report.recommendations.length > 0 && (
                    <div className="mb-8 p-5 rounded-lg bg-amber-500/[0.05] border border-amber-500/25">
                        <div className="grid grid-cols-1 md:grid-cols-[1fr_auto] gap-4 items-center">
                            <div>
                                <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-400">Recommended next</div>
                                <div className="text-[15px] font-medium mt-1">{report.recommendations[0]}</div>
                                {report.recommendations[1] && (
                                    <p className="text-[13px] italic text-white/60 mt-1" style={serifStyle}>{report.recommendations[1]}</p>
                                )}
                            </div>
                            <Link href="/clat/pre-exam">
                                <button className="bg-amber-500 text-[#0A0A0A] px-5 py-2.5 rounded-full text-[13px] font-semibold inline-flex items-center gap-1.5 hover:bg-amber-400 transition-colors whitespace-nowrap">
                                    Start review session <ArrowRight className="h-3.5 w-3.5" />
                                </button>
                            </Link>
                        </div>
                    </div>
                )}

                {/* Actions */}
                <div className="h-px bg-white/[0.06] mb-4" />
                <div className="flex gap-3 pb-8">
                    <button onClick={() => router.push("/clat")} className="flex-1 py-3 rounded-full text-[13px] font-medium text-white/70 border border-white/[0.12] hover:bg-white/[0.05] transition-colors">
                        Back to CLAT
                    </button>
                    <button onClick={() => router.push("/clat/pre-exam")} className="flex-1 py-3 rounded-full text-[13px] font-medium bg-amber-400 text-black hover:bg-amber-300 transition-colors">
                        Take another exam
                    </button>
                </div>
            </div>
        </div>
    )
}

/* ═══════════════════════════════════════════════════════
   Generic Bloom Chart (for non-CLAT results)
   ═══════════════════════════════════════════════════════ */

/* ═══════════════════════════════════════════════════════
   Generic QuestionCard (for non-CLAT results)
   ═══════════════════════════════════════════════════════ */

/* ═══════════════════════════════════════════════════════
   Results Content (data fetching + routing)
   ═══════════════════════════════════════════════════════ */
function ResultsContent() {
    const params = useParams()
    const router = useRouter()
    const sessionId = params.sessionId as string

    const [report, setReport] = useState<Report | null>(null)
    const [loading, setLoading] = useState(true)
    const [error, setError] = useState<string | null>(null)
    const [loadingMessage, setLoadingMessage] = useState("Loading your results...")
    const [retryCount, setRetryCount] = useState(0)

    useEffect(() => {
        let cancelled = false
        let attempts = 0
        // Poll every 5 s for up to 15 minutes. The correction agent takes 2.5 to 9.5 minutes per report
        // (measured Dec 2026), so the old 4-minute limit (48 polls) showed "taking longer than expected" while
        // most reports were still being written. A report that really failed still stops this early ("failed").
        const MAX_ATTEMPTS = 180

        const messages = [
            "Analyzing your responses...",
            "Evaluating key concepts...",
            "Generating detailed feedback...",
            "A full report takes a few minutes. You can leave this page and open it later from your exams.",
        ]

        const messageInterval = setInterval(() => {
            if (attempts < 3) setLoadingMessage(messages[0])
            else if (attempts < 6) setLoadingMessage(messages[1])
            else if (attempts < 12) setLoadingMessage(messages[2])
            else setLoadingMessage(messages[3])
        }, 1000)

        async function pollReport() {
            while (!cancelled && attempts < MAX_ATTEMPTS) {
                const result = await getExamReport(sessionId)
                if (result.success && result.report) {
                    if (!cancelled) {
                        setReport(result.report as Report)
                        setLoading(false)
                    }
                    return
                }
                if ("failed" in result && result.failed) {
                    if (!cancelled) {
                        setError("We couldn't generate this report. Your answers are saved; please try again in a few minutes.")
                        setLoading(false)
                    }
                    return
                }
                attempts++
                await new Promise(r => setTimeout(r, 5000))
            }
            if (!cancelled) {
                setError("Report generation is taking longer than expected. Please refresh the page.")
                setLoading(false)
            }
        }

        pollReport()
        return () => { cancelled = true; clearInterval(messageInterval) }
    }, [sessionId, retryCount])

    // Product is the authoritative theming source. While the report is still
    // loading we don't know yet — fall back to neutral (workspace) chrome.
    const isClat = report?.examSession?.product === "CLAT"
    const backPath = isClat ? "/clat" : "/workspace/examlist"

    if (loading) {
        return (
            <div className={`min-h-screen flex items-center justify-center ${isClat ? "theme-clat bg-[#0A0A0A]" : "theme-workspace"}`}>
                <div className="text-center space-y-4 max-w-sm px-6">
                    <Loader2 className={`h-5 w-5 animate-spin mx-auto ${isClat ? "text-[#E8C547]" : "text-[var(--ws-accent)]"}`} />
                    <p className={`text-sm ${isClat ? "text-white/60" : "text-[var(--ws-ink-soft)]"}`}>{loadingMessage}</p>
                </div>
            </div>
        )
    }

    if (error || !report) {
        return (
            <div className={`min-h-screen flex items-center justify-center ${isClat ? "theme-clat bg-[#0A0A0A]" : "theme-workspace"}`}>
                <div className={`max-w-md rounded-2xl border p-6 text-center space-y-4 ${isClat ? "border-white/10 bg-white/5" : "bg-card border"}`}>
                    <p className={isClat ? "text-white/80" : "text-[var(--ws-ink)]"}>{error || "Report not found"}</p>
                    <div className="flex gap-3 justify-center">
                        <Button variant="outline" onClick={() => { setError(null); setLoading(true); setLoadingMessage("Retrying..."); setRetryCount(c => c + 1) }}
                            className={isClat ? "border-white/20 text-white hover:bg-white/10" : ""}>Retry</Button>
                        <Button onClick={() => router.push(backPath)} className={isClat ? "bg-amber-500 hover:bg-amber-600 text-black font-semibold" : ""}>
                            {isClat ? "Back to CLAT" : "Back to Exams"}
                        </Button>
                    </div>
                </div>
            </div>
        )
    }

    // CorrectionReport.reportJson is nullable in Prisma. In practice the correction
    // agent always writes it on success, so a non-null report row with null reportJson
    // means correction wrote a shell row but failed to attach the full payload.
    // Render a clear incomplete state instead of an empty-looking results page.
    if (!report.reportJson) {
        return (
            <div className={`min-h-screen flex items-center justify-center ${isClat ? "theme-clat bg-[#0A0A0A]" : "theme-workspace"}`}>
                <div className={`max-w-md rounded-2xl border p-6 text-center space-y-4 ${isClat ? "border-white/10 bg-white/5" : "bg-card border"}`}>
                    <h2 className={`text-lg font-semibold ${isClat ? "text-white" : ""}`}>Report incomplete</h2>
                    <p className={isClat ? "text-white/60" : "text-muted-foreground"}>
                        Your exam was recorded but the detailed analysis didn&apos;t finish generating. Reach out and we&apos;ll regenerate it.
                    </p>
                    <Button onClick={() => router.push(backPath)} className={isClat ? "bg-amber-500 hover:bg-amber-600 text-black font-semibold" : ""}>
                        {isClat ? "Back to CLAT" : "Back to Exams"}
                    </Button>
                </div>
            </div>
        )
    }

    if (isClat) return <ClatResults report={report} />

    // Workspace branch: the workspace nav, then the report laid out as a document (components/exam/WorkspaceReport).
    return (
        <div className="theme-workspace flex w-full flex-col overflow-hidden" style={{ height: "100dvh" }}>
            <WorkspaceNavbar />
            <div className="flex-1 min-h-0 overflow-auto" style={{ background: "var(--ws-paper)" }}>
                <WorkspaceReport report={report as unknown as WorkspaceReportData} />
            </div>
        </div>
    )
}

export default function ResultsPage() {
    return (
        <Suspense fallback={
            <div className="min-h-screen flex items-center justify-center">
                <div className="text-center space-y-4">
                    <Loader2 className="h-12 w-12 animate-spin mx-auto text-primary" />
                    <p className="text-muted-foreground">Loading your results...</p>
                </div>
            </div>
        }>
            <ResultsContent />
        </Suspense>
    )
}
