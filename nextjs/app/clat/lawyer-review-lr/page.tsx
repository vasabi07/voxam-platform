import { Source_Serif_4, JetBrains_Mono } from "next/font/google"
import { Badge } from "@/components/ui/badge"
import passagesData from "@/data/clat-lr/passages.json"
import type { Metadata } from "next"

const serif = Source_Serif_4({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  style: ["normal", "italic"],
  variable: "--font-serif-review",
  display: "swap",
})

const mono = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-mono-review",
  display: "swap",
})

export const metadata: Metadata = {
  title: "CLAT Logical Reasoning — Reviewer Page",
  description: "Review the full CLAT UG Logical Reasoning knowledge base — 80 passages, 400 questions, across single-thesis op-eds, two-position debates, causal claims, principle-and-cases, and paradox patterns.",
  robots: { index: false, follow: false },
}

type Question = {
  id: string
  text: string
  bloom_level: string
  difficulty: string
  skill_type?: string
  options: string[]
  correct_answer: string
  key_points: string[]
  tested_concepts: string[]
}

type Passage = {
  id: string
  argument_pattern: string
  section: string
  difficulty: string
  genre?: string
  topics?: string[]
  concepts_taught: string[]
  concepts_prerequisites: Record<string, string[]>
  passage: string
  questions: Question[]
  _batch: number
}

const passages = passagesData.passages as unknown as Passage[]

const chapterGroups = passages.reduce((acc, p) => {
  if (!acc[p.argument_pattern]) acc[p.argument_pattern] = []
  acc[p.argument_pattern].push(p)
  return acc
}, {} as Record<string, Passage[]>)

const chapterOrder = [
  "Single-Thesis Op-Ed",
  "Two-Position Debate",
  "Causal Claim",
  "Principle-and-Cases",
  "Paradox or Surprising Finding",
  "Mixed or Hybrid",
]

const chapters = chapterOrder.filter(c => chapterGroups[c])

const difficultyColor = (d: string) => {
  if (d === "foundation") return "bg-emerald-50 text-emerald-700 border-emerald-200"
  if (d === "intermediate") return "bg-amber-50 text-amber-700 border-amber-200"
  if (d === "advanced") return "bg-rose-50 text-rose-700 border-rose-200"
  return "bg-stone-50 text-stone-700 border-stone-200"
}

const slugify = (s: string) => s.toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-|-$/g, "")

