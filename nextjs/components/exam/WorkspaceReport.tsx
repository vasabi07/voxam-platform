"use client"

/**
 * Workspace exam report, laid out as a document rather than a dashboard.
 *
 * Design rules (5 Dec 2026, ADR 0035 and the "AI-template" clean-up): no icons beside headings, no trophy, no
 * badges, no traffic-light colours, no card around every block. Hierarchy comes from type and hairline rules: a
 * large light score, then sections with a small uppercase label on the left and the content on the right. One
 * accent (workspace blue) is used for the score bar and links only. Must sit inside `.theme-workspace`.
 */
import { useState } from "react"
import Link from "next/link"

type BloomBreakdown = Partial<Record<"remember" | "understand" | "apply" | "analyze" | "evaluate" | "create", number>>

export type WorkspaceQuestionResult = {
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
}

export type WorkspaceReportData = {
    score: number
    grade: string
    strengths: string[]
    weaknesses: string[]
    recommendations: string[]
    summary: string
    createdAt?: string | Date
    reportJson: {
        bloom_breakdown?: BloomBreakdown
        question_results?: WorkspaceQuestionResult[]
        questions_attempted?: number
        questions_correct?: number
    } | null
    examSession: {
        document: { id: string; title: string }
        questionPaper: { numQuestions: number; duration: number }
    }
}

// Plain names for the thinking skills (Bloom's levels), so the report does not lean on the jargon.
const SKILLS: { key: keyof BloomBreakdown; label: string; description: string }[] = [
    { key: "remember", label: "Recall", description: "Remembering facts and terms" },
    { key: "understand", label: "Understanding", description: "Explaining ideas in your own words" },
    { key: "apply", label: "Applying", description: "Using an idea in a new situation" },
    { key: "analyze", label: "Analysing", description: "Seeing how ideas connect" },
    { key: "evaluate", label: "Judging", description: "Weighing an argument or a choice" },
    { key: "create", label: "Creating", description: "Putting ideas together in a new way" },
]

const ink = "var(--ws-ink)"
const soft = "var(--ws-ink-soft)"
const faint = "var(--ws-ink-faint)"
const rule = "1px solid var(--ws-rule)"

function Label({ children }: { children: React.ReactNode }) {
    return (
        <div className="text-[10.5px] font-semibold uppercase pt-1" style={{ color: faint, letterSpacing: "0.2em" }}>
            {children}
        </div>
    )
}

// One section: label column on the left (stacked above on phones), content on the right, a hairline above.
function Section({ label, children }: { label: string; children: React.ReactNode }) {
    return (
        <section className="grid grid-cols-1 md:grid-cols-[180px_1fr] gap-3 md:gap-10 py-8" style={{ borderTop: rule }}>
            <Label>{label}</Label>
            <div className="min-w-0">{children}</div>
        </section>
    )
}

function Lines({ items }: { items: string[] }) {
    return (
        <ul className="space-y-3">
            {items.map((t, i) => (
                <li key={i} className="text-[15px] leading-relaxed" style={{ color: ink }}>{t}</li>
            ))}
        </ul>
    )
}

function QuestionRow({ q }: { q: WorkspaceQuestionResult }) {
    const [open, setOpen] = useState(false)
    const pct = Math.round(q.score * 100)
    const hasMore = !!(q.user_answer_summary || q.key_points_covered?.length || q.key_points_missed?.length || q.improvement_tips)
    const meta = [q.bloom_level, q.difficulty].filter(Boolean).join(" · ")
    return (
        <div className="py-5" style={{ borderTop: rule }}>
            <div className="flex items-baseline gap-4">
                <span className="text-[12px] tabular-nums shrink-0 w-7" style={{ color: faint }}>
                    {String(q.question_index + 1).padStart(2, "0")}
                </span>
                <p className="flex-1 text-[15px] leading-snug" style={{ color: ink }}>{q.question_text}</p>
                <span className="text-[15px] font-light tabular-nums shrink-0" style={{ color: ink }}>{pct}%</span>
            </div>
            <div className="pl-11">
                {meta && <div className="text-[12px] mt-1 capitalize" style={{ color: faint }}>{meta}</div>}
                <p className="text-[14px] leading-relaxed mt-3" style={{ color: soft }}>{q.feedback}</p>
                {hasMore && (
                    <button
                        onClick={() => setOpen(!open)}
                        className="text-[13px] mt-3 underline underline-offset-4 decoration-1"
                        style={{ color: "var(--ws-accent-ink)" }}
                    >
                        {open ? "Hide details" : "Your answer and what was missed"}
                    </button>
                )}
                {open && (
                    <div className="mt-4 space-y-4 text-[14px] leading-relaxed">
                        {q.user_answer_summary && (
                            <div>
                                <div className="text-[12px] mb-1" style={{ color: faint }}>Your answer</div>
                                <p style={{ color: soft }}>{q.user_answer_summary}</p>
                            </div>
                        )}
                        {!!q.key_points_covered?.length && (
                            <div>
                                <div className="text-[12px] mb-1" style={{ color: faint }}>You covered</div>
                                <ul className="space-y-1" style={{ color: soft }}>{q.key_points_covered.map((p, i) => <li key={i}>{p}</li>)}</ul>
                            </div>
                        )}
                        {!!q.key_points_missed?.length && (
                            <div>
                                <div className="text-[12px] mb-1" style={{ color: faint }}>You missed</div>
                                <ul className="space-y-1" style={{ color: soft }}>{q.key_points_missed.map((p, i) => <li key={i}>{p}</li>)}</ul>
                            </div>
                        )}
                        {q.improvement_tips && (
                            <div>
                                <div className="text-[12px] mb-1" style={{ color: faint }}>Next time</div>
                                <p style={{ color: soft }}>{q.improvement_tips}</p>
                            </div>
                        )}
                    </div>
                )}
            </div>
        </div>
    )
}

