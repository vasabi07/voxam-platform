"use client"

import { useState, useEffect, useMemo, Suspense } from "react"
import { WorkspaceNavbar } from "@/components/workspace-nav"
import { PageHeader } from "@/components/workspace/PageHeader"
import { useParams, useRouter } from "next/navigation"
import Link from "next/link"
import { monoResults as monoFont } from "@/app/fonts/sans-mono"
import { serifResults as serifFont } from "@/app/fonts/source-serif"
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Progress } from "@/components/ui/progress"
import {
    Trophy,
    Target,
    TrendingUp,
    TrendingDown,
    BookOpen,
    ArrowLeft,
    Loader2,
    CheckCircle2,
    XCircle,
    AlertCircle,
    Brain,
    Lightbulb,
    ChevronDown,
    ChevronUp,
    ChevronRight,
    Scale,
    Check,
    X,
    ArrowRight,
} from "lucide-react"
import { getExamReport } from "../../actions"
import {
    RadarChart,
    PolarGrid,
    PolarAngleAxis,
    PolarRadiusAxis,
    Radar,
    ResponsiveContainer,
    Tooltip
} from "recharts"



const clash: React.CSSProperties = { fontFamily: "'Clash Display', sans-serif" }
const serifStyle: React.CSSProperties = { fontFamily: "var(--font-serif-results), Georgia, serif" }
const monoStyle: React.CSSProperties = { fontFamily: "var(--font-mono-results), monospace" }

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
        <div className={`${serifFont.variable} ${monoFont.variable} min-h-screen bg-[#0a0a0b] text-white`}>
            {/* Header */}
            <header className="sticky top-0 z-50 border-b border-white/[0.08] bg-[#0a0a0b]/80 backdrop-blur-xl">
                <div className="max-w-[1200px] mx-auto h-14 flex items-center justify-between px-5 md:px-10">
                    <Link href="/clat" className="text-[17px] font-semibold tracking-tight" style={clash}>VOXAM</Link>
                    <Link href="/clat/pre-exam">
                        <button className="bg-amber-500 text-[#0a0a0b] px-4 py-2 rounded-full text-[13px] font-semibold inline-flex items-center gap-1.5 hover:bg-amber-400 transition-colors">
                            Start Next Exam <ArrowRight className="h-3.5 w-3.5" />
                        </button>
                    </Link>
                </div>
            </header>

            <div className="max-w-[1200px] mx-auto px-5 md:px-10 py-8 md:py-9">
                {/* Title row */}
                <div className="flex flex-col md:flex-row md:justify-between md:items-end mb-6">
                    <div>
                        <span className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-400">
                            {new Date().toLocaleDateString("en-IN", { month: "short", day: "numeric" })} · {durationStr}
                        </span>
                        <h1 className="text-[28px] md:text-[40px] font-semibold tracking-tight leading-tight mt-1.5" style={clash}>
                            {sections.length > 1 ? "CLAT Mock" : (sections[0]?.section ?? "Legal Reasoning")} <span className="text-amber-400">· debrief</span>
                        </h1>
                    </div>
                    <div className="text-right mt-4 md:mt-0">
                        <div className="text-[44px] font-medium leading-none" style={{ ...monoStyle, color: pct >= 60 ? "#34d399" : pct >= 40 ? "#fbbf24" : "#f87171" }}>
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
                        ["Correct", `${correct} / ${total}`, pct >= 60 ? "#34d399" : "#fbbf24"],
                        marks != null && maxMarks != null
                            ? ["Marks (-0.25)", `${marks} / ${maxMarks}`, marks > 0 ? "#fbbf24" : "#f87171"]
                            : ["Duration", durationStr, "#fbbf24"],
                        ["Strongest", strongest?.section || "-", "#34d399"],
                        ["Weakest", weakest?.section || "-", "#f87171"],
                        ["Grade", report.grade, "#fbbf24"],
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
                                    <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-emerald-400 mb-3">Strengths</div>
                                    <ul className="space-y-1.5">
                                        {report.strengths.map((s, i) => (
                                            <li key={i} className="text-[13px] text-white/70 leading-relaxed pl-3 relative">
                                                <span className="absolute left-0 top-[9px] w-1 h-1 rounded-full bg-emerald-400" />{s}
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
                                <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-emerald-400 mb-3">Strengths</div>
                                <ul className="space-y-1.5">
                                    {report.strengths.map((s, i) => (
                                        <li key={i} className="text-[13px] text-white/70 leading-relaxed pl-3 relative">
                                            <span className="absolute left-0 top-[9px] w-1 h-1 rounded-full bg-emerald-400" />{s}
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
                                <button className="bg-amber-500 text-[#0a0a0b] px-5 py-2.5 rounded-full text-[13px] font-semibold inline-flex items-center gap-1.5 hover:bg-amber-400 transition-colors whitespace-nowrap">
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
function BloomTaxonomyChart({ breakdown, isClat }: { breakdown: BloomBreakdown; isClat: boolean }) {
    const data = BLOOM_LEVELS
        .filter(level => breakdown[level.key as keyof BloomBreakdown] != null)
        .map(level => ({
            subject: level.label,
            score: breakdown[level.key as keyof BloomBreakdown] || 0,
            fullMark: 100,
        }))

    const accentColor = isClat ? "#f59e0b" : "#0066FF"

    return (
        <div className="w-full h-[300px]">
            <ResponsiveContainer width="100%" height="100%">
                <RadarChart cx="50%" cy="50%" outerRadius="70%" data={data}>
                    <PolarGrid stroke={isClat ? "#ffffff20" : "#e5e7eb"} />
                    <PolarAngleAxis dataKey="subject" tick={{ fill: isClat ? '#ffffff99' : '#6b7280', fontSize: 12 }} />
                    <PolarRadiusAxis angle={30} domain={[0, 100]} tick={{ fill: isClat ? '#ffffff66' : '#9ca3af', fontSize: 10 }} />
                    <Radar name="Score" dataKey="score" stroke={accentColor} fill={accentColor} fillOpacity={0.3} strokeWidth={2} />
                    <Tooltip
                        formatter={(value: number) => [`${Math.round(value)}%`, 'Score']}
                        contentStyle={{ backgroundColor: isClat ? '#1a1a1a' : 'white', border: isClat ? '1px solid #ffffff20' : '1px solid #e5e7eb', borderRadius: '8px', color: isClat ? '#ffffff' : undefined }}
                    />
                </RadarChart>
            </ResponsiveContainer>
        </div>
    )
}

/* ═══════════════════════════════════════════════════════
   Generic QuestionCard (for non-CLAT results)
   ═══════════════════════════════════════════════════════ */
function QuestionCard({ question, index, isClat }: { question: QuestionResult; index: number; isClat: boolean }) {
    const [expanded, setExpanded] = useState(false)
    const hasDetails = (question.key_points_covered?.length || 0) > 0 ||
                      (question.key_points_missed?.length || 0) > 0 ||
                      question.improvement_tips

    return (
        <div className={`p-4 rounded-lg border ${isClat ? "border-white/10 bg-white/5" : "bg-card"}`}>
            <div className="flex items-start justify-between gap-4 mb-3">
                <div className="flex items-center gap-2 flex-wrap">
                    <Badge variant={question.score >= 0.7 ? "default" : question.score >= 0.4 ? "secondary" : "destructive"}>Q{question.question_index + 1}</Badge>
                    {question.bloom_level && <Badge variant="outline" className={`capitalize text-xs ${isClat ? "border-white/20 text-white/70" : ""}`}>{question.bloom_level}</Badge>}
                    {question.difficulty && <Badge variant="outline" className={`capitalize text-xs ${isClat ? "border-white/20 text-white/70" : ""}`}>{question.difficulty}</Badge>}
                    {question.is_correct === true && <CheckCircle2 className="h-4 w-4 text-green-500" />}
                    {question.is_correct === false && <XCircle className="h-4 w-4 text-red-500" />}
                </div>
                <span className={`text-sm font-bold ${isClat ? "text-white" : ""}`}>{Math.round(question.score * 100)}%</span>
            </div>
            <p className={`text-sm font-medium mb-2 ${isClat ? "text-white" : ""}`}>{question.question_text}</p>
            {question.user_answer_summary && (
                <div className={`text-sm p-2 rounded mb-2 ${isClat ? "text-white/60 bg-white/5" : "text-muted-foreground bg-muted/50"}`}>
                    <span className="font-medium">Your answer: </span>{question.user_answer_summary}
                </div>
            )}
            <p className={`text-sm ${isClat ? "text-white/60" : "text-muted-foreground"}`}>{question.feedback}</p>
            {hasDetails && (
                <>
                    <button onClick={() => setExpanded(!expanded)} className={`flex items-center gap-1 text-sm mt-3 hover:underline ${isClat ? "text-amber-400" : "text-primary"}`}>
                        {expanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                        {expanded ? "Hide details" : "Show details"}
                    </button>
                    {expanded && (
                        <div className={`mt-3 pt-3 border-t space-y-3 ${isClat ? "border-white/10" : ""}`}>
                            {question.key_points_covered && question.key_points_covered.length > 0 && (
                                <div>
                                    <p className="text-xs font-medium text-green-500 mb-1 flex items-center gap-1"><CheckCircle2 className="h-3 w-3" /> Key Points Covered</p>
                                    <ul className={`text-xs space-y-1 ml-4 ${isClat ? "text-white/50" : "text-muted-foreground"}`}>
                                        {question.key_points_covered.map((point, i) => (<li key={i} className="list-disc">{point}</li>))}
                                    </ul>
                                </div>
                            )}
                            {question.key_points_missed && question.key_points_missed.length > 0 && (
                                <div>
                                    <p className="text-xs font-medium text-amber-500 mb-1 flex items-center gap-1"><XCircle className="h-3 w-3" /> Key Points Missed</p>
                                    <ul className={`text-xs space-y-1 ml-4 ${isClat ? "text-white/50" : "text-muted-foreground"}`}>
                                        {question.key_points_missed.map((point, i) => (<li key={i} className="list-disc">{point}</li>))}
                                    </ul>
                                </div>
                            )}
                            {question.improvement_tips && (
                                <div className={`p-2 rounded ${isClat ? "bg-amber-500/10 border border-amber-500/20" : "bg-blue-50"}`}>
                                    <p className={`text-xs font-medium mb-1 flex items-center gap-1 ${isClat ? "text-amber-400" : "text-blue-600"}`}><Lightbulb className="h-3 w-3" /> How to Improve</p>
                                    <p className={`text-xs ${isClat ? "text-white/50" : "text-muted-foreground"}`}>{question.improvement_tips}</p>
                                </div>
                            )}
                        </div>
                    )}
                </>
            )}
        </div>
    )
}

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
            <div className={`min-h-screen flex items-center justify-center ${isClat ? "bg-[#0a0a0b]" : "theme-workspace"}`}>
                <div className="text-center space-y-4">
                    <Loader2 className={`h-12 w-12 animate-spin mx-auto ${isClat ? "text-amber-500" : "text-primary"}`} />
                    <p className={isClat ? "text-white/50" : "text-muted-foreground"}>{loadingMessage}</p>
                </div>
            </div>
        )
    }

    if (error || !report) {
        return (
            <div className={`min-h-screen flex items-center justify-center ${isClat ? "bg-[#0a0a0b]" : ""}`}>
                <div className={`max-w-md rounded-2xl border p-6 text-center space-y-4 ${isClat ? "border-white/10 bg-white/5" : "bg-card border"}`}>
                    <AlertCircle className="h-12 w-12 mx-auto text-red-500" />
                    <p className="text-red-500">{error || "Report not found"}</p>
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
            <div className={`min-h-screen flex items-center justify-center ${isClat ? "bg-[#0a0a0b]" : ""}`}>
                <div className={`max-w-md rounded-2xl border p-6 text-center space-y-4 ${isClat ? "border-white/10 bg-white/5" : "bg-card border"}`}>
                    <AlertCircle className="h-12 w-12 mx-auto text-amber-500" />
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

    // ─── Workspace branch: same nav, header and theme as the rest of the workspace (it used to be a generic
    // light page with no nav) ───
    const getGradeColor = (grade: string) => {
        if (grade.startsWith("A")) return "text-green-500"
        if (grade.startsWith("B")) return "text-blue-500"
        if (grade.startsWith("C")) return "text-yellow-500"
        if (grade.startsWith("D")) return "text-amber-500"
        return "text-red-500"
    }

    const getScoreColor = (score: number) => {
        if (score >= 80) return "bg-green-500"
        if (score >= 60) return "bg-blue-500"
        if (score >= 40) return "bg-yellow-500"
        return "bg-red-500"
    }

    const bloomBreakdown = report.reportJson?.bloom_breakdown
    const hasBloomData = bloomBreakdown && Object.values(bloomBreakdown).some(v => v > 0)

    return (
        <div className="theme-workspace flex w-full flex-col overflow-hidden" style={{ height: "100dvh" }}>
            <WorkspaceNavbar />
            <div className="flex-1 min-h-0 overflow-auto" style={{ background: "var(--ws-paper)" }}>
            <PageHeader
                eyebrow="exams · report"
                title={report.examSession.document.title}
                subtitle={<span className="ws-mono" style={{ fontSize: 12 }}>{report.score}% · grade {report.grade}</span>}
                actions={<Button variant="outline" size="sm" onClick={() => router.push("/workspace/examlist")}><ArrowLeft className="h-4 w-4 mr-1.5" />/exams</Button>}
            />
            <div className="max-w-4xl mx-auto space-y-6 p-4 md:p-6">

                <Card className="border-2">
                    <CardContent className="pt-6">
                        <div className="flex flex-col md:flex-row items-center justify-between gap-6">
                            <div className="flex items-center gap-6">
                                <Trophy className={`h-16 w-16 ${getGradeColor(report.grade)}`} />
                                <div>
                                    <p className="text-sm text-muted-foreground">Your Grade</p>
                                    <p className={`text-5xl font-bold ${getGradeColor(report.grade)}`}>{report.grade}</p>
                                </div>
                            </div>
                            <div className="flex-1 max-w-md w-full space-y-2">
                                <div className="flex justify-between"><span className="text-muted-foreground">Score</span><span className="font-bold">{report.score}%</span></div>
                                <Progress value={report.score} className={`h-3 ${getScoreColor(report.score)}`} />
                                {report.reportJson?.questions_attempted !== undefined && (
                                    <p className="text-xs text-right text-muted-foreground">{report.reportJson.questions_correct || 0} / {report.reportJson.questions_attempted} questions correct</p>
                                )}
                            </div>
                        </div>
                    </CardContent>
                </Card>

                {hasBloomData && (
                    <Card>
                        <CardHeader>
                            <CardTitle className="flex items-center gap-2"><Brain className="h-5 w-5 text-primary" /> Bloom&apos;s Taxonomy Analysis</CardTitle>
                            <CardDescription>Your performance across different cognitive levels</CardDescription>
                        </CardHeader>
                        <CardContent>
                            {/* A radar needs at least three axes; with one or two levels it draws a stray line, so the
                                list below carries it alone. */}
                            {Object.values(bloomBreakdown!).filter(v => v != null).length >= 3 && (
                                <BloomTaxonomyChart breakdown={bloomBreakdown!} isClat={false} />
                            )}
                            <div className="grid grid-cols-2 md:grid-cols-3 gap-3 mt-4">
                                {BLOOM_LEVELS.filter(level => bloomBreakdown?.[level.key as keyof BloomBreakdown] != null).map(level => {
                                    const score = bloomBreakdown?.[level.key as keyof BloomBreakdown] || 0
                                    return (
                                        <div key={level.key} className="text-sm">
                                            <div className="flex items-center justify-between">
                                                <span className="font-medium">{level.label}</span>
                                                <span className={`font-bold ${score >= 70 ? 'text-green-500' : score >= 40 ? 'text-yellow-500' : 'text-red-500'}`}>{Math.round(score)}%</span>
                                            </div>
                                            <p className="text-xs text-muted-foreground">{level.description}</p>
                                        </div>
                                    )
                                })}
                            </div>
                        </CardContent>
                    </Card>
                )}

                <Card><CardHeader><CardTitle className="flex items-center gap-2"><Target className="h-5 w-5" /> Overall Feedback</CardTitle></CardHeader>
                    <CardContent><p className="leading-relaxed text-muted-foreground">{report.summary}</p></CardContent>
                </Card>

                <div className="grid md:grid-cols-2 gap-4">
                    <Card><CardHeader><CardTitle className="flex items-center gap-2 text-green-500"><TrendingUp className="h-5 w-5" /> Strengths</CardTitle></CardHeader>
                        <CardContent><ul className="space-y-2">{report.strengths.map((s, i) => (<li key={i} className="flex items-start gap-2"><CheckCircle2 className="h-4 w-4 text-green-500 mt-1 shrink-0" /><span className="text-sm">{s}</span></li>))}</ul></CardContent>
                    </Card>
                    <Card><CardHeader><CardTitle className="flex items-center gap-2 text-amber-500"><TrendingDown className="h-5 w-5" /> Areas for Improvement</CardTitle></CardHeader>
                        <CardContent><ul className="space-y-2">{report.weaknesses.map((w, i) => (<li key={i} className="flex items-start gap-2"><XCircle className="h-4 w-4 text-amber-500 mt-1 shrink-0" /><span className="text-sm">{w}</span></li>))}</ul></CardContent>
                    </Card>
                </div>

                <Card><CardHeader><CardTitle className="flex items-center gap-2"><BookOpen className="h-5 w-5" /> Study Recommendations</CardTitle></CardHeader>
                    <CardContent><ul className="space-y-3">{report.recommendations.map((rec, i) => (<li key={i} className="flex items-start gap-3 p-3 rounded-lg bg-muted/50"><Badge variant="outline" className="shrink-0">{i + 1}</Badge><span className="text-sm">{rec}</span></li>))}</ul></CardContent>
                </Card>

                {report.reportJson?.question_results && report.reportJson.question_results.length > 0 && (
                    <Card><CardHeader><CardTitle>Question-by-Question Analysis</CardTitle><CardDescription>Click on each question to see detailed feedback</CardDescription></CardHeader>
                        <CardContent className="space-y-4">{report.reportJson.question_results.map((q, idx) => (<QuestionCard key={idx} question={q} index={idx} isClat={false} />))}</CardContent>
                    </Card>
                )}

                <div className="flex justify-center gap-4 py-6">
                    <Button variant="outline" onClick={() => router.push("/workspace/examlist")}>Back to exams</Button>
                    <Button onClick={() => router.push(`/workspace/chat?doc=${report.examSession.document.id}`)}>Practise this document in chat</Button>
                </div>
            </div>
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
