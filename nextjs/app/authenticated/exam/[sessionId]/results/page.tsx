"use client"

import { useState, useEffect, useMemo, Suspense } from "react"
import { useParams, useRouter, useSearchParams } from "next/navigation"
import Link from "next/link"
import { Source_Serif_4 } from "next/font/google"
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
    Scale,
    Check,
    X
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

const serifFont = Source_Serif_4({
    subsets: ["latin"],
    weight: ["400", "500", "600"],
    variable: "--font-serif-results",
})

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
    // TODO: populate from Python correction agent
    passage_id?: string
    passage_title?: string
    passage_text?: string
    section?: string   // "Constitutional Law" | "Criminal Law" | etc.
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
        // TODO: populate from Python correction agent
        section_breakdown?: SectionBreakdown[]
        top_line_insight?: string
        passage_patterns?: Record<string, string>
    } | null
    examSession: {
        document: { title: string }
        questionPaper: { numQuestions: number; duration: number }
    }
}

// Bloom's taxonomy levels with friendly labels
const BLOOM_LEVELS = [
    { key: "remember", label: "Remember", description: "Recall facts and basic concepts" },
    { key: "understand", label: "Understand", description: "Explain ideas or concepts" },
    { key: "apply", label: "Apply", description: "Use information in new situations" },
    { key: "analyze", label: "Analyze", description: "Draw connections among ideas" },
    { key: "evaluate", label: "Evaluate", description: "Justify a decision or course of action" },
    { key: "create", label: "Create", description: "Produce new or original work" },
]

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
                    <PolarAngleAxis
                        dataKey="subject"
                        tick={{ fill: isClat ? '#ffffff99' : '#6b7280', fontSize: 12 }}
                    />
                    <PolarRadiusAxis
                        angle={30}
                        domain={[0, 100]}
                        tick={{ fill: isClat ? '#ffffff66' : '#9ca3af', fontSize: 10 }}
                    />
                    <Radar
                        name="Score"
                        dataKey="score"
                        stroke={accentColor}
                        fill={accentColor}
                        fillOpacity={0.3}
                        strokeWidth={2}
                    />
                    <Tooltip
                        formatter={(value: number) => [`${Math.round(value)}%`, 'Score']}
                        contentStyle={{
                            backgroundColor: isClat ? '#1a1a1a' : 'white',
                            border: isClat ? '1px solid #ffffff20' : '1px solid #e5e7eb',
                            borderRadius: '8px',
                            color: isClat ? '#ffffff' : undefined,
                        }}
                    />
                </RadarChart>
            </ResponsiveContainer>
        </div>
    )
}