export function WorkspaceReport({ report }: { report: WorkspaceReportData }) {
    const json = report.reportJson
    const questions = json?.question_results ?? []
    const skills = SKILLS.filter((s) => json?.bloom_breakdown?.[s.key] != null)
    const date = report.createdAt ? new Date(report.createdAt).toLocaleDateString("en-IN", { day: "numeric", month: "long", year: "numeric" }) : null
    const qp = report.examSession.questionPaper
    const docId = report.examSession.document.id

    return (
        <div className="max-w-[880px] mx-auto px-5 md:px-8 pb-16">
            {/* Title block */}
            <div className="pt-10 pb-8">
                <div className="text-[10.5px] font-semibold uppercase" style={{ color: "var(--ws-accent)", letterSpacing: "0.2em" }}>
                    Exam report
                </div>
                <h1 className="text-[30px] md:text-[36px] font-light mt-3 leading-tight" style={{ color: ink, letterSpacing: "-0.02em" }}>
                    {report.examSession.document.title}
                </h1>
                <div className="text-[13px] mt-2" style={{ color: faint }}>
                    {[date, qp ? `${qp.numQuestions} questions` : null, qp ? `${qp.duration} minutes` : null].filter(Boolean).join(" · ")}
                </div>
            </div>

            {/* Score */}
            <div className="grid grid-cols-1 md:grid-cols-[180px_1fr] gap-3 md:gap-10 py-8" style={{ borderTop: rule }}>
                <Label>Result</Label>
                <div>
                    <div className="flex items-baseline gap-5">
                        <span className="text-[72px] md:text-[88px] font-extralight leading-none tabular-nums" style={{ color: ink, letterSpacing: "-0.04em" }}>
                            {Math.round(report.score)}
                            <span className="text-[28px] md:text-[32px] font-light ml-1" style={{ color: soft }}>%</span>
                        </span>
                        <span className="text-[15px]" style={{ color: soft }}>Grade {report.grade}</span>
                    </div>
                    <div className="mt-5 h-[3px] w-full max-w-[420px] rounded-full" style={{ background: "var(--ws-rule-strong)" }}>
                        <div className="h-full rounded-full" style={{ width: `${Math.max(0, Math.min(100, report.score))}%`, background: "var(--ws-accent)" }} />
                    </div>
                    {json?.questions_attempted !== undefined && (
                        <div className="text-[13px] mt-3" style={{ color: faint }}>
                            Right option chosen on {json.questions_correct || 0} of {json.questions_attempted} questions; the percentage also weighs your explanations
                        </div>
                    )}
                </div>
            </div>

            {report.summary && (
                <Section label="Summary">
                    <p className="text-[16px] leading-[1.75]" style={{ color: ink }}>{report.summary}</p>
                </Section>
            )}

            {report.strengths.length > 0 && <Section label="What went well"><Lines items={report.strengths} /></Section>}
            {report.weaknesses.length > 0 && <Section label="To work on"><Lines items={report.weaknesses} /></Section>}

            {report.recommendations.length > 0 && (
                <Section label="Before next time">
                    <ol className="space-y-4">
                        {report.recommendations.map((r, i) => (
                            <li key={i} className="flex gap-4 text-[15px] leading-relaxed" style={{ color: ink }}>
                                <span className="tabular-nums shrink-0 text-[13px] pt-0.5" style={{ color: faint }}>{String(i + 1).padStart(2, "0")}</span>
                                <span>{r}</span>
                            </li>
                        ))}
                    </ol>
                </Section>
            )}

            {skills.length > 0 && (
                <Section label="Thinking skills">
                    <div className="space-y-4 max-w-[520px]">
                        {skills.map((s) => {
                            const v = Math.round(json!.bloom_breakdown![s.key] ?? 0)
                            return (
                                <div key={s.key}>
                                    <div className="flex items-baseline justify-between gap-4">
                                        <span className="text-[15px]" style={{ color: ink }}>{s.label}</span>
                                        <span className="text-[14px] tabular-nums" style={{ color: soft }}>{v}%</span>
                                    </div>
                                    <div className="text-[12.5px] mt-0.5" style={{ color: faint }}>{s.description}</div>
                                    <div className="mt-2 h-[2px] w-full" style={{ background: "var(--ws-rule-strong)" }}>
                                        <div className="h-full" style={{ width: `${v}%`, background: "var(--ws-ink-soft)" }} />
                                    </div>
                                </div>
                            )
                        })}
                    </div>
                </Section>
            )}

            {questions.length > 0 && (
                <section className="pt-8" style={{ borderTop: rule }}>
                    <Label>Question by question</Label>
                    <div className="mt-4">
                        {questions.map((q) => <QuestionRow key={q.question_index} q={q} />)}
                    </div>
                </section>
            )}

            <div className="flex flex-wrap items-center gap-6 pt-8 mt-2 text-[14px]" style={{ borderTop: rule }}>
                <Link
                    href={`/workspace/chat?doc=${docId}`}
                    className="px-5 py-2.5 rounded-full font-medium text-white hover:opacity-90 transition-opacity"
                    style={{ background: "var(--ws-accent)" }}
                >
                    Go over this document in chat
                </Link>
                <Link href={`/workspace/documents/${docId}`} className="underline underline-offset-4 decoration-1" style={{ color: soft }}>
                    Back to the document
                </Link>
                <Link href="/workspace/examlist" className="underline underline-offset-4 decoration-1" style={{ color: soft }}>
                    All exams
                </Link>
            </div>
        </div>
    )
}
