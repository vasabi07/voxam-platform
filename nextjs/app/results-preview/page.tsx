"use client";

import { useState } from "react";
import { Card, CardContent, CardHeader, CardTitle, CardDescription } from "@/components/ui/card";
import { Badge } from "@/components/ui/badge";
import { Progress } from "@/components/ui/progress";
import { cn } from "@/lib/utils";
import {
  Trophy, Brain, Target, TrendingUp, TrendingDown, BookOpen,
  CheckCircle2, XCircle, ChevronUp, ChevronDown, Lightbulb, Scale
} from "lucide-react";
import Link from "next/link";

// ── Mock Report Data ──

const MOCK_REPORT = {
  grade: "A",
  score: 85,
  questions_correct: 8,
  questions_attempted: 10,
  document_title: "CLAT Legal Reasoning - Beta",
  bloom_breakdown: {
    remember: 100,
    understand: 50,
    apply: 100,
    analyze: 50,
    evaluate: 100,
  },
  summary:
    "The student demonstrates a functional grasp of core CLAT legal reasoning concepts, particularly Article 14's reasonable classification test and negligence's breach element, scoring 85% overall. However, this score masks significant reasoning gaps: the student often arrives at correct answers through intuition rather than precise legal analysis. When challenged to explain their reasoning, they frequently resort to vague statements or admit ignorance. The Royappa question reveals dangerous sloppiness in matching legal principles to answer choices. While the student shows promise in applying principles to fact patterns, they lack the doctrinal rigor CLAT demands.",
  strengths: [
    "Strong grasp of the Anwar Ali Sarkar reasonable classification test - correctly identified both intelligible differentia and rational nexus requirements across multiple questions",
    "Excellent application of breach of duty analysis in negligence scenarios, particularly regarding reasonable person standard and detectability of defects",
    "Solid ability to identify when classifications lack rational nexus to legislative objectives",
    "Good intuitive understanding of how differential treatment creates new classification requiring independent justification",
  ],
  weaknesses: [
    "Inability to articulate specific legal elements when probed - struggled to identify which element of classification test was satisfied by statistical evidence",
    "Complete lack of understanding of res ipsa loquitur doctrine - could not explain its application or requirements",
    "Confusion between option letters and substantive content in Royappa question, suggesting superficial reading",
    "Weak comprehension of manufacturer duty of care principles - selected correct answers but gave irrelevant reasoning",
  ],
  recommendations: [
    "Memorize the precise two-part formulation of Anwar Ali Sarkar: (1) intelligible differentia must be clear distinction between grouped/left-out persons, and (2) rational nexus must connect that differentia to the law's object. Practice identifying which prong is at issue in hypothetical facts.",
    "Master the E.P. Royappa anti-arbitrariness principle as a distinct expansion beyond classification: Article 14 prohibits arbitrary state action even without classification issues. Contrast this with Anwar Ali Sarkar's formal test.",
    "Study res ipsa loquitur thoroughly: memorize the two requirements (exclusive control + accident wouldn't ordinarily occur without negligence) and practice applying it to scenarios.",
    "Focus on Bloom's 'understand' and 'analyze' levels - the student scored only 50% here. Practice explaining WHY a principle applies to facts, not just THAT it applies.",
  ],
  question_results: [
    {
      question_index: 0,
      question_text: "Which of the following best describes the two-fold test established in Anwar Ali Sarkar for permissible classification under Article 14?",
      bloom_level: "remember",
      difficulty: "foundation",
      user_answer_summary: "Selected B: classification must be based on intelligible differentia and have rational nexus. Correctly articulated both limbs.",
      is_correct: true,
      score: 1.0,
      feedback: "Excellent recall of the Anwar Ali Sarkar two-fold test. You correctly identified both the intelligible differentia requirement and the rational nexus requirement.",
      key_points_covered: ["Intelligible differentia", "Rational nexus to object of legislation", "Two conditions for valid classification"],
      key_points_missed: [],
      improvement_tips: "Continue to memorize key constitutional tests with precise language.",
    },
    {
      question_index: 1,
      question_text: "Applying the principles discussed in the passage, which of the following arguments would be strongest for Rahul in challenging the regulation?",
      bloom_level: "apply",
      difficulty: "foundation",
      user_answer_summary: "Selected C: regulation violates Article 14 because classification lacks rational nexus since both serve same population. Correctly applied test to facts.",
      is_correct: true,
      score: 1.0,
      feedback: "Strong application of the reasonable classification test. You correctly identified that the differentia lacks rational nexus to the legislative object.",
      key_points_covered: ["No rational nexus between differentia and object", "Same hygiene concern applies to both categories"],
      key_points_missed: ["Classification is arbitrary"],
      improvement_tips: "When applying classification tests, explicitly state both the differentia and the legislative object.",
    },
    {
      question_index: 2,
      question_text: "If the Municipal Corporation could demonstrate that street food vendors have historically been responsible for 85% of foodborne illness cases, how would this affect the analysis?",
      bloom_level: "analyze",
      difficulty: "foundation",
      user_answer_summary: "Selected B: statistical evidence strengthens classification. But when probed to identify WHICH specific element was satisfied, could not answer.",
      is_correct: true,
      score: 0.7,
      feedback: "Correct conclusion but inability to name the 'rational nexus' element is a critical gap. CLAT requires naming the specific prong of a test.",
      key_points_covered: ["Statistical evidence creates rational nexus"],
      key_points_missed: ["Differentia now connected to legislative object", "Classification becomes reasonable"],
      improvement_tips: "Practice identifying which specific prong of a test is satisfied by given evidence.",
    },
    {
      question_index: 3,
      question_text: "How did the Supreme Court's reasoning in E.P. Royappa expand upon the traditional understanding of Article 14?",
      bloom_level: "understand",
      difficulty: "foundation",
      user_answer_summary: "Selected B (incorrect) but described Option C's content. Confused option letter with substantive content.",
      is_correct: false,
      score: 0.3,
      feedback: "You understood the Royappa principle but selected the wrong option letter. This suggests careless reading of answer choices - a dangerous exam habit.",
      key_points_covered: ["Anti-arbitrariness doctrine"],
      key_points_missed: ["Equality as dynamic concept", "Beyond traditional classification test"],
      improvement_tips: "Read each option carefully before selecting. Your knowledge was correct but the execution failed.",
    },
    {
      question_index: 4,
      question_text: "Would the amended regulation with differential fees survive scrutiny under Article 14?",
      bloom_level: "evaluate",
      difficulty: "intermediate",
      user_answer_summary: "Selected A: differential fee creates new classification lacking rational nexus. Correctly evaluated that higher fee for lower-income group has no connection to hygiene.",
      is_correct: true,
      score: 1.0,
      feedback: "Excellent evaluative reasoning. You recognized that the fee differential creates a fresh classification requiring independent justification.",
      key_points_covered: ["Differential fees create a new classification", "Must independently satisfy rational nexus test", "Higher fee lacks nexus to hygiene objective"],
      key_points_missed: [],
      improvement_tips: "Study other cases on differential taxation and fee structures.",
    },
  ],
};

