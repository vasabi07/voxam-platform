"use client"

import { useState, useMemo } from "react"
import { useRouter } from "next/navigation"
import Link from "next/link"
import { Source_Serif_4 } from "next/font/google"
import { ArrowLeft, Check, X } from "lucide-react"

const serifFont = Source_Serif_4({
    subsets: ["latin"],
    weight: ["400", "500", "600"],
    variable: "--font-serif-results",
})

// ─── Types ───

type QuestionResult = {
    question_index: number
    question_text: string
    bloom_level?: string
    user_answer_summary?: string
    score: number
    feedback: string
    is_correct: boolean | null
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

type BloomBreakdown = {
    remember?: number
    understand?: number
    apply?: number
    analyze?: number
    evaluate?: number
    create?: number
}

// ─── Mock data matching the HTML mockup ───

const CLAT_MOCK = {
    score: 70,
    grade: "B",
    strengths: [
        "Identifying the constitutional right at issue and the remedy route",
        "Defining core criminal concepts and applying them to clean facts",
        "Reading speed - you finished two minutes under time",
    ],
    weaknesses: [
        "Treating constitutional rights as absolute instead of qualified",
        "Edge-case doctrines: strict vs absolute, transferred malice",
        "Reading restriction clauses in full before answering",
    ],
    recommendations: [
        "Re-read Art 19(2)-19(6) on reasonable restrictions. Three standard CLAT traps live here: public order, decency, sovereignty.",
        "M C Mehta v UOI - strict vs absolute liability. The one case that settles Q8. Read the holding, not just the facts.",
        "Transferred malice doctrine, with IPC illustrations. This shows up in CLAT almost every other year.",
    ],
    summary: "You held up well on constitutional fundamentals - identifying the right, distinguishing 19(1)(a) from (b). Criminal law tripped you up on edge cases: reasonable restrictions, strict vs absolute liability, and transferred malice.",
    reportJson: {
        bloom_breakdown: {
            remember: 92,
            understand: 80,
            apply: 70,
            analyze: 55,
            evaluate: 60,
        } as BloomBreakdown,
        questions_attempted: 10,
        questions_correct: 7,
        top_line_insight: "You held up well on constitutional fundamentals - identifying the right, distinguishing 19(1)(a) from (b). Criminal law tripped you up on edge cases: reasonable restrictions, strict vs absolute liability, and transferred malice.",
        section_breakdown: [
            { section: "Constitutional law", correct: 4, total: 5, note: "Solid on identification and remedies. Lost marks only on restrictions under Art 19(2)." },
            { section: "Criminal law", correct: 3, total: 5, note: "Comfortable with core mens rea. Edge-case liability and transferred malice need revisiting." },
        ] as SectionBreakdown[],
        passage_patterns: {
            "passage-1": "You identify rights cleanly but treat them as absolute. Re-read Art 19(2)-19(6) on when restrictions are permitted.",
            "passage-2": "Concept and application are fine. Doctrine-level distinctions broke down. Both wrong answers flattened a nuance the passage actually spelt out.",
        } as Record<string, string>,
        question_results: [
            {
                question_index: 0, question_text: "Identify the constitutional right at stake",
                bloom_level: "Identification", score: 1, feedback: "", is_correct: true,
                passage_id: "passage-1", passage_title: "Passage 1 - Article 19 and freedom of speech", section: "Constitutional law",
                passage_text: "Article 19 of the Constitution guarantees certain freedoms to all citizens, including the right to freedom of speech and expression under clause (1)(a) and the right to assemble peaceably under clause (1)(b). These rights are not absolute - clauses (2) through (6) permit the State to impose reasonable restrictions in the interests of sovereignty, public order, decency and morality...",
            },
            {
                question_index: 1, question_text: "Apply the principle to the fact scenario",
                bloom_level: "Application", score: 1, feedback: "", is_correct: true,
                passage_id: "passage-1", passage_title: "Passage 1 - Article 19 and freedom of speech", section: "Constitutional law",
                passage_text: "Article 19 of the Constitution guarantees certain freedoms to all citizens...",
            },
            {
                question_index: 2, question_text: "Is the State's restriction valid under Art 19(2)?",
                bloom_level: "Reasonable restrictions", score: 0, is_correct: false,
                user_answer_summary: "B - the restriction is unconstitutional because Article 19 protects all speech.",
                feedback: "Answer is D. The passage spells out that Art 19 rights allow reasonable restrictions for public order. You identified the right correctly but defended it as absolute - the trap was in clause (2).",
                passage_id: "passage-1", passage_title: "Passage 1 - Article 19 and freedom of speech", section: "Constitutional law",
                passage_text: "Article 19 of the Constitution guarantees certain freedoms to all citizens...",
            },
            {
                question_index: 3, question_text: "Distinguish 19(1)(a) from 19(1)(b)",
                bloom_level: "Analysis", score: 1, feedback: "", is_correct: true,
                passage_id: "passage-1", passage_title: "Passage 1 - Article 19 and freedom of speech", section: "Constitutional law",
                passage_text: "Article 19 of the Constitution guarantees certain freedoms to all citizens...",
            },
            {
                question_index: 4, question_text: "Identify the appropriate remedy",
                bloom_level: "Remedies", score: 1, feedback: "", is_correct: true,
                passage_id: "passage-1", passage_title: "Passage 1 - Article 19 and freedom of speech", section: "Constitutional law",
                passage_text: "Article 19 of the Constitution guarantees certain freedoms to all citizens...",
            },
            {
                question_index: 5, question_text: "Define mens rea in your own terms",
                bloom_level: "Concept", score: 1, feedback: "", is_correct: true,
                passage_id: "passage-2", passage_title: "Passage 2 - Mens rea and criminal liability", section: "Criminal law",
                passage_text: "Mens rea, the guilty mind, is a fundamental element of criminal liability. The passage distinguishes between strict liability offences - where fault is presumed but limited defences remain - and absolute liability offences, where no defence is available. It also introduces transferred malice, the doctrine that intent directed at one victim...",
            },
            {
                question_index: 6, question_text: "Apply to a fact pattern with no intent",
                bloom_level: "Application", score: 1, feedback: "", is_correct: true,
                passage_id: "passage-2", passage_title: "Passage 2 - Mens rea and criminal liability", section: "Criminal law",
                passage_text: "Mens rea, the guilty mind, is a fundamental element of criminal liability...",
            },
            {
                question_index: 7, question_text: "Strict liability or absolute liability?",
                bloom_level: "Distinction", score: 0, is_correct: false,
                user_answer_summary: "A - they're the same thing, both impose liability without fault.",
                feedback: "Answer is C. The passage lays out the distinction: strict admits exceptions (act of god, third-party act); absolute admits none, per M C Mehta v UOI. You conflated the two.",
                passage_id: "passage-2", passage_title: "Passage 2 - Mens rea and criminal liability", section: "Criminal law",
                passage_text: "Mens rea, the guilty mind, is a fundamental element of criminal liability...",
            },
            {
                question_index: 8, question_text: "Apply transferred malice to the fact pattern",
                bloom_level: "Doctrine", score: 0, is_correct: false,
                user_answer_summary: "B - A is not liable for the harm to C because A did not intend it.",
                feedback: "Answer is A. The whole point of transferred malice - spelt out in the passage - is that mens rea transfers from the intended victim to the actual one. A is liable.",
                passage_id: "passage-2", passage_title: "Passage 2 - Mens rea and criminal liability", section: "Criminal law",
                passage_text: "Mens rea, the guilty mind, is a fundamental element of criminal liability...",
            },
            {
                question_index: 9, question_text: "Statutory interpretation of the provision",
                bloom_level: "Interpretation", score: 1, feedback: "", is_correct: true,
                passage_id: "passage-2", passage_title: "Passage 2 - Mens rea and criminal liability", section: "Criminal law",
                passage_text: "Mens rea, the guilty mind, is a fundamental element of criminal liability...",
            },
        ] as QuestionResult[],
    },
    examSession: {
        document: { title: "CLAT Legal Reasoning - Practice Set 1" },
        questionPaper: { numQuestions: 10, duration: 754 }, // 12 min 34 s
    },
}

// ─── Helpers ───

const BLOOM_LEVELS = [
    { key: "remember", label: "Remember" },
    { key: "understand", label: "Understand" },
    { key: "apply", label: "Apply" },
    { key: "analyze", label: "Analyse" },
    { key: "evaluate", label: "Evaluate" },
    { key: "create", label: "Create" },
]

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
    for (const q of questions) {
        const pid = q.passage_id ?? `__ungrouped_${q.question_index}`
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

// ─── Passage Card ───

function PassageCard({ group, pattern }: { group: PassageGroup; pattern?: string }) {
    const [showFull, setShowFull] = useState(false)

    return (
        <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] overflow-hidden">
            {/* Header */}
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
                    <button onClick={() => setShowFull(!showFull)} className="text-[11px] text-amber-400 mt-2 hover:underline">
                        {showFull ? "Hide passage" : "Show full passage"}
                    </button>
                </div>
            )}

            {/* Questions */}
            <div className="py-1.5">
                {group.questions.map((q, i) => (
                    <div key={i} className={`grid grid-cols-[22px_1fr_auto] gap-3 px-5 py-3 items-start ${i > 0 ? "border-t border-white/[0.05]" : ""}`}>
                        <span className="mt-0.5">
                            {q.is_correct ? (
                                <Check className="h-3.5 w-3.5 text-emerald-400" strokeWidth={2.5} />
                            ) : (
                                <X className="h-3.5 w-3.5 text-red-400" strokeWidth={2.5} />
                            )}
                        </span>
                        <div>
                            <div className="text-[13.5px] font-medium leading-snug">{q.question_text}</div>
                            <div className="text-[10.5px] text-white/35 mt-0.5 tracking-wider uppercase">
                                Q{q.question_index + 1}{q.bloom_level ? ` · ${q.bloom_level}` : ""}
                            </div>
                            {!q.is_correct && q.user_answer_summary && (
                                <div className="text-[12.5px] text-white/45 mt-2 font-mono bg-white/[0.03] border-l-2 border-red-400 px-2.5 py-1.5 rounded-sm">
                                    You said: &ldquo;{q.user_answer_summary}&rdquo;
                                </div>
                            )}
                            {!q.is_correct && q.feedback && (
                                <div className="text-[12.5px] text-white/55 mt-2 leading-relaxed">{q.feedback}</div>
                            )}
                        </div>
                        <div className="text-xs text-white/50 text-right whitespace-nowrap">
                            <b className="text-white font-medium">{q.is_correct ? 1 : 0}</b>/1
                        </div>
                    </div>
                ))}
            </div>

            {/* Pattern strip */}
            {pattern && (
                <div className="px-5 py-3.5 bg-amber-500/[0.06] border-t border-amber-500/15">
                    <div className="text-[10.5px] text-amber-400 tracking-wider uppercase mb-1">Pattern</div>
                    <div className="text-[13px] text-white/75 leading-relaxed">{pattern}</div>
                </div>
            )}
        </div>
    )
}

