"use client"

import { useState, useEffect, useRef } from "react"
import { motion, useInView } from "motion/react"
import { Sparkles, Mic, Clock } from "lucide-react"

function TimerDisplay({ running }: { running: boolean }) {
  const [seconds, setSeconds] = useState(504) // 08:24

  useEffect(() => {
    if (!running) return
    const interval = setInterval(() => {
      setSeconds((s) => {
        if (s <= 497) {
          clearInterval(interval)
          return 497 // 08:17
        }
        return s - 1
      })
    }, 1000)
    return () => clearInterval(interval)
  }, [running])

  const min = Math.floor(seconds / 60)
  const sec = seconds % 60
  return (
    <span className="font-mono text-amber-400">
      {String(min).padStart(2, "0")}:{String(sec).padStart(2, "0")}
    </span>
  )
}

export function ExamPreview() {
  const ref = useRef<HTMLDivElement>(null)
  const inView = useInView(ref, { once: true, amount: 0.3 })
  const [step, setStep] = useState(0)
  // 0=nothing, 1=passage, 2=AI question, 3=student answer, 4=AI follow-up, 5=student second answer

  useEffect(() => {
    if (!inView) return
    const timers: ReturnType<typeof setTimeout>[] = []
    timers.push(setTimeout(() => setStep(1), 0))
    timers.push(setTimeout(() => setStep(2), 400))
    timers.push(setTimeout(() => setStep(3), 1800))
    timers.push(setTimeout(() => setStep(4), 3200))
    timers.push(setTimeout(() => setStep(5), 4600))
    return () => timers.forEach(clearTimeout)
  }, [inView])

  return (
    <div
      ref={ref}
      className="rounded-2xl md:rounded-3xl border border-amber-500/30 bg-black/80 backdrop-blur-xl overflow-hidden shadow-2xl shadow-amber-500/5"
    >
      {/* Window Chrome */}
      <div className="flex items-center gap-2 px-4 py-3 border-b border-white/10 bg-white/5">
        <div className="flex gap-1.5">
          <div className="w-3 h-3 rounded-full bg-red-500/60" />
          <div className="w-3 h-3 rounded-full bg-yellow-500/60" />
          <div className="w-3 h-3 rounded-full bg-green-500/60" />
        </div>
        <div className="flex-1 text-center text-xs text-white/30 font-mono">
          voxam.in — CLAT Voice Exam
        </div>
        <div className="flex items-center gap-1.5 text-xs text-white/40">
          <Clock className="h-3 w-3" />
          <TimerDisplay running={step >= 2} />
        </div>
      </div>

      {/* Exam Interface — all content always rendered for full card size */}
      <div className="p-6 md:p-10 space-y-6">
        {/* Passage */}
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: step >= 1 ? 1 : 0 }}
          transition={{ duration: 0.4, ease: "easeOut" }}
        >
          <div className="rounded-xl bg-white/5 border border-white/10 p-5">
            <div className="text-xs text-white/40 mb-3 uppercase tracking-wider">Passage</div>
            <p className="text-sm text-white/60 leading-relaxed">
              Section 10 of the Indian Contract Act, 1872 provides that all agreements are
              contracts if made by the free consent of parties competent to contract. Section 11
              further states that a minor, being a person who has not attained the age of 18, is
              not competent to contract. Any agreement with a minor is void ab initio — it has no
              legal effect from the beginning and cannot be enforced by either party.
            </p>
            <p className="text-sm text-white/60 leading-relaxed mt-3">
              Priya, aged 16, visits an electronics store and purchases a laptop from Ravi for
              ₹50,000. She pays the full amount. Ravi later discovers that Priya is a minor.
            </p>
          </div>
        </motion.div>

        {/* Voice Conversation */}
        <div className="space-y-4">
          {/* AI Question */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: step >= 2 ? 1 : 0 }}
            transition={{ duration: 0.4, ease: "easeOut" }}
          >
            <div className="rounded-xl bg-white/10 border border-white/10 p-4">
              <div className="flex items-center gap-2 mb-2">
                <div className="w-6 h-6 rounded-full bg-amber-500/30 flex items-center justify-center">
                  <Sparkles className="h-3.5 w-3.5 text-amber-400" />
                </div>
                <span className="text-xs font-medium text-white/60">AI EXAMINER (VOICE)</span>
              </div>
              <p className="text-sm text-white/70 leading-relaxed">
                &quot;Based on the passage, what is the status of the agreement between Priya and
                Ravi? Is it (A) voidable at Priya&apos;s option, (B) void ab initio, (C) valid
                but unenforceable, or (D) valid since payment was made?&quot;
              </p>
            </div>
          </motion.div>

          {/* Student Response */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: step >= 3 ? 1 : 0 }}
            transition={{ duration: 0.4, ease: "easeOut" }}
          >
            <div className="rounded-xl bg-white/5 p-4">
              <div className="flex items-center gap-2 mb-2">
                <div className="w-6 h-6 rounded-full bg-white/10 flex items-center justify-center">
                  <Mic className="h-3.5 w-3.5 text-white/60" />
                </div>
                <span className="text-xs font-medium text-white/40">STUDENT (VOICE)</span>
              </div>
              <p className="text-sm text-white/70 leading-relaxed">
                &quot;B, void ab initio. The passage says a minor is not competent to contract
                under Section 11, so any agreement with a minor has no legal effect from the
                start.&quot;
              </p>
            </div>
          </motion.div>

          {/* AI Follow-up */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: step >= 4 ? 1 : 0 }}
            transition={{ duration: 0.4, ease: "easeOut" }}
          >
            <div className="rounded-xl bg-white/10 border border-white/10 p-4">
              <div className="flex items-center gap-2 mb-2">
                <div className="w-6 h-6 rounded-full bg-amber-500/30 flex items-center justify-center">
                  <Sparkles className="h-3.5 w-3.5 text-amber-400" />
                </div>
                <span className="text-xs font-medium text-white/60">AI FOLLOW-UP (VOICE)</span>
              </div>
              <p className="text-sm text-white/70 leading-relaxed">
                &quot;Correct. Now, Priya has already paid ₹50,000 and used the laptop. Based on
                the principle in the passage, can Ravi keep the money?&quot;
              </p>
            </div>
          </motion.div>

          {/* Student Second Response */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: step >= 5 ? 1 : 0 }}
            transition={{ duration: 0.4, ease: "easeOut" }}
          >
            <div className="rounded-xl bg-white/5 p-4">
              <div className="flex items-center gap-2 mb-2">
                <div className="w-6 h-6 rounded-full bg-white/10 flex items-center justify-center">
                  <Mic className="h-3.5 w-3.5 text-white/60" />
                </div>
                <span className="text-xs font-medium text-white/40">STUDENT (VOICE)</span>
              </div>
              <p className="text-sm text-white/70 leading-relaxed">
                &quot;No — since the agreement is void ab initio, there was never a valid
                contract. Ravi would need to return the money because he can&apos;t retain
                benefits under a void agreement.&quot;
              </p>
            </div>
          </motion.div>
        </div>
      </div>
    </div>
  )
}