const BLOOM_LEVELS = [
  { key: "remember", label: "Remember", description: "Recall facts and basic concepts" },
  { key: "understand", label: "Understand", description: "Explain ideas or concepts" },
  { key: "apply", label: "Apply", description: "Use information in new situations" },
  { key: "analyze", label: "Analyze", description: "Draw connections among ideas" },
  { key: "evaluate", label: "Evaluate", description: "Justify a decision or course of action" },
];

function getGradeColor(grade: string) {
  if (grade.startsWith("A")) return "text-emerald-400";
  if (grade.startsWith("B")) return "text-blue-400";
  if (grade.startsWith("C")) return "text-amber-400";
  return "text-red-400";
}

// ── Question Card ──

function QuestionCard({ question }: { question: typeof MOCK_REPORT.question_results[0] }) {
  const [expanded, setExpanded] = useState(false);
  const hasDetails = (question.key_points_covered?.length || 0) > 0 ||
    (question.key_points_missed?.length || 0) > 0 || question.improvement_tips;

  return (
    <div className="p-4 rounded-lg border border-white/10 bg-white/5">
      <div className="flex items-start justify-between gap-4 mb-3">
        <div className="flex items-center gap-2 flex-wrap">
          <Badge variant={question.score >= 0.7 ? "default" : question.score >= 0.4 ? "secondary" : "destructive"}>
            Q{question.question_index + 1}
          </Badge>
          <Badge variant="outline" className="capitalize text-xs border-white/20 text-white/70">
            {question.bloom_level}
          </Badge>
          <Badge variant="outline" className="capitalize text-xs border-white/20 text-white/70">
            {question.difficulty}
          </Badge>
          {question.is_correct === true && <CheckCircle2 className="h-4 w-4 text-green-500" />}
          {question.is_correct === false && <XCircle className="h-4 w-4 text-red-500" />}
        </div>
        <span className="text-sm font-bold text-white">{Math.round(question.score * 100)}%</span>
      </div>

      <p className="text-sm font-medium mb-2 text-white">{question.question_text}</p>

      {question.user_answer_summary && (
        <div className="text-sm p-2 rounded mb-2 text-white/60 bg-white/5">
          <span className="font-medium">Your answer: </span>
          {question.user_answer_summary}
        </div>
      )}

      <p className="text-sm text-white/60">{question.feedback}</p>

      {hasDetails && (
        <>
          <button
            onClick={() => setExpanded(!expanded)}
            className="flex items-center gap-1 text-sm mt-3 hover:underline text-amber-400"
          >
            {expanded ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
            {expanded ? "Hide details" : "Show details"}
          </button>

          {expanded && (
            <div className="mt-3 pt-3 border-t border-white/10 space-y-3">
              {question.key_points_covered.length > 0 && (
                <div>
                  <p className="text-xs font-medium text-green-500 mb-1 flex items-center gap-1">
                    <CheckCircle2 className="h-3 w-3" /> Key Points Covered
                  </p>
                  <ul className="text-xs space-y-1 ml-4 text-white/50">
                    {question.key_points_covered.map((p, i) => <li key={i} className="list-disc">{p}</li>)}
                  </ul>
                </div>
              )}
              {question.key_points_missed.length > 0 && (
                <div>
                  <p className="text-xs font-medium text-amber-500 mb-1 flex items-center gap-1">
                    <XCircle className="h-3 w-3" /> Key Points Missed
                  </p>
                  <ul className="text-xs space-y-1 ml-4 text-white/50">
                    {question.key_points_missed.map((p, i) => <li key={i} className="list-disc">{p}</li>)}
                  </ul>
                </div>
              )}
              {question.improvement_tips && (
                <div className="p-2 rounded bg-amber-500/10 border border-amber-500/20">
                  <p className="text-xs font-medium mb-1 flex items-center gap-1 text-amber-400">
                    <Lightbulb className="h-3 w-3" /> How to Improve
                  </p>
                  <p className="text-xs text-white/50">{question.improvement_tips}</p>
                </div>
              )}
            </div>
          )}
        </>
      )}
    </div>
  );
}

// ── Main Page ──

export default function ResultsPreviewPage() {
  const report = MOCK_REPORT;
  const cardCls = "border-white/10 bg-white/5";
  const mutedText = "text-white/50";

  return (
    <div className="min-h-screen bg-black text-white">
      {/* CLAT Header */}
      <header className="fixed top-0 left-0 right-0 z-50 backdrop-blur-md bg-black/80 border-b border-white/10">
        <div className="max-w-4xl mx-auto flex items-center justify-between px-6 py-3">
          <Link href="/">
            <span className="text-xl font-bold tracking-tight text-white" style={{ fontFamily: "'Clash Display', sans-serif" }}>VOXAM</span>
          </Link>
          <div className="flex items-center gap-2">
            <Scale className="h-4 w-4 text-amber-400" />
            <span className="text-sm text-amber-400 font-medium">CLAT Legal Reasoning Beta</span>
          </div>
        </div>
      </header>

      <div className="max-w-4xl mx-auto space-y-6 px-6 pt-20 pb-12">
        {/* Header */}
        <div>
          <h1 className="text-2xl font-bold text-white">Exam Results</h1>
          <p className={mutedText}>{report.document_title}</p>
        </div>

        {/* Score Card */}
        <Card className={cardCls}>
          <CardContent className="pt-6">
            <div className="flex flex-col md:flex-row items-center justify-between gap-6">
              <div className="flex items-center gap-6">
                <Trophy className={cn("h-16 w-16", getGradeColor(report.grade))} />
                <div>
                  <p className={cn("text-sm", mutedText)}>Your Grade</p>
                  <p className={cn("text-5xl font-bold", getGradeColor(report.grade))}>{report.grade}</p>
                </div>
              </div>
              <div className="flex-1 max-w-md w-full space-y-2">
                <div className="flex justify-between">
                  <span className={mutedText}>Score</span>
                  <span className="font-bold text-white">{report.score}%</span>
                </div>
                <Progress value={report.score} className="h-3" />
                <p className={cn("text-xs text-right", mutedText)}>
                  {report.questions_correct} / {report.questions_attempted} questions correct
                </p>
              </div>
            </div>
          </CardContent>
        </Card>

        {/* Bloom's Taxonomy */}
        <Card className={cardCls}>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-white">
              <Brain className="h-5 w-5 text-amber-400" />
              Bloom&apos;s Taxonomy Analysis
            </CardTitle>
            <CardDescription className="text-white/40">
              Your performance across different cognitive levels
            </CardDescription>
          </CardHeader>
          <CardContent>
            <div className="space-y-4">
              {BLOOM_LEVELS.map((level) => {
                const score = report.bloom_breakdown[level.key as keyof typeof report.bloom_breakdown];
                return (
                  <div key={level.key}>
                    <div className="flex items-center justify-between mb-1.5">
                      <div>
                        <span className="text-sm font-medium text-white">{level.label}</span>
                        <span className={cn("text-xs ml-2", mutedText)}>{level.description}</span>
                      </div>
                      <span className={cn(
                        "text-sm font-bold",
                        score >= 70 ? "text-green-500" : score >= 40 ? "text-yellow-500" : "text-red-500"
                      )}>
                        {Math.round(score)}%
                      </span>
                    </div>
                    <div className="h-2 bg-white/10 rounded-full overflow-hidden">
                      <div
                        className={cn(
                          "h-full rounded-full transition-all",
                          score >= 70 ? "bg-green-500" : score >= 40 ? "bg-yellow-500" : "bg-red-500"
                        )}
                        style={{ width: `${score}%` }}
                      />
                    </div>
                  </div>
                );
              })}
            </div>
          </CardContent>
        </Card>

        {/* Overall Feedback */}
        <Card className={cardCls}>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-white">
              <Target className="h-5 w-5" />
              Overall Feedback
            </CardTitle>
          </CardHeader>
          <CardContent>
            <p className={cn("leading-relaxed text-sm", mutedText)}>{report.summary}</p>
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
                {report.strengths.map((s, i) => (
                  <li key={i} className="flex items-start gap-2">
                    <CheckCircle2 className="h-4 w-4 text-green-500 mt-1 shrink-0" />
                    <span className="text-sm text-white/70">{s}</span>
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
                {report.weaknesses.map((w, i) => (
                  <li key={i} className="flex items-start gap-2">
                    <XCircle className="h-4 w-4 text-amber-500 mt-1 shrink-0" />
                    <span className="text-sm text-white/70">{w}</span>
                  </li>
                ))}
              </ul>
            </CardContent>
          </Card>
        </div>

        {/* Recommendations */}
        <Card className={cardCls}>
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-white">
              <BookOpen className="h-5 w-5" />
              Study Recommendations
            </CardTitle>
          </CardHeader>
          <CardContent>
            <ul className="space-y-3">
              {report.recommendations.map((rec, i) => (
                <li key={i} className="flex items-start gap-3 p-3 rounded-lg bg-white/5">
                  <Badge variant="outline" className="shrink-0 border-white/20 text-white/70">{i + 1}</Badge>
                  <span className="text-sm text-white/70">{rec}</span>
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>

        {/* Question-by-Question */}
        <Card className={cardCls}>
          <CardHeader>
            <CardTitle className="text-white">Question-by-Question Analysis</CardTitle>
            <CardDescription className="text-white/40">
              Click on each question to see detailed feedback, key points, and improvement tips
            </CardDescription>
          </CardHeader>
          <CardContent className="space-y-4">
            {report.question_results.map((q, i) => (
              <QuestionCard key={i} question={q} />
            ))}
          </CardContent>
        </Card>

        {/* Actions */}
        <div className="flex justify-center gap-4 py-6">
          <Link href="/exam-preview">
            <button className="px-4 py-2 rounded-lg border border-white/20 text-white hover:bg-white/10 text-sm transition-colors">
              Back to Exam Preview
            </button>
          </Link>
          <button className="px-4 py-2 rounded-lg bg-amber-500 hover:bg-amber-600 text-black font-semibold text-sm transition-colors">
            Take Another Exam
          </button>
        </div>
      </div>
    </div>
  );
}
