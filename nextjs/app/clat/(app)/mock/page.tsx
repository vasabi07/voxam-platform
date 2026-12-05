"use client"

/**
 * CLAT Mock Exam — setup / entry.
 *
 * Single "Start Mock" CTA. The backend (`POST /clat/mock-qp/create`) is
 * idempotent: if the user has an in-progress text mock session, it returns
 * the existing IDs and we route them straight to the runner.
 *
 * No form fields — a real CLAT mock is fixed shape (120 Q, 120 min, 5
 * sections, -0.25 negative marking). Customisation belongs in a "practice"
 * mode, not a mock.
 *
 * Lives inside `/clat/(app)/` so it inherits the authed CLAT shell (header
 * + nav). The runner itself sits at `/clat/mock/[sessionId]` OUTSIDE the
 * shell — fullscreen, own auth check.
 */

import { useState } from "react"
import { useRouter } from "next/navigation"
import { toast } from "sonner"
import { Loader2, Play, Clock, FileText, AlertTriangle } from "lucide-react"
import { createClient } from "@/lib/supabase/client"

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"

// Blueprint mirror of `python/mock_qp_agent.py:CLAT_UG_2026_BLUEPRINT`.
// If the Python side changes, update this — the setup page is just copy;
// the actual exam shape is determined server-side.
const BLUEPRINT = [
  { key: "english_language",      label: "English Language",       passages: 5, questions: 25 },
  { key: "current_affairs_gk",    label: "Current Affairs & GK",   passages: 6, questions: 30 },
  { key: "legal_reasoning",       label: "Legal Reasoning",        passages: 6, questions: 30 },
  { key: "logical_reasoning",     label: "Logical Reasoning",      passages: 5, questions: 25 },
  { key: "quantitative",          label: "Quantitative",           passages: 2, questions: 12 },
]
const TOTAL_QUESTIONS = BLUEPRINT.reduce((s, b) => s + b.questions, 0)  // 122
const DURATION_MIN = 120

export default function CLATMockSetupPage() {
  const router = useRouter()
  const [starting, setStarting] = useState(false)

  const handleStart = async () => {
    if (starting) return
    setStarting(true)
    try {
      const supabase = createClient()
      const { data } = await supabase.auth.getSession()
      const token = data.session?.access_token
      if (!token) {
        toast.error("Not signed in")
        setStarting(false)
        return
      }

      const res = await fetch(`${API_URL}/clat/mock-qp/create`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${token}`,
        },
        body: JSON.stringify({ blueprint: "clat_ug_2026" }),
      })
      const json = await res.json()
      if (!res.ok || json.error) {
        throw new Error(json.error || "Could not start mock")
      }

      const { session_id, qp_id, thread_id, resumed } = json
      if (resumed) {
        toast.info("Resuming your in-progress mock")
      }
      router.push(`/clat/mock/${session_id}?qp=${qp_id}&thread=${thread_id}`)
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not start mock")
      setStarting(false)
    }
  }

  return (
    <div className="min-h-full bg-[#0A0A0A] text-white px-6 py-10">
      <div className="max-w-3xl mx-auto">
        {/* Header */}
        <div className="border-b border-[#E8C547]/30 pb-6 mb-8">
          <div
            className="text-[10px] tracking-[0.2em] text-[#E8C547] font-semibold mb-2"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            CLAT UG · MOCK EXAM
          </div>
          <h1
            className="text-3xl font-light tracking-tight text-white"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            CLAT 2027 · Full Mock Paper
          </h1>
          <p
            className="mt-3 text-sm text-[#BFBFBF] leading-relaxed"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            A timed replica of the actual CLAT exam. {TOTAL_QUESTIONS} multiple-choice
            questions across five sections, {DURATION_MIN} minutes, –0.25 marks per wrong
            answer. Your performance is graded immediately after submission.
          </p>
        </div>

        {/* Exam summary cards */}
        <div className="grid grid-cols-2 gap-3 mb-8">
          <SummaryCard
            icon={<Clock className="w-4 h-4 text-[#E8C547]" />}
            label="Duration"
            value={`${DURATION_MIN} minutes`}
          />
          <SummaryCard
            icon={<FileText className="w-4 h-4 text-[#E8C547]" />}
            label="Questions"
            value={`${TOTAL_QUESTIONS} MCQs`}
          />
        </div>

        {/* Section breakdown */}
        <div className="mb-8">
          <div
            className="text-[10px] tracking-[0.2em] text-[#BFBFBF] font-semibold mb-3"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            SECTION BREAKDOWN
          </div>
          <div className="border border-white/10 rounded">
            {BLUEPRINT.map((b, i) => (
              <div
                key={b.key}
                className={`flex items-center justify-between px-4 py-3 ${
                  i < BLUEPRINT.length - 1 ? "border-b border-white/[0.06]" : ""
                }`}
              >
                <span
                  className="text-sm text-white"
                  style={{ fontFamily: "'Inter', sans-serif" }}
                >
                  {b.label}
                </span>
                <span
                  className="text-xs text-[#BFBFBF]"
                  style={{ fontFamily: "'Inter', sans-serif", fontVariantNumeric: "tabular-nums" }}
                >
                  {b.passages} passages · {b.questions} Q
                </span>
              </div>
            ))}
          </div>
        </div>

        {/* Negative-marking notice */}
        <div className="mb-8 flex items-start gap-3 px-4 py-3 border border-[#E8C547]/30 bg-[#E8C547]/[0.04] rounded">
          <AlertTriangle className="w-4 h-4 text-[#E8C547] mt-0.5 flex-shrink-0" />
          <div
            className="text-xs text-[#BFBFBF] leading-relaxed"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            Each wrong answer carries a <span className="text-[#E8C547] font-semibold">–0.25</span> penalty.
            Unanswered questions are not penalised. The timer starts when you click
            <span className="text-white"> Start Mock</span> and cannot be paused.
          </div>
        </div>

        {/* CTA */}
        <button
          onClick={handleStart}
          disabled={starting}
          className="w-full flex items-center justify-center gap-2 py-3 px-6 bg-[#E8C547] text-[#0A0A0A] font-semibold rounded transition-opacity disabled:opacity-50 hover:opacity-90"
          style={{ fontFamily: "'Inter', sans-serif", fontSize: 14, letterSpacing: "0.05em" }}
        >
          {starting ? (
            <>
              <Loader2 className="w-4 h-4 animate-spin" />
              PREPARING YOUR PAPER…
            </>
          ) : (
            <>
              <Play className="w-4 h-4" />
              START MOCK
            </>
          )}
        </button>

        <p
          className="mt-3 text-center text-[10px] tracking-[0.1em] text-[#BFBFBF]"
          style={{ fontFamily: "'Inter', sans-serif" }}
        >
          A fresh question paper is generated each time. If you have an in-progress mock,
          you&apos;ll resume where you left off.
        </p>
      </div>
    </div>
  )
}

function SummaryCard({
  icon,
  label,
  value,
}: {
  icon: React.ReactNode
  label: string
  value: string
}) {
  return (
    <div className="border border-white/10 rounded px-4 py-3">
      <div className="flex items-center gap-2 mb-1">
        {icon}
        <span
          className="text-[10px] tracking-[0.15em] text-[#BFBFBF] font-semibold"
          style={{ fontFamily: "'Inter', sans-serif" }}
        >
          {label.toUpperCase()}
        </span>
      </div>
      <div
        className="text-base font-light text-white"
        style={{ fontFamily: "'Inter', sans-serif" }}
      >
        {value}
      </div>
    </div>
  )
}