// ─── Main Preview Page ───

export default function ResultsPreviewPage() {
    const router = useRouter()
    const [bloomExpanded, setBloomExpanded] = useState(false)
    const report = CLAT_MOCK

    const questions = report.reportJson.question_results
    const correct = report.reportJson.questions_correct
    const total = report.reportJson.questions_attempted
    const pct = Math.round((correct / total) * 100)
    const duration = report.examSession.questionPaper.duration
    const min = Math.floor(duration / 60)
    const sec = duration % 60
    const durationStr = `${min} min ${sec > 0 ? `${sec} s` : ""}`.trim()

    const sections = report.reportJson.section_breakdown
    const passages = useMemo(() => groupByPassage(questions), [questions])
    const passagePatterns = report.reportJson.passage_patterns
    const bloomBreakdown = report.reportJson.bloom_breakdown
    const hasBloomData = Object.values(bloomBreakdown).some(v => v != null && v > 0)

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
                {/* Preview banner */}
                <div className="rounded-lg border border-amber-500/20 bg-amber-500/[0.06] px-4 py-2.5 mb-4 text-center">
                    <p className="text-[13px] text-amber-400 font-medium">
                        UI Preview - sample data for demonstration
                    </p>
                </div>

                {/* Back */}
                <button
                    onClick={() => router.back()}
                    className="flex items-center gap-2 text-[13px] text-white/50 hover:text-white/70 transition-colors pt-2 pb-2"
                >
                    <ArrowLeft className="h-3.5 w-3.5" />
                    Back to CLAT
                </button>

                {/* Title */}
                <h1 className="text-[22px] font-medium tracking-tight pt-1 pb-1.5" style={{ fontFamily: "'Clash Display', sans-serif" }}>
                    Your results
                </h1>
                <p className="text-[13px] text-white/40 pb-5">
                    Apr 18 · {durationStr} · {passages.length} passages, {total} questions
                </p>

                {/* ── Score card ── */}
                <div className="rounded-xl border border-white/[0.08] bg-white/[0.03] p-5 mb-5">
                    <div className="grid grid-cols-1 md:grid-cols-[1fr_auto] gap-5 md:gap-8 items-end">
                        <div>
                            <div className={`${serifFont.className} text-[68px] md:text-[88px] font-medium tracking-tighter leading-none`}>
                                {correct}<span className="text-white/25 font-normal">/{total}</span>
                            </div>
                            <div className="text-xs text-white/40 mt-3 tracking-wide">
                                {pct} per cent<span className="opacity-35 mx-2">·</span>Top 41 per cent of beta takers<span className="opacity-35 mx-2">·</span>2 min under time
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
                <div className="mb-5">
                    <h2 className="text-[11px] font-medium tracking-[0.14em] uppercase text-white/40 mb-3.5">Where you stand, by topic</h2>
                    <div className="rounded-xl border border-amber-500/20 bg-white/[0.03] p-5">
                        <p className="text-[15px] leading-relaxed text-white/80 mb-5">
                            {report.reportJson.top_line_insight}
                        </p>
                        {sections.map((sec, i) => {
                            const secPct = Math.round((sec.correct / sec.total) * 100)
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

                {/* ── By passage ── */}
                <div className="mb-5">
                    <h2 className="text-[11px] font-medium tracking-[0.14em] uppercase text-white/40 mb-3.5">By passage</h2>
                    <div className="space-y-3.5">
                        {passages.map((g) => (
                            <PassageCard key={g.id} group={g} pattern={passagePatterns[g.id]} />
                        ))}
                    </div>
                </div>

                {/* ── What to work on next ── */}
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

                {/* ── Strengths / Focus areas ── */}
                <div className="grid grid-cols-1 md:grid-cols-2 gap-3.5 mb-5">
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
                </div>

                {/* ── Cognitive breakdown (Bloom) ── */}
                {hasBloomData && (
                    <div className="rounded-xl border border-white/[0.06] bg-white/[0.02] px-4 py-4 mb-5">
                        <button onClick={() => setBloomExpanded(!bloomExpanded)} className="w-full flex items-center justify-between">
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
                                        const val = bloomBreakdown[level.key as keyof BloomBreakdown]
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