function QuestionCard({ question, index, isClat }: { question: QuestionResult; index: number; isClat: boolean }) {
    const [expanded, setExpanded] = useState(false)
    const hasDetails = (question.key_points_covered?.length || 0) > 0 ||
                      (question.key_points_missed?.length || 0) > 0 ||
                      question.improvement_tips

    return (
        <div className={`p-4 rounded-lg border ${isClat ? "border-white/10 bg-white/5" : "bg-card"}`}>
            {/* Header */}
            <div className="flex items-start justify-between gap-4 mb-3">
                <div className="flex items-center gap-2 flex-wrap">
                    <Badge variant={question.score >= 0.7 ? "default" : question.score >= 0.4 ? "secondary" : "destructive"}>
                        Q{question.question_index + 1}
                    </Badge>
                    {question.bloom_level && (
                        <Badge variant="outline" className={`capitalize text-xs ${isClat ? "border-white/20 text-white/70" : ""}`}>
                            {question.bloom_level}
                        </Badge>
                    )}
                    {question.difficulty && (
                        <Badge variant="outline" className={`capitalize text-xs ${isClat ? "border-white/20 text-white/70" : ""}`}>
                            {question.difficulty}
                        </Badge>
                    )}
                    {question.is_correct === true && <CheckCircle2 className="h-4 w-4 text-green-500" />}
                    {question.is_correct === false && <XCircle className="h-4 w-4 text-red-500" />}
                </div>
                <span className={`text-sm font-bold ${isClat ? "text-white" : ""}`}>{Math.round(question.score * 100)}%</span>
            </div>

            {/* Question Text */}
            <p className={`text-sm font-medium mb-2 ${isClat ? "text-white" : ""}`}>{question.question_text}</p>

            {/* User Answer Summary (if available) */}
            {question.user_answer_summary && (
                <div className={`text-sm p-2 rounded mb-2 ${isClat ? "text-white/60 bg-white/5" : "text-muted-foreground bg-muted/50"}`}>
                    <span className="font-medium">Your answer: </span>
                    {question.user_answer_summary}
                </div>
            )}

            {/* Feedback */}
            <p className={`text-sm ${isClat ? "text-white/60" : "text-muted-foreground"}`}>{question.feedback}</p>

            {/* Expandable Details */}
            {hasDetails && (
                <>
                    <button
                        onClick={() => setExpanded(!expanded)}
                        className={`flex items-center gap-1 text-sm mt-3 hover:underline ${isClat ? "text-amber-400" : "text-primary"}`}
                    >
                        {expanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
                        {expanded ? "Hide details" : "Show details"}
                    </button>

                    {expanded && (
                        <div className={`mt-3 pt-3 border-t space-y-3 ${isClat ? "border-white/10" : ""}`}>
                            {/* Key Points Covered */}
                            {question.key_points_covered && question.key_points_covered.length > 0 && (
                                <div>
                                    <p className="text-xs font-medium text-green-500 mb-1 flex items-center gap-1">
                                        <CheckCircle2 className="h-3 w-3" /> Key Points Covered
                                    </p>
                                    <ul className={`text-xs space-y-1 ml-4 ${isClat ? "text-white/50" : "text-muted-foreground"}`}>
                                        {question.key_points_covered.map((point, i) => (
                                            <li key={i} className="list-disc">{point}</li>
                                        ))}
                                    </ul>
                                </div>
                            )}

                            {/* Key Points Missed */}
                            {question.key_points_missed && question.key_points_missed.length > 0 && (
                                <div>
                                    <p className="text-xs font-medium text-amber-500 mb-1 flex items-center gap-1">
                                        <XCircle className="h-3 w-3" /> Key Points Missed
                                    </p>
                                    <ul className={`text-xs space-y-1 ml-4 ${isClat ? "text-white/50" : "text-muted-foreground"}`}>
                                        {question.key_points_missed.map((point, i) => (
                                            <li key={i} className="list-disc">{point}</li>
                                        ))}
                                    </ul>
                                </div>
                            )}

                            {/* Improvement Tips */}
                            {question.improvement_tips && (
                                <div className={`p-2 rounded ${isClat ? "bg-amber-500/10 border border-amber-500/20" : "bg-blue-50"}`}>
                                    <p className={`text-xs font-medium mb-1 flex items-center gap-1 ${isClat ? "text-amber-400" : "text-blue-600"}`}>
                                        <Lightbulb className="h-3 w-3" /> How to Improve
                                    </p>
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

// ─── Passage grouping helper ───
type PassageGroup = {
    id: string
    title: string
    section?: string
    text?: string
    questions: QuestionResult[]
    correct: number
    total: number
}

function groupByPassage(questions: QuestionResult[]): PassageGroup[] {
    const map = new Map<string, PassageGroup>()
    let ungroupedIdx = 0

    for (const q of questions) {
        const pid = q.passage_id ?? `__ungrouped_${ungroupedIdx++}`
        if (!map.has(pid)) {
            map.set(pid, {
                id: pid,
                title: q.passage_title ?? `Passage ${map.size + 1}`,
                section: q.section,
                text: q.passage_text,
                questions: [],
                correct: 0,
                total: 0,
            })
        }
        const g = map.get(pid)!
        g.questions.push(q)
        g.total++
        if (q.is_correct) g.correct++
    }

    return Array.from(map.values())
}

function deriveSections(questions: QuestionResult[], provided?: SectionBreakdown[]): SectionBreakdown[] {
    if (provided && provided.length > 0) return provided
    const map = new Map<string, { correct: number; total: number }>()
    for (const q of questions) {
        const sec = q.section ?? "General"
        if (!map.has(sec)) map.set(sec, { correct: 0, total: 0 })
        const s = map.get(sec)!
        s.total++
        if (q.is_correct) s.correct++
    }
    return Array.from(map.entries()).map(([section, v]) => ({ section, ...v }))
}

// ─── CLAT Passage Card ───
function ClatPassageCard({ group, passagePattern }: { group: PassageGroup; passagePattern?: string }) {
    const [showFull, setShowFull] = useState(false)

    return (
        <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] overflow-hidden">
            {/* Passage header */}
            <div className="flex items-center justify-between px-5 py-4 border-b border-white/[0.06]">
                <div className="flex flex-col gap-0.5">
                    <span className="text-sm font-medium tracking-tight">{group.title}</span>
                    {group.section && (
                        <span className="text-[11px] text-white/40 tracking-wider uppercase">{group.section}</span>
                    )}
                </div>
                <span className="text-[13px] text-white/60">
                    <b className="text-white font-medium">{group.correct}</b> / {group.total} correct
                </span>
            </div>

            {/* Passage body */}
            {group.text && (
                <div className="px-5 py-4 bg-black/25">
                    <div className={`${serifFont.className} text-[13px] text-white/55 leading-[1.75] relative ${!showFull ? "max-h-[62px] overflow-hidden" : ""}`}>
                        {group.text}
                        {!showFull && (
                            <div className="absolute inset-x-0 bottom-0 h-[26px] bg-gradient-to-t from-black/60 to-transparent" />
                        )}
                    </div>
                    <button
                        onClick={() => setShowFull(!showFull)}
                        className="text-[11px] text-amber-400 mt-2 hover:underline"
                    >
                        {showFull ? "Hide passage" : "Show full passage"}
                    </button>
                </div>
            )}

            {/* Question rows */}
            <div className="py-1.5">
                {group.questions.map((q, i) => (
                    <div key={i} className={`grid grid-cols-[22px_1fr_auto] gap-3 px-5 py-3 items-start ${i > 0 ? "border-t border-white/[0.05]" : ""}`}>
                        {/* Icon */}
                        <span className="mt-0.5">
                            {q.is_correct ? (
                                <Check className="h-3.5 w-3.5 text-emerald-400" strokeWidth={2.5} />
                            ) : (
                                <X className="h-3.5 w-3.5 text-red-400" strokeWidth={2.5} />
                            )}
                        </span>

                        {/* Body */}
                        <div>
                            <div className="text-[13.5px] font-medium leading-snug">{q.question_text}</div>
                            <div className="text-[10.5px] text-white/35 mt-0.5 tracking-wider uppercase">
                                Q{q.question_index + 1}{q.bloom_level ? ` · ${q.bloom_level}` : ""}
                            </div>

                            {/* User answer - only on wrong */}
                            {!q.is_correct && q.user_answer_summary && (
                                <div className="text-[12.5px] text-white/45 mt-2 font-mono bg-white/[0.03] border-l-2 border-red-400 px-2.5 py-1.5 rounded-sm">
                                    You said: &ldquo;{q.user_answer_summary}&rdquo;
                                </div>
                            )}

                            {/* Feedback - only on wrong */}
                            {!q.is_correct && q.feedback && (
                                <div className="text-[12.5px] text-white/55 mt-2 leading-relaxed">
                                    {q.feedback}
                                </div>
                            )}
                        </div>

                        {/* Score */}
                        <div className="text-xs text-white/50 text-right whitespace-nowrap">
                            <b className="text-white font-medium">{q.is_correct ? 1 : 0}</b>/1
                        </div>
                    </div>
                ))}
            </div>

            {/* Pattern strip */}
            {passagePattern && (
                <div className="px-5 py-3.5 bg-amber-500/[0.06] border-t border-amber-500/15">
                    <div className="text-[10.5px] text-amber-400 tracking-wider uppercase mb-1">Pattern</div>
                    <div className="text-[13px] text-white/75 leading-relaxed">{passagePattern}</div>
                </div>
            )}
        </div>
    )
}

// ─── CLAT Results (new design) ───
function ClatResults({ report }: { report: Report }) {
    const router = useRouter()
    const [bloomExpanded, setBloomExpanded] = useState(false)

    const questions = report.reportJson?.question_results ?? []
    const correct = report.reportJson?.questions_correct ?? questions.filter(q => q.is_correct).length
    const total = report.reportJson?.questions_attempted ?? questions.length
    const pct = total > 0 ? Math.round((correct / total) * 100) : 0
    const duration = report.examSession.questionPaper.duration
    const durationStr = duration >= 60 ? `${Math.floor(duration / 60)} min ${duration % 60 > 0 ? `${duration % 60} s` : ""}`.trim() : `${duration} s`

    const sections = useMemo(() => deriveSections(questions, report.reportJson?.section_breakdown), [questions, report.reportJson?.section_breakdown])
    const passages = useMemo(() => groupByPassage(questions), [questions])
    const hasPassages = passages.some(p => p.id && !p.id.startsWith("__ungrouped"))

    const bloomBreakdown = report.reportJson?.bloom_breakdown
    const hasBloomData = bloomBreakdown && Object.values(bloomBreakdown).some(v => v != null && v > 0)

    const passagePatterns = report.reportJson?.passage_patterns

    return (
        <div className={`min-h-screen bg-black text-white pt-20 ${serifFont.variable}`}>
            {/* Header */}
            <header className="fixed top-0 left-0 right-0 z-50">
                <div className="absolute inset-0 bg-black/60 backdrop-blur-xl border-b border-white/[0.08]" />
                <div className="relative max-w-[860px] mx-auto flex h-14 items-center justify-between px-5">
                    <Link href="/clat" className="text-[15px] font-medium tracking-tight" style={{ fontFamily: "'Clash Display', sans-serif" }}>
                        VOXAM
                    </Link>
                    <span className="flex items-center gap-1.5 text-[11px] text-amber-400">
                        <span className="w-1 h-1 rounded-full bg-amber-400" />
                        CLAT Legal Reasoning beta
                    </span>
                </div>
            </header>

            <div className="max-w-[860px] mx-auto px-5 pb-8">
                {/* Back */}
                <button
                    onClick={() => router.push("/clat")}
                    className="flex items-center gap-2 text-[13px] text-white/50 hover:text-white/70 transition-colors pt-4 pb-2"
                >
                    <ArrowLeft className="h-3.5 w-3.5" />
                    Back to CLAT
                </button>

                {/* Title */}
                <h1 className="text-[22px] font-medium tracking-tight pt-1 pb-1.5" style={{ fontFamily: "'Clash Display', sans-serif" }}>
                    Your results
                </h1>
                <p className="text-[13px] text-white/40 pb-5">
                    {new Date().toLocaleDateString("en-IN", { month: "short", day: "numeric" })}
                    {" · "}{durationStr}
                    {hasPassages && <>{" · "}{passages.length} passages, {total} questions</>}
                    {!hasPassages && <>{" · "}{total} questions</>}
                </p>

                {/* ── Score card ── */}
                <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-5 mb-5">
                    <div className="grid grid-cols-1 md:grid-cols-[1fr_auto] gap-5 md:gap-8 items-end">
                        <div>
                            <div className={`${serifFont.className} text-[68px] md:text-[88px] font-medium tracking-tighter leading-none`}>
                                {correct}<span className="text-white/25 font-normal">/{total}</span>
                            </div>
                            <div className="text-xs text-white/40 mt-3 tracking-wide">
                                {pct} per cent
                                {/* TODO: percentile from backend */}
                            </div>
                        </div>
                        <div className="flex flex-row md:flex-col items-baseline md:items-end gap-3.5">
                            <span className="text-[11px] text-white/40 tracking-wider uppercase">Grade</span>
                            <span className="text-[42px] font-medium text-amber-400 leading-none tracking-tight" style={{ fontFamily: "'Clash Display', sans-serif" }}>
                                {report.grade}
                            </span>
                        </div>
                    </div>
                </div>

                {/* ── Section performance ── */}
                {sections.length > 0 && (
                    <div className="mb-5">
                        <h2 className="text-[11px] font-medium tracking-[0.14em] uppercase text-white/40 mb-3.5">Where you stand, by topic</h2>
                        <div className="rounded-xl border border-amber-500/20 bg-white/[0.03] p-5">
                            {/* Top-line insight */}
                            {(report.reportJson?.top_line_insight || report.summary) && (
                                <p className="text-[15px] leading-relaxed text-white/80 mb-5">
                                    {report.reportJson?.top_line_insight || report.summary}
                                </p>
                            )}

                            {sections.map((sec, i) => {
                                const secPct = sec.total > 0 ? Math.round((sec.correct / sec.total) * 100) : 0
                                return (
                                    <div key={i} className={`py-3.5 ${i > 0 ? "border-t border-white/[0.05]" : ""}`}>
                                        <div className="flex justify-between items-baseline mb-2">
                                            <span className="text-sm font-medium">{sec.section}</span>
                                            <span className="text-[13px] text-white/50">
                                                <b className="text-white font-medium">{sec.correct}</b> / {sec.total} · {secPct}%
                                            </span>
                                        </div>
                                        <div className="h-[5px] bg-white/[0.06] rounded-full overflow-hidden">
                                            <div
                                                className={`h-full rounded-full ${secPct >= 70 ? "bg-amber-400" : "bg-amber-500/55"}`}
                                                style={{ width: `${secPct}%` }}
                                            />
                                        </div>
                                        {sec.note && (
                                            <p className="text-xs text-white/40 mt-2 leading-relaxed">{sec.note}</p>
                                        )}
                                    </div>
                                )
                            })}
                        </div>
                    </div>
                )}

                {/* ── By passage ── */}
                {questions.length > 0 && (
                    <div className="mb-5">
                        <h2 className="text-[11px] font-medium tracking-[0.14em] uppercase text-white/40 mb-3.5">
                            {hasPassages ? "By passage" : "Question breakdown"}
                        </h2>
                        <div className="space-y-3.5">
                            {passages.map((g) => (
                                <ClatPassageCard
                                    key={g.id}
                                    group={g}
                                    passagePattern={passagePatterns?.[g.id]}
                                />
                            ))}
                        </div>
                    </div>
                )}

                {/* ── What to work on next ── */}
                {report.recommendations.length > 0 && (
                    <div className="mb-5">
                        <h2 className="text-[11px] font-medium tracking-[0.14em] uppercase text-white/40 mb-3.5">What to work on next</h2>
                        <div className="space-y-2">
                            {report.recommendations.slice(0, 3).map((rec, i) => (
                                <div key={i} className="grid grid-cols-[24px_1fr_auto] gap-3 px-4 py-3.5 bg-white/[0.03] border border-white/[0.08] rounded-[10px] items-center">
                                    <span className="text-[11px] text-white/35 font-mono">{String(i + 1).padStart(2, "0")}</span>
                                    <div className="text-[13px] text-white/80 leading-snug">{rec}</div>
                                    <span className="text-[11px] text-amber-400">Study →</span>
                                </div>
                            ))}
                        </div>
                    </div>
                )}

                {/* ── Strengths / Focus areas ── */}
                {(report.strengths.length > 0 || report.weaknesses.length > 0) && (
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5 mb-5">
                        {report.strengths.length > 0 && (
                            <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-4">
                                <h3 className="text-[11px] font-medium tracking-[0.14em] uppercase text-emerald-400 mb-3">Strengths</h3>
                                <ul className="space-y-1.5">
                                    {report.strengths.map((s, i) => (
                                        <li key={i} className="text-[13px] text-white/70 leading-relaxed pl-3.5 relative">
                                            <span className="absolute left-0 top-[10px] w-1 h-1 rounded-full bg-emerald-400" />
                                            {s}
                                        </li>
                                    ))}
                                </ul>
                            </div>
                        )}
                        {report.weaknesses.length > 0 && (
                            <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-4">
                                <h3 className="text-[11px] font-medium tracking-[0.14em] uppercase text-amber-500 mb-3">Focus areas</h3>
                                <ul className="space-y-1.5">
                                    {report.weaknesses.map((w, i) => (
                                        <li key={i} className="text-[13px] text-white/70 leading-relaxed pl-3.5 relative">
                                            <span className="absolute left-0 top-[10px] w-1 h-1 rounded-full bg-amber-500" />
                                            {w}
                                        </li>
                                    ))}
                                </ul>
                            </div>
                        )}
                    </div>
                )}

                {/* ── Cognitive breakdown (Bloom) — collapsed ── */}
                {hasBloomData && (
                    <div className="rounded-xl border border-white/[0.06] bg-white/[0.02] px-4 py-4 mb-5">
                        <button
                            onClick={() => setBloomExpanded(!bloomExpanded)}
                            className="w-full flex items-center justify-between"
                        >
                            <span className="text-[12.5px] text-white/55">
                                <b className="text-white/75 font-medium">Cognitive breakdown</b> · how you&apos;re thinking, by Bloom level
                            </span>
                            <span className="text-[12.5px] text-white/55">
                                {bloomExpanded ? "Collapse ↑" : "Expand ↓"}
                            </span>
                        </button>

                        {bloomExpanded && (
                            <>
                                <p className="text-[11px] text-white/35 mt-1 leading-relaxed">
                                    Useful if you want to know whether the issue is recall, application, or analysis - rather than a specific topic.
                                </p>
                                <div className="grid grid-cols-3 md:grid-cols-6 gap-2 mt-3.5">
                                    {BLOOM_LEVELS.map(level => {
                                        const val = bloomBreakdown?.[level.key as keyof BloomBreakdown]
                                        if (val == null) return null
                                        return (
                                            <div key={level.key} className="flex flex-col gap-1">
                                                <span className="text-[10px] text-white/40 tracking-wide">{level.label}</span>
                                                <div className="h-[3px] bg-white/[0.06] rounded-full overflow-hidden">
                                                    <div className="h-full bg-white/50 rounded-full" style={{ width: `${val}%` }} />
                                                </div>
                                                <span className="text-[11px] text-white/70">{Math.round(val)}</span>
                                            </div>
                                        )
                                    })}
                                </div>
                            </>
                        )}
                    </div>
                )}

                {/* ── Divider + Actions ── */}
                <div className="h-px bg-white/[0.06] my-2.5" />
                <div className="flex gap-2.5 pt-1.5 pb-6">
                    <button
                        onClick={() => router.push("/clat")}
                        className="flex-1 py-3 rounded-full text-[13px] font-medium text-white/70 border border-white/[0.12] hover:bg-white/[0.05] transition-colors"
                    >
                        Back to CLAT
                    </button>
                    <button
                        onClick={() => router.push("/clat/pre-exam")}
                        className="flex-1 py-3 rounded-full text-[13px] font-medium bg-amber-400 text-black hover:bg-amber-300 transition-colors"
                    >
                        Take another exam
                    </button>
                </div>
            </div>
        </div>
    )
}

function ResultsContent() {
    const params = useParams()
    const router = useRouter()
    const searchParams = useSearchParams()
    const sessionId = params.sessionId as string
    const isClat = searchParams.get("clat") === "true"

    const [report, setReport] = useState<Report | null>(null)
    const [loading, setLoading] = useState(true)
    const [error, setError] = useState<string | null>(null)
    const [loadingMessage, setLoadingMessage] = useState("Loading your results...")
    const [retryCount, setRetryCount] = useState(0)

    useEffect(() => {
        let cancelled = false
        let attempts = 0
        const MAX_ATTEMPTS = 48 // 4 min at 5s intervals

        const messages = [
            "Analyzing your responses...",
            "Evaluating key concepts...",
            "Generating detailed feedback...",
        ]

        const messageInterval = setInterval(() => {
            if (attempts < 3) setLoadingMessage(messages[0])
            else if (attempts < 10) setLoadingMessage(messages[1])
            else setLoadingMessage(messages[2])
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
                attempts++
                await new Promise(r => setTimeout(r, 5000))
            }
            if (!cancelled) {
                setError("Report generation is taking longer than expected. Please refresh the page.")
                setLoading(false)
            }
        }

        pollReport()
        return () => {
            cancelled = true
            clearInterval(messageInterval)
        }
    }, [sessionId, retryCount])

    const backPath = isClat ? "/clat" : "/authenticated/examlist"

    if (loading) {
        return (
            <div className={`min-h-screen flex items-center justify-center ${isClat ? "bg-black" : ""}`}>
                <div className="text-center space-y-4">
                    <Loader2 className={`h-12 w-12 animate-spin mx-auto ${isClat ? "text-amber-500" : "text-primary"}`} />
                    <p className={isClat ? "text-white/50" : "text-muted-foreground"}>{loadingMessage}</p>
                </div>
            </div>
        )
    }

    if (error || !report) {
        return (
            <div className={`min-h-screen flex items-center justify-center ${isClat ? "bg-black" : ""}`}>
                <div className={`max-w-md rounded-2xl border p-6 text-center space-y-4 ${isClat ? "border-white/10 bg-white/5" : "bg-card border"}`}>
                    <AlertCircle className="h-12 w-12 mx-auto text-red-500" />
                    <p className="text-red-500">{error || "Report not found"}</p>
                    <div className="flex gap-3 justify-center">
                        <Button
                            variant="outline"
                            onClick={() => { setError(null); setLoading(true); setLoadingMessage("Retrying..."); setRetryCount(c => c + 1) }}
                            className={isClat ? "border-white/20 text-white hover:bg-white/10" : ""}
                        >
                            Retry
                        </Button>
                        <Button
                            onClick={() => router.push(backPath)}
                            className={isClat ? "bg-amber-500 hover:bg-amber-600 text-black font-semibold" : ""}
                        >
                            {isClat ? "Back to CLAT" : "Back to Exams"}
                        </Button>
                    </div>
                </div>
            </div>
        )
    }

    // ─── CLAT branch: new design ───
    if (isClat) {
        return <ClatResults report={report} />
    }

    // ─── Generic VOXAM branch (unchanged) ───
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
    const cardCls = ""
    const mutedText = "text-muted-foreground"

    return (
        <div className="min-h-screen p-4 md:p-8 bg-background">
            <div className="max-w-4xl mx-auto space-y-6">
                {/* Header */}
                <div className="flex items-center gap-4">
                    <Button variant="ghost" size="icon" onClick={() => router.push("/authenticated/examlist")}>
                        <ArrowLeft className="h-5 w-5" />
                    </Button>
                    <div>
                        <h1 className="text-2xl font-bold">Exam Results</h1>
                        <p className={mutedText}>{report.examSession.document.title}</p>
                    </div>
                </div>

                {/* Score Card */}
                <Card className="border-2">
                    <CardContent className="pt-6">
                        <div className="flex flex-col md:flex-row items-center justify-between gap-6">
                            <div className="flex items-center gap-6">
                                <Trophy className={`h-16 w-16 ${getGradeColor(report.grade)}`} />
                                <div>
                                    <p className={`text-sm ${mutedText}`}>Your Grade</p>
                                    <p className={`text-5xl font-bold ${getGradeColor(report.grade)}`}>{report.grade}</p>
                                </div>
                            </div>
                            <div className="flex-1 max-w-md w-full space-y-2">
                                <div className="flex justify-between">
                                    <span className={mutedText}>Score</span>
                                    <span className="font-bold">{report.score}%</span>
                                </div>
                                <Progress value={report.score} className={`h-3 ${getScoreColor(report.score)}`} />
                                {report.reportJson?.questions_attempted !== undefined && (
                                    <p className={`text-xs text-right ${mutedText}`}>
                                        {report.reportJson.questions_correct || 0} / {report.reportJson.questions_attempted} questions correct
                                    </p>
                                )}
                            </div>
                        </div>
                    </CardContent>
                </Card>

                {/* Bloom's Taxonomy Chart */}
                {hasBloomData && (
                    <Card className={cardCls}>
                        <CardHeader>
                            <CardTitle className="flex items-center gap-2">
                                <Brain className="h-5 w-5 text-primary" />
                                Bloom&apos;s Taxonomy Analysis
                            </CardTitle>
                            <CardDescription>Your performance across different cognitive levels</CardDescription>
                        </CardHeader>
                        <CardContent>
                            <BloomTaxonomyChart breakdown={bloomBreakdown!} isClat={false} />
                            <div className="grid grid-cols-2 md:grid-cols-3 gap-3 mt-4">
                                {BLOOM_LEVELS.filter(level => bloomBreakdown?.[level.key as keyof BloomBreakdown] != null).map(level => {
                                    const score = bloomBreakdown?.[level.key as keyof BloomBreakdown] || 0
                                    return (
                                        <div key={level.key} className="text-sm">
                                            <div className="flex items-center justify-between">
                                                <span className="font-medium">{level.label}</span>
                                                <span className={`font-bold ${score >= 70 ? 'text-green-500' : score >= 40 ? 'text-yellow-500' : 'text-red-500'}`}>
                                                    {Math.round(score)}%
                                                </span>
                                            </div>
                                            <p className={`text-xs ${mutedText}`}>{level.description}</p>
                                        </div>
                                    )
                                })}
                            </div>
                        </CardContent>
                    </Card>
                )}

                {/* Summary */}
                <Card className={cardCls}>
                    <CardHeader>
                        <CardTitle className="flex items-center gap-2">
                            <Target className="h-5 w-5" />
                            Overall Feedback
                        </CardTitle>
                    </CardHeader>
                    <CardContent>
                        <p className={`leading-relaxed ${mutedText}`}>{report.summary}</p>
                    </CardContent>
                </Card>

                {/* Strengths & Weaknesses */}
                <div className="grid md:grid-cols-2 gap-4">
                    <Card className={cardCls}>
                        <CardHeader>
                            <CardTitle className="flex items-center gap-2 text-green-500">
                                <TrendingUp className="h-5 w-5" />
                                Strengths
                            </CardTitle>
                        </CardHeader>
                        <CardContent>
                            <ul className="space-y-2">
                                {report.strengths.map((strength, idx) => (
                                    <li key={idx} className="flex items-start gap-2">
                                        <CheckCircle2 className="h-4 w-4 text-green-500 mt-1 shrink-0" />
                                        <span className="text-sm">{strength}</span>
                                    </li>
                                ))}
                            </ul>
                        </CardContent>
                    </Card>
                    <Card className={cardCls}>
                        <CardHeader>
                            <CardTitle className="flex items-center gap-2 text-amber-500">
                                <TrendingDown className="h-5 w-5" />
                                Areas for Improvement
                            </CardTitle>
                        </CardHeader>
                        <CardContent>
                            <ul className="space-y-2">
                                {report.weaknesses.map((weakness, idx) => (
                                    <li key={idx} className="flex items-start gap-2">
                                        <XCircle className="h-4 w-4 text-amber-500 mt-1 shrink-0" />
                                        <span className="text-sm">{weakness}</span>
                                    </li>
                                ))}
                            </ul>
                        </CardContent>
                    </Card>
                </div>

                {/* Recommendations */}
                <Card className={cardCls}>
                    <CardHeader>
                        <CardTitle className="flex items-center gap-2">
                            <BookOpen className="h-5 w-5" />
                            Study Recommendations
                        </CardTitle>
                    </CardHeader>
                    <CardContent>
                        <ul className="space-y-3">
                            {report.recommendations.map((rec, idx) => (
                                <li key={idx} className="flex items-start gap-3 p-3 rounded-lg bg-muted/50">
                                    <Badge variant="outline" className="shrink-0">{idx + 1}</Badge>
                                    <span className="text-sm">{rec}</span>
                                </li>
                            ))}
                        </ul>
                    </CardContent>
                </Card>

                {/* Question Breakdown */}
                {report.reportJson?.question_results && report.reportJson.question_results.length > 0 && (
                    <Card className={cardCls}>
                        <CardHeader>
                            <CardTitle>Question-by-Question Analysis</CardTitle>
                            <CardDescription>Click on each question to see detailed feedback, key points, and improvement tips</CardDescription>
                        </CardHeader>
                        <CardContent className="space-y-4">
                            {report.reportJson.question_results.map((q, idx) => (
                                <QuestionCard key={idx} question={q} index={idx} isClat={false} />
                            ))}
                        </CardContent>
                    </Card>
                )}

                {/* Actions */}
                <div className="flex justify-center gap-4 py-6">
                    <Button variant="outline" onClick={() => router.push("/authenticated/examlist")}>
                        Back to Exams
                    </Button>
                    <Button onClick={() => router.push("/authenticated/chat")}>
                        Practice More in Chat
                    </Button>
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
