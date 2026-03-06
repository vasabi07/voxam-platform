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
    <span className="font-mono text-primary">
      {String(min).padStart(2, "0")}:{String(sec).padStart(2, "0")}
    </span>
  )
}

export function GeneralExamPreview() {
  const ref = useRef<HTMLDivElement>(null)
  const inView = useInView(ref, { once: true, amount: 0.3 })
  const [step, setStep] = useState(0)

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
      className="rounded-none border border-primary/30 bg-black/80 backdrop-blur-xl overflow-hidden shadow-2xl shadow-primary/5"
    >
      {/* Window Chrome */}
      <div className="flex items-center gap-2 px-4 py-3 border-b border-white/10 bg-white/5">
        <div className="flex gap-1.5">
          <div className="w-3 h-3 rounded-full bg-red-500/60" />
          <div className="w-3 h-3 rounded-full bg-yellow-500/60" />
          <div className="w-3 h-3 rounded-full bg-green-500/60" />
        </div>
        <div className="flex-1 text-center text-xs text-white/30 font-mono">
          voxam.in — Voice Exam
        </div>
        <div className="flex items-center gap-1.5 text-xs text-white/40">
          <Clock className="h-3 w-3" />
          <TimerDisplay running={step >= 2} />
        </div>
      </div>

      {/* Exam Interface */}
      <div className="p-6 md:p-10 space-y-6">
        {/* Passage */}
        <motion.div
          initial={{ opacity: 0 }}
          animate={{ opacity: step >= 1 ? 1 : 0 }}
          transition={{ duration: 0.4, ease: "easeOut" }}
        >
          <div className="rounded-sm bg-white/5 border border-white/10 p-5">
            <div className="text-xs text-white/40 mb-3 uppercase tracking-wider">Passage</div>
            <p className="text-sm text-white/60 leading-relaxed">
              Newton&apos;s Third Law of Motion states that for every action, there is an equal and
              opposite reaction. When object A exerts a force on object B, object B simultaneously
              exerts a force equal in magnitude and opposite in direction on object A. These action-reaction
              forces always act on different objects and therefore cannot cancel each other out.
            </p>
            <p className="text-sm text-white/60 leading-relaxed mt-3">
              A 70 kg astronaut floating in space pushes against a 700 kg satellite with a
              force of 50 N.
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
            <div className="rounded-sm bg-white/10 border border-white/10 p-4">
              <div className="flex items-center gap-2 mb-2">
                <div className="w-6 h-6 rounded-full bg-primary/30 flex items-center justify-center">
                  <Sparkles className="h-3.5 w-3.5 text-primary" />
                </div>
                <span className="text-xs font-medium text-white/60">AI EXAMINER (VOICE)</span>
              </div>
              <p className="text-sm text-white/70 leading-relaxed">
                &quot;Based on the passage, what force does the satellite exert on the astronaut?
                Is it (A) 5 N, (B) 50 N, (C) 500 N, or (D) 0 N?&quot;
              </p>
            </div>
          </motion.div>

          {/* Student Response */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: step >= 3 ? 1 : 0 }}
            transition={{ duration: 0.4, ease: "easeOut" }}
          >
            <div className="rounded-sm bg-white/5 p-4">
              <div className="flex items-center gap-2 mb-2">
                <div className="w-6 h-6 rounded-full bg-white/10 flex items-center justify-center">
                  <Mic className="h-3.5 w-3.5 text-white/60" />
                </div>
                <span className="text-xs font-medium text-white/40">STUDENT (VOICE)</span>
              </div>
              <p className="text-sm text-white/70 leading-relaxed">
                &quot;B, 50 N. Newton&apos;s Third Law says the forces are equal in magnitude
                and opposite in direction, regardless of the mass difference between the
                astronaut and the satellite.&quot;
              </p>
            </div>
          </motion.div>

          {/* AI Follow-up */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: step >= 4 ? 1 : 0 }}
            transition={{ duration: 0.4, ease: "easeOut" }}
          >
            <div className="rounded-sm bg-white/10 border border-white/10 p-4">
              <div className="flex items-center gap-2 mb-2">
                <div className="w-6 h-6 rounded-full bg-primary/30 flex items-center justify-center">
                  <Sparkles className="h-3.5 w-3.5 text-primary" />
                </div>
                <span className="text-xs font-medium text-white/60">AI FOLLOW-UP (VOICE)</span>
              </div>
              <p className="text-sm text-white/70 leading-relaxed">
                &quot;Good. If both forces are equal, why does the astronaut accelerate
                more than the satellite?&quot;
              </p>
            </div>
          </motion.div>

          {/* Student Second Response */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: step >= 5 ? 1 : 0 }}
            transition={{ duration: 0.4, ease: "easeOut" }}
          >
            <div className="rounded-sm bg-white/5 p-4">
              <div className="flex items-center gap-2 mb-2">
                <div className="w-6 h-6 rounded-full bg-white/10 flex items-center justify-center">
                  <Mic className="h-3.5 w-3.5 text-white/60" />
                </div>
                <span className="text-xs font-medium text-white/40">STUDENT (VOICE)</span>
              </div>
              <p className="text-sm text-white/70 leading-relaxed">
                &quot;Because acceleration depends on mass — F equals ma. The astronaut
                has less mass, so the same 50 N force gives her a much larger
                acceleration than the heavier satellite.&quot;
              </p>
            </div>
          </motion.div>
        </div>
      </div>
    </div>
  )
}