export default function LawyerReviewLRPage() {
  return (
    <div
      className={`${serif.variable} ${mono.variable} min-h-screen bg-stone-50`}
      style={{ fontFamily: "var(--font-serif-review), Georgia, serif" }}
    >
      <header className="border-b border-stone-200 bg-white">
        <div className="mx-auto max-w-7xl px-6 py-8">
          <div className="flex flex-wrap items-baseline justify-between gap-4">
            <div>
              <p
                className="text-xs uppercase tracking-widest text-stone-500"
                style={{ fontFamily: "var(--font-mono-review), monospace" }}
              >
                VOXAM · CLAT UG · Logical Reasoning · Reviewer Page
              </p>
              <h1 className="mt-2 text-3xl font-medium text-stone-900 md:text-4xl">
                CLAT Logical Reasoning — Knowledge Base Review
              </h1>
              <p className="mt-2 max-w-3xl text-stone-600">
                {passagesData.metadata.total_passages} passages · {passagesData.metadata.total_questions} questions ·
                5 argument patterns. Authored as the seed knowledge base for the VOXAM exam agent.
              </p>
            </div>
            <div
              className="flex shrink-0 flex-col items-end gap-1 text-right text-sm text-stone-600"
              style={{ fontFamily: "var(--font-mono-review), monospace" }}
            >
              <span>Reviewer: subject-matter expert</span>
              <span>Generated: 2026-05-07</span>
            </div>
          </div>

          <div className="mt-6 rounded-lg border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
            <p className="font-medium">Review instructions</p>
            <p className="mt-1 leading-relaxed">
              Each passage is followed by 5 multiple-choice questions. The intended correct answer
              and key points are revealed when you click <strong>Show answer</strong>. Please flag
              any passage or question where the question is unclear, the correct answer is in fact
              wrong, two options are arguably correct, or a distractor is unintentionally also
              correct. For LR specifically, please flag where strengthen / weaken / assumption
              targets the wrong scope (premise rather than conclusion). Reply with the passage ID
              and question ID — e.g.{" "}
              <code
                className="rounded bg-amber-100 px-1.5 py-0.5"
                style={{ fontFamily: "var(--font-mono-review), monospace" }}
              >
                B03-P05-Q3
              </code>
              .
            </p>
          </div>
        </div>
      </header>

      <div className="mx-auto max-w-7xl px-6 py-8">
        <div className="grid grid-cols-1 gap-8 lg:grid-cols-[260px_1fr]">
          <aside className="lg:sticky lg:top-8 lg:self-start lg:max-h-[calc(100vh-4rem)] lg:overflow-y-auto">
            <nav
              className="text-sm"
              style={{ fontFamily: "var(--font-mono-review), monospace" }}
            >
              <p className="mb-3 text-xs uppercase tracking-widest text-stone-500">
                Argument Patterns
              </p>
              <ul className="space-y-1">
                {chapters.map(chapter => {
                  const items = chapterGroups[chapter]
                  return (
                    <li key={chapter}>
                      <a
                        href={`#${slugify(chapter)}`}
                        className="flex items-baseline justify-between gap-2 rounded-md px-2 py-1.5 text-stone-700 transition-colors hover:bg-stone-100 hover:text-stone-900"
                      >
                        <span className="leading-tight">{chapter}</span>
                        <span className="shrink-0 text-xs text-stone-500">{items.length}</span>
                      </a>
                    </li>
                  )
                })}
              </ul>

              <p className="mt-8 mb-3 text-xs uppercase tracking-widest text-stone-500">
                At a glance
              </p>
              <ul className="space-y-2 text-stone-600">
                <li className="flex justify-between"><span>Foundation</span><span>{passages.filter(p => p.difficulty === "foundation").length}</span></li>
                <li className="flex justify-between"><span>Intermediate</span><span>{passages.filter(p => p.difficulty === "intermediate").length}</span></li>
                <li className="flex justify-between"><span>Advanced</span><span>{passages.filter(p => p.difficulty === "advanced").length}</span></li>
              </ul>
            </nav>
          </aside>

          <main className="min-w-0">
            {chapters.map(chapter => (
              <section
                key={chapter}
                id={slugify(chapter)}
                className="mb-16 scroll-mt-8"
              >
                <div className="mb-6 flex items-baseline justify-between border-b border-stone-300 pb-3">
                  <h2 className="text-2xl font-medium text-stone-900">{chapter}</h2>
                  <span
                    className="text-sm text-stone-500"
                    style={{ fontFamily: "var(--font-mono-review), monospace" }}
                  >
                    {chapterGroups[chapter].length} passages
                  </span>
                </div>

                <div className="space-y-12">
                  {chapterGroups[chapter].map(passage => (
                    <article
                      key={passage.id}
                      id={passage.id}
                      className="scroll-mt-8 rounded-xl border border-stone-200 bg-white p-6 shadow-sm md:p-8"
                    >
                      <header className="mb-5 border-b border-stone-100 pb-4">
                        <div className="flex flex-wrap items-baseline gap-3">
                          <span
                            className="text-base font-semibold text-stone-900"
                            style={{ fontFamily: "var(--font-mono-review), monospace" }}
                          >
                            {passage.id}
                          </span>
                          <span className="text-stone-400">·</span>
                          <span className="text-sm text-stone-700">{passage.section}</span>
                          {passage.genre && (
                            <Badge variant="outline" className="text-[11px] bg-stone-50 text-stone-600 border-stone-200">
                              {passage.genre}
                            </Badge>
                          )}
                          <Badge variant="outline" className={`${difficultyColor(passage.difficulty)} ml-auto`}>
                            {passage.difficulty}
                          </Badge>
                        </div>
                        {passage.topics && passage.topics.length > 0 && (
                          <p className="mt-2 text-sm text-stone-600">
                            <span
                              className="text-stone-500"
                              style={{ fontFamily: "var(--font-mono-review), monospace" }}
                            >
                              Topics:
                            </span>{" "}
                            {passage.topics.join(" · ")}
                          </p>
                        )}
                        <p className="mt-1 text-sm text-stone-600">
                          <span
                            className="text-stone-500"
                            style={{ fontFamily: "var(--font-mono-review), monospace" }}
                          >
                            Skills exercised:
                          </span>{" "}
                          {passage.concepts_taught.join(" · ")}
                        </p>
                      </header>

                      <div className="prose prose-stone prose-base max-w-none text-stone-800 leading-[1.75]">
                        {passage.passage.split("\n\n").map((para, i) => (
                          <p key={i} className="mb-4">{para}</p>
                        ))}
                      </div>

                      <div className="mt-8 space-y-6 border-t border-stone-200 pt-6">
                        {passage.questions.map((q, qIdx) => (
                          <div key={q.id} id={q.id} className="scroll-mt-8">
                            <div className="flex items-baseline gap-3 flex-wrap">
                              <span
                                className="shrink-0 text-sm font-semibold text-stone-700"
                                style={{ fontFamily: "var(--font-mono-review), monospace" }}
                              >
                                {q.id}
                              </span>
                              <Badge variant="outline" className="text-[11px]">
                                {q.bloom_level}
                              </Badge>
                              <Badge variant="outline" className={`${difficultyColor(q.difficulty)} text-[11px]`}>
                                {q.difficulty}
                              </Badge>
                              {q.skill_type && (
                                <Badge variant="outline" className="text-[11px] bg-stone-50 text-stone-600 border-stone-200">
                                  {q.skill_type.replace(/_/g, " ")}
                                </Badge>
                              )}
                            </div>
                            <p className="mt-2 text-stone-900 leading-relaxed">
                              <span className="font-medium">Q{qIdx + 1}.</span> {q.text}
                            </p>

                            <ol className="mt-3 space-y-2 text-stone-700">
                              {q.options.map((opt, optIdx) => {
                                const letter = String.fromCharCode(65 + optIdx)
                                const isCorrect = letter === q.correct_answer
                                return (
                                  <li key={optIdx} className="flex gap-3 leading-relaxed">
                                    <span
                                      className="shrink-0 text-stone-500"
                                      style={{ fontFamily: "var(--font-mono-review), monospace" }}
                                    >
                                      {letter}.
                                    </span>
                                    <span className="answer-option" data-correct={isCorrect ? "1" : "0"}>
                                      {opt}
                                    </span>
                                  </li>
                                )
                              })}
                            </ol>

                            <details className="mt-3 group">
                              <summary
                                className="cursor-pointer select-none text-sm text-emerald-700 hover:text-emerald-800"
                                style={{ fontFamily: "var(--font-mono-review), monospace" }}
                              >
                                ▸ Show answer & key points
                              </summary>
                              <div className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50/60 p-4 text-sm">
                                <p className="text-emerald-900">
                                  <span
                                    className="font-semibold"
                                    style={{ fontFamily: "var(--font-mono-review), monospace" }}
                                  >
                                    Correct: {q.correct_answer}
                                  </span>
                                </p>
                                <p className="mt-2 text-stone-700">
                                  <span
                                    className="text-xs uppercase tracking-wider text-stone-500"
                                    style={{ fontFamily: "var(--font-mono-review), monospace" }}
                                  >
                                    Key points
                                  </span>
                                </p>
                                <ul className="mt-1 list-disc space-y-1 pl-5 text-stone-700">
                                  {q.key_points.map((kp, kpIdx) => (
                                    <li key={kpIdx}>{kp}</li>
                                  ))}
                                </ul>
                                <p className="mt-3 text-xs text-stone-500">
                                  <span
                                    className="uppercase tracking-wider"
                                    style={{ fontFamily: "var(--font-mono-review), monospace" }}
                                  >
                                    Tested skills:
                                  </span>{" "}
                                  {q.tested_concepts.join(" · ")}
                                </p>
                              </div>
                            </details>
                          </div>
                        ))}
                      </div>
                    </article>
                  ))}
                </div>
              </section>
            ))}

            <footer className="mt-16 border-t border-stone-200 pt-6 text-sm text-stone-500">
              <p>
                End of review. {passagesData.metadata.total_passages} passages, {passagesData.metadata.total_questions} questions.
              </p>
            </footer>
          </main>
        </div>
      </div>

      <style>{`
        details[open] summary { color: rgb(4 120 87); }
        details[open] summary::marker { display: none; }
        details summary { list-style: none; }
        details summary::-webkit-details-marker { display: none; }
      `}</style>
    </div>
  )
}
