"use client"

import { useState, useEffect } from "react"
import Link from "next/link"
import { motion } from "motion/react"
import { Source_Serif_4, JetBrains_Mono } from "next/font/google"
import {
  ArrowRight, Mic, MessageSquare, Brain, Check,
  AlertTriangle, Linkedin
} from "lucide-react"

const serif = Source_Serif_4({
  subsets: ["latin"],
  weight: ["400", "500"],
  style: ["normal", "italic"],
  variable: "--font-serif-clat",
  display: "swap",
})

const mono = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-mono-clat",
  display: "swap",
})

const clash: React.CSSProperties = { fontFamily: "'Clash Display', sans-serif" }
const serifFont: React.CSSProperties = { fontFamily: "var(--font-serif-clat), Georgia, serif" }
const monoFont: React.CSSProperties = { fontFamily: "var(--font-mono-clat), monospace" }

/* ═══════════════════════════════════════════════════
   Animated Live Exam Demo
   ═══════════════════════════════════════════════════ */
function LiveExamDemo({ compact = false }: { compact?: boolean }) {
  const [step, setStep] = useState(0)
  useEffect(() => {
    const id = setInterval(() => setStep(s => (s + 1) % 4), 2200)
    return () => clearInterval(id)
  }, [])

  const [bars, setBars] = useState<number[]>(() => Array(20).fill(0).map(() => Math.random()))
  useEffect(() => {
    const id = setInterval(() => setBars(Array(20).fill(0).map(() => Math.random())), 120)
    return () => clearInterval(id)
  }, [])

  const options = compact
    ? ["Sale of a bicycle", "Loan for college, guardian co-signs", "Land purchase, alone"]
    : ["Sale of a bicycle he uses daily", "Loan for college fees, with his guardian co-signing", "Purchase of land he signed for alone", "None of the above"]
  const letters = compact ? ["A", "B", "C"] : ["A", "B", "C", "D"]

  return (
    <div className="border border-white/[0.14] rounded-xl overflow-hidden bg-[#09090b] shadow-[0_30px_80px_-20px_rgba(245,158,11,0.15)]">
      {/* Window chrome */}
      <div className={`${compact ? "h-[30px]" : "h-8"} border-b border-white/[0.08] flex items-center px-3 gap-1.5`}>
        <span className={`${compact ? "w-[7px] h-[7px]" : "w-[9px] h-[9px]"} rounded-full bg-red-400`} />
        <span className={`${compact ? "w-[7px] h-[7px]" : "w-[9px] h-[9px]"} rounded-full bg-amber-400`} />
        <span className={`${compact ? "w-[7px] h-[7px]" : "w-[9px] h-[9px]"} rounded-full bg-emerald-400`} />
        <span className={`${compact ? "text-[9px]" : "text-[10px]"} text-white/40 ml-2`} style={monoFont}>
          {compact ? "q3 of 10" : "voxam · clat · legal reasoning · q3 of 10"}
        </span>
        <span className={`ml-auto ${compact ? "text-[9.5px]" : "text-[10.5px]"} text-amber-400`} style={monoFont}>● 12:34</span>
      </div>

      {/* Passage */}
      <div className={`${compact ? "px-4 py-3" : "px-5 py-4"} border-b border-white/[0.08] bg-amber-500/[0.015]`}>
        <div className={`${compact ? "text-[9px]" : "text-[10px]"} text-white/35 uppercase tracking-[0.14em] mb-1.5`}>Passage · Contract Act s.11</div>
        <p className={`${compact ? "text-[12px]" : "text-[13.5px]"} leading-relaxed text-white/75`} style={serifFont}>
          A minor cannot contract. An agreement with a person who is not of the age of majority is <em>void ab initio</em>, per the principle laid down in <strong className="font-medium text-white">Mohori Bibee v. Dharmodas Ghose</strong>&hellip;
        </p>
      </div>

      {/* Question + Options */}
      <div className={`${compact ? "px-4 py-3" : "px-5 py-3.5"}`}>
        <div className={`${compact ? "text-[12.5px] mb-2.5" : "text-[13.5px] mb-3"} text-white/90 font-medium leading-snug`}>
          Which {compact ? "contract is" : "of the following contracts is"} enforceable against Ramesh, aged 17?
        </div>
        {options.map((opt, i) => {
          const isSel = step >= 1 && i === 1
          return (
            <div key={i} className={`grid ${compact ? "grid-cols-[22px_1fr]" : "grid-cols-[26px_1fr_auto]"} gap-2.5 items-center ${compact ? "px-2.5 py-2" : "px-3 py-2.5"} mb-1.5 rounded-lg border transition-all duration-300 ${isSel ? "bg-amber-500/[0.08] border-amber-500" : "bg-white/[0.025] border-white/[0.08]"}`}>
              <span className={`${compact ? "w-5 h-5 text-[10px]" : "w-[22px] h-[22px] text-[11px]"} rounded-[5px] inline-flex items-center justify-center font-medium ${isSel ? "bg-amber-500/20 text-amber-400" : "bg-white/[0.06] text-white/50"}`} style={monoFont}>
                {letters[i]}
              </span>
              <span className={`${compact ? "text-[11.5px]" : "text-[12.5px]"} ${isSel ? "text-white" : "text-white/70"}`}>{opt}</span>
              {!compact && isSel && (
                <span className="text-[9.5px] text-amber-400 tracking-[0.1em] flex items-center gap-1" style={monoFont}>
                  <Check className="h-3 w-3" /> YOUR ANSWER
                </span>
              )}
            </div>
          )
        })}

        {step >= 2 && (
          <div className={`mt-2.5 ${compact ? "px-2.5 py-2" : "px-3 py-2.5"} bg-amber-500/[0.04] border-l-2 border-amber-500 rounded-sm`}>
            <div className={`${compact ? "text-[8.5px]" : "text-[9.5px]"} text-amber-500/80 tracking-[0.14em] uppercase mb-1`}>Examiner asked</div>
            <p className={`${compact ? "text-[11.5px] leading-snug" : "text-[13px]"} italic text-white/85`} style={serifFont}>
              &ldquo;And if the loan was for necessaries - food, not college - would that change anything?&rdquo;
            </p>
          </div>
        )}
      </div>

      {/* Controls */}
      <div className={`${compact ? "px-3.5 py-2" : "px-4 py-2.5"} border-t border-white/[0.08] flex items-center gap-2.5 bg-black/30`}>
        <div className={`${compact ? "w-[26px] h-[26px] rounded-[7px]" : "w-[30px] h-[30px] rounded-lg"} flex items-center justify-center border transition-colors ${step === 3 ? "bg-amber-500/20 border-amber-500 text-amber-400" : "bg-white/[0.06] border-white/[0.08] text-white"}`}>
          <Mic className={compact ? "h-[11px] w-[11px]" : "h-[13px] w-[13px]"} />
        </div>
        <div className="flex gap-[2px] h-4 items-center">
          {bars.slice(0, compact ? 14 : 20).map((b, i) => (
            <div key={i} className="transition-[height] duration-[120ms] rounded-sm" style={{
              width: compact ? 2 : 2.5, height: Math.max(3, b * (compact ? 16 : 18)),
              background: step === 3 ? "#fbbf24" : "rgba(255,255,255,0.2)",
            }} />
          ))}
        </div>
        <span className={`ml-auto ${compact ? "text-[8.5px]" : "text-[9.5px]"} tracking-[0.12em] uppercase px-2 py-[3px] rounded ${step === 3 ? "bg-emerald-400/[0.12] text-emerald-400" : "bg-amber-500/[0.12] text-amber-400"}`} style={monoFont}>
          {step === 3 ? "Listening" : compact ? "Examiner" : "Examiner speaking"}
        </span>
      </div>
    </div>
  )
}

/* ═══════════════════════════════════════════════════
   Knowledge Graph SVG
   ═══════════════════════════════════════════════════ */
function KnowledgeGraphViz() {
  return (
    <div className="border border-white/[0.14] rounded-[10px] bg-[#09090b] overflow-hidden shadow-[0_30px_80px_-30px_rgba(245,158,11,0.15)]">
      {/* Title bar */}
      <div className="h-8 border-b border-white/[0.08] flex items-center px-3.5 gap-2.5 text-[10px] text-white/40" style={monoFont}>
        <Brain className="h-3 w-3 text-amber-400" />
        <span>your_graph.neo4j · legal_reasoning</span>
        <span className="ml-auto text-amber-400">session 14 → 15</span>
      </div>

      {/* Graph */}
      <div className="relative h-[280px] md:h-[360px]" style={{ background: "radial-gradient(circle at 50% 50%, rgba(245,158,11,0.04), transparent 65%)" }}>
        <svg viewBox="0 0 600 360" width="100%" height="100%" className="block">
          <defs>
            <radialGradient id="gMastered" cx="50%" cy="50%" r="50%"><stop offset="0%" stopColor="#fbbf24" stopOpacity="0.9" /><stop offset="100%" stopColor="#f59e0b" stopOpacity="0.15" /></radialGradient>
            <radialGradient id="gShaky" cx="50%" cy="50%" r="50%"><stop offset="0%" stopColor="#fbbf24" stopOpacity="0.55" /><stop offset="100%" stopColor="#f59e0b" stopOpacity="0.05" /></radialGradient>
            <radialGradient id="gWeak" cx="50%" cy="50%" r="50%"><stop offset="0%" stopColor="#ef4444" stopOpacity="0.7" /><stop offset="100%" stopColor="#ef4444" stopOpacity="0.05" /></radialGradient>
          </defs>

          {/* Edges */}
          {([
            [300,180,150,90,0.85,false],[300,180,440,80,0.75,false],[300,180,480,180,0.9,false],
            [300,180,430,270,0.45,true],[300,180,160,250,0.3,true],[300,180,80,190,0.6,false],
            [150,90,80,190,0.4,true],[440,80,480,180,0.55,false],[480,180,430,270,0.5,false],
            [160,250,80,190,0.35,true],[300,180,300,320,0.25,true],
          ] as [number,number,number,number,number,boolean][]).map(([x1,y1,x2,y2,s,d], i) => (
            <line key={i} x1={x1} y1={y1} x2={x2} y2={y2}
              stroke={d ? "#ef4444" : "#f59e0b"}
              strokeOpacity={d ? 0.35 : 0.15 + s * 0.5}
              strokeWidth={d ? 1 : 0.6 + s * 1.3}
              strokeDasharray={d ? "3 3" : "none"}
            />
          ))}

          {/* Nodes */}
          {([
            [300,180,26,"Contracts","center"],[150,90,18,"Minors · s.11","mastered"],
            [440,80,16,"Mohori Bibee","mastered"],[480,180,18,"Void ab initio","mastered"],
            [430,270,14,"Necessaries","shaky"],[160,250,14,"Ratification","weak"],
            [80,190,14,"Capacity","shaky"],[300,320,12,"Restitution","weak"],
          ] as [number,number,number,string,string][]).map(([x,y,r,label,kind], i) => {
            const fill = kind === "center" ? "#f59e0b" : kind === "mastered" ? "url(#gMastered)" : kind === "shaky" ? "url(#gShaky)" : "url(#gWeak)"
            const stroke = kind === "center" ? "#fbbf24" : kind === "mastered" ? "rgba(245,158,11,0.7)" : kind === "shaky" ? "rgba(245,158,11,0.4)" : "rgba(239,68,68,0.6)"
            return (
              <g key={i}>
                <circle cx={x} cy={y} r={r} fill={fill} stroke={stroke} strokeWidth={kind === "center" ? 1.5 : 1} />
                {kind === "center" && (
                  <circle cx={x} cy={y} r={r + 8} fill="none" stroke="#f59e0b" strokeOpacity="0.25" strokeWidth="1">
                    <animate attributeName="r" values={`${r+4};${r+14};${r+4}`} dur="2.4s" repeatCount="indefinite" />
                    <animate attributeName="stroke-opacity" values="0.35;0;0.35" dur="2.4s" repeatCount="indefinite" />
                  </circle>
                )}
                <text x={x} y={y + r + 14} textAnchor="middle" fontSize={kind === "center" ? 11 : 9.5} fontWeight={kind === "center" ? 600 : 500}
                  fill={kind === "center" ? "#fff" : "rgba(255,255,255,0.7)"} fontFamily="Inter, sans-serif" letterSpacing="0.01em">{label}</text>
              </g>
            )
          })}

          {/* Animated edge */}
          <line x1="300" y1="180" x2="430" y2="270" stroke="#fbbf24" strokeWidth="1.5" strokeDasharray="4 3">
            <animate attributeName="stroke-dashoffset" from="14" to="0" dur="1.4s" repeatCount="indefinite" />
          </line>
        </svg>

        {/* Legend */}
        <div className="absolute bottom-3 left-3.5 flex gap-3.5 text-[9.5px] text-white/55" style={monoFont}>
          <span className="inline-flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-amber-500" /> mastered</span>
          <span className="inline-flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-amber-500/45" /> shaky</span>
          <span className="inline-flex items-center gap-1.5"><span className="w-2 h-2 rounded-full bg-red-500/70" /> weak</span>
        </div>
      </div>

      {/* Session timeline */}
      <div className="border-t border-white/[0.08] px-4 py-3.5 flex items-center gap-3.5">
        <div className="text-[9.5px] text-white/40 tracking-[0.08em] uppercase whitespace-nowrap" style={monoFont}>Session 1 → 15</div>
        <div className="flex-1 flex items-end gap-[3px] h-7">
          {Array.from({ length: 15 }).map((_, i) => {
            const h = 6 + i * 1.4 + (i % 3 === 0 ? 2 : 0)
            return <div key={i} className="flex-1 rounded-sm" style={{ height: `${h * 0.9}px`, background: i < 14 ? "rgba(245,158,11,0.45)" : "#fbbf24" }} />
          })}
        </div>
        <div className="text-[10px] text-amber-400 whitespace-nowrap" style={monoFont}>+7 edges today</div>
      </div>
    </div>
  )
}

/* ═══════════════════════════════════════════════════
   Main Page
   ═══════════════════════════════════════════════════ */
export default function CLATPage() {
  return (
    <div className={`${serif.variable} ${mono.variable} min-h-screen bg-[#0a0a0b] text-white overflow-x-hidden`}>

      {/* ─── HEADER ─── */}
      <header className="sticky top-0 z-50 border-b border-white/[0.08] bg-[#0a0a0b]/80 backdrop-blur-xl">
        <div className="max-w-[1200px] mx-auto h-14 flex items-center justify-between px-5 md:px-9">
          <div className="flex items-center gap-6">
            <Link href="/" className="text-[17px] font-semibold tracking-tight" style={clash}>VOXAM</Link>
            <div className="hidden md:flex gap-5 text-[13px] text-white/60">
              <Link href="/clat" className="hover:text-white transition-colors">CLAT</Link>
              <Link href="#pricing" className="hover:text-white transition-colors">Pricing</Link>
              <Link href="/about" className="hover:text-white transition-colors">About</Link>
            </div>
          </div>
          <div className="flex items-center gap-3">
            <span className="hidden md:inline text-[13px] text-white/50">
              <Link href="/login" className="hover:text-white transition-colors">Sign in</Link>
            </span>
            <Link href="/clat/pre-exam">
              <button className="bg-amber-500 text-[#0a0a0b] px-4 md:px-[18px] py-2.5 rounded-full text-[13px] font-semibold inline-flex items-center gap-1.5 hover:bg-amber-400 transition-colors">
                Start CLAT Exam <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </Link>
          </div>
        </div>
      </header>

      <main>
        {/* ─── HERO ─── */}
        <section className="max-w-[1200px] mx-auto px-5 md:px-9">
          <div className="grid grid-cols-1 lg:grid-cols-[1fr_1.1fr] gap-10 lg:gap-10 py-8 md:py-8 lg:items-center lg:min-h-[520px]">
            {/* Left: Copy */}
            <motion.div initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, delay: 0.1 }}>
              <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-500/10 border border-amber-500/25 text-amber-400 text-[11px] font-medium tracking-[0.02em]">
                <span className="w-[5px] h-[5px] rounded-full bg-amber-400 animate-pulse" />
                Live · CLAT 2027 beta
              </span>
              <h1 className="text-[46px] md:text-[56px] lg:text-[76px] font-semibold tracking-tight leading-[0.98] mt-4 md:mt-5" style={clash}>
                The first AI<br />that <span className="text-amber-400">examines</span><br />your reasoning.
              </h1>
              <p className="text-[14.5px] md:text-[17px] leading-relaxed text-white/65 max-w-[380px] mt-4 md:mt-5" style={serifFont}>
                Not quizzes you. Not grades you. <em>Examines</em> you - the way a professor would, live, by voice.
              </p>
              <div className="flex items-center gap-2.5 mt-6 md:mt-7">
                <Link href="/clat/pre-exam">
                  <button className="bg-amber-500 text-[#0a0a0b] px-5 md:px-[22px] py-3.5 rounded-full text-[14px] font-semibold inline-flex items-center gap-1.5 hover:bg-amber-400 transition-colors">
                    Take Your First Exam <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </Link>
                <span className="text-[12px] text-white/40">15 min free · no card</span>
              </div>
              {/* Mobile CTA - full width */}
              <div className="lg:hidden mt-5">
                <span className="text-[11px] text-white/40 text-center block">15 min free · no card</span>
              </div>
            </motion.div>

            {/* Right: Live Demo */}
            <motion.div initial={{ opacity: 0, y: 30 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7, delay: 0.3 }}>
              <div className="hidden lg:block"><LiveExamDemo /></div>
              <div className="lg:hidden"><LiveExamDemo compact /></div>
            </motion.div>
          </div>
        </section>

        {/* ─── BACKED BY ─── */}
        <section className="max-w-[1200px] mx-auto px-5 md:px-9 pb-5 md:pb-5">
          <motion.div className="flex flex-col md:flex-row items-center justify-center gap-3.5 md:gap-0"
            initial={{ opacity: 0 }} whileInView={{ opacity: 1 }} viewport={{ once: true }} transition={{ duration: 0.6 }}>
            <span className="text-[9px] md:text-[10px] font-semibold tracking-[0.18em] uppercase text-white/50 md:mr-6">Backed by · Startup Programs</span>
            <div className="flex items-center gap-4 md:gap-0">
              {[
                { n: "Deepgram", color: "#ffffff", d: "M11.203 24H1.517a.364.364 0 0 1-.258-.62l6.239-6.275a.366.366 0 0 1 .259-.108h3.52c2.723 0 5.025-2.127 5.107-4.845a5.004 5.004 0 0 0-4.999-5.148H7.613v4.646c0 .2-.164.364-.365.364H.968a.365.365 0 0 1-.363-.364V.364C.605.164.768 0 .969 0h10.416c6.684 0 12.111 5.485 12.01 12.187C23.293 18.77 17.794 24 11.202 24z" },
                { n: "Redis", color: "#FF4438", d: "M22.71 13.145c-1.66 2.092-3.452 4.483-7.038 4.483-3.203 0-4.397-2.825-4.48-5.12.701 1.484 2.073 2.685 4.214 2.63 4.117-.133 6.94-3.852 6.94-7.239 0-4.05-3.022-6.972-8.268-6.972-3.752 0-8.4 1.428-11.455 3.685C2.59 6.937 3.885 9.958 4.35 9.626c2.648-1.904 4.748-3.13 6.784-3.744C8.12 9.244.886 17.05 0 18.425c.1 1.261 1.66 4.648 2.424 4.648.232 0 .431-.133.664-.365a100.49 100.49 0 0 0 5.54-6.765c.222 3.104 1.748 6.898 6.014 6.898 3.819 0 7.604-2.756 9.33-8.965.2-.764-.73-1.361-1.261-.73zm-4.349-5.013c0 1.959-1.926 2.922-3.685 2.922-.941 0-1.664-.247-2.235-.568 1.051-1.592 2.092-3.225 3.21-4.973 1.972.334 2.71 1.43 2.71 2.619z" },
                { n: "Neo4j", color: "#4581C3", d: "M9.629 13.227c-.593 0-1.139.2-1.58.533l-2.892-1.976a2.61 2.61 0 0 0 .101-.711 2.633 2.633 0 0 0-2.629-2.629A2.632 2.632 0 0 0 0 11.073a2.632 2.632 0 0 0 2.629 2.629c.593 0 1.139-.2 1.579-.533L7.1 15.145c-.063.226-.1.465-.1.711 0 .247.037.484.1.711l-2.892 1.976a2.608 2.608 0 0 0-1.579-.533A2.632 2.632 0 0 0 0 20.639a2.632 2.632 0 0 0 2.629 2.629 2.632 2.632 0 0 0 2.629-2.629c0-.247-.037-.485-.101-.711l2.892-1.976c.441.333.987.533 1.58.533a2.633 2.633 0 0 0 2.629-2.629c0-1.45-1.18-2.629-2.629-2.629ZM16.112.732c-4.72 0-7.888 2.748-7.888 8.082v3.802a3.525 3.525 0 0 1 3.071.008v-3.81c0-3.459 1.907-5.237 4.817-5.237s4.817 1.778 4.817 5.237v8.309H24V8.814C24 3.448 20.832.732 16.112.732Z" },
              ].map((b, i) => (
                <div key={b.n} className="flex items-center">
                  {i > 0 && <div className="hidden md:block w-px h-7 bg-white/15 mx-7" />}
                  <div className="inline-flex items-center gap-1.5 md:gap-2.5 opacity-75">
                    <svg className="w-[14px] h-[14px] md:w-[22px] md:h-[22px] shrink-0" viewBox="0 0 24 24" fill={b.color}><path d={b.d} /></svg>
                    <span className="text-[11px] md:text-[15px] font-semibold text-white/85 tracking-tight">{b.n}</span>
                  </div>
                </div>
              ))}
            </div>
          </motion.div>
        </section>

        {/* ─── THREE PILLARS ─── */}
        <section className="border-t border-white/[0.08]">
          <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-14 md:py-14">
            <motion.div className="flex flex-col md:flex-row md:justify-between md:items-end mb-8"
              initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ duration: 0.5 }}>
              <h2 className="text-[28px] md:text-[40px] font-semibold tracking-tight leading-tight max-w-[420px]" style={clash}>
                Three things VOXAM does that no one else can.
              </h2>
              <span className="text-[11px] text-white/35 mt-2 md:mt-0" style={monoFont}>§ 01-03</span>
            </motion.div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3.5">
              {[
                { n: "01", t: "Voice examination", d: "Speak your reasoning. The AI checks if you actually understood.", icon: Mic },
                { n: "02", t: "Follow-up probes", d: "Facts get twisted. \"What if she lied about her age?\" Tests the principle, not the memory.", icon: MessageSquare },
                { n: "03", t: "Cross-session memory", d: "Remembers where your reasoning broke last time. Re-examines before it slips.", icon: Brain },
              ].map((item, i) => (
                <motion.div key={item.n} className="border border-white/[0.08] rounded-md p-6 md:p-7 md:h-[280px] flex flex-col justify-between"
                  style={{ background: "linear-gradient(180deg, rgba(245,158,11,0.02) 0%, transparent 60%)" }}
                  initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ duration: 0.4, delay: i * 0.1 }}>
                  <div>
                    <div className="text-[44px] font-medium text-amber-500/70 leading-none" style={monoFont}>{item.n}</div>
                    <h3 className="text-[22px] font-semibold tracking-tight mt-5 mb-2.5" style={clash}>{item.t}</h3>
                    <p className="text-[14px] leading-relaxed text-white/60" style={serifFont}>{item.d}</p>
                  </div>
                  <item.icon className="h-[22px] w-[22px] text-amber-400/80 mt-4 md:mt-0" />
                </motion.div>
              ))}
            </div>
          </div>
        </section>

        {/* ─── HOW THE EXAMINATION WORKS ─── */}
        <section className="border-t border-white/[0.08] bg-amber-500/[0.025]">
          <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-16 md:py-16">
            <motion.div className="flex flex-col md:flex-row md:justify-between md:items-end mb-9"
              initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ duration: 0.5 }}>
              <div>
                <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-400">see how it works</div>
                <h2 className="text-[30px] md:text-[40px] font-semibold tracking-tight leading-tight mt-2.5 max-w-[540px]" style={clash}>
                  Your AI Agent Examiner, <span className="text-amber-400">Live</span>.
                </h2>
                <p className="text-[15px] italic text-white/55 mt-3 max-w-[540px]" style={serifFont}>
                  Not a chatbot. An examiner - that hears you, challenges you, remembers you.
                </p>
              </div>
              <span className="hidden md:inline text-[11px] text-white/35 mt-2 md:mt-0" style={monoFont}>§ the method</span>
            </motion.div>

            {/* Desktop: 4-column grid */}
            <div className="hidden md:grid md:grid-cols-4 gap-px bg-white/[0.08] border border-white/[0.08] rounded-md overflow-hidden">
              {[
                { n: 1, t: "Read the Passage", d: "Real CLAT-format passages - legal principle plus fact scenario. Read at your own pace, like the actual exam." },
                { n: 2, t: "Explain Your Reasoning", d: "The AI examiner asks questions from the passage. Explain out loud - no hiding behind option elimination." },
                { n: 3, t: "Get Challenged", d: "Follow-ups twist the facts - \"What if she lied about her age?\" Tests whether you actually understood the principle." },
                { n: 4, t: "Know Where You Stand", d: "See exactly where you're strong and weak across Constitutional Law, Torts, Contracts, Criminal Law, and current legislation." },
              ].map((s, i) => (
                <motion.div key={s.n} className="bg-[#0a0a0b] p-6 flex flex-col gap-3.5 min-h-[240px]"
                  initial={{ opacity: 0, y: 15 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ duration: 0.4, delay: i * 0.1 }}>
                  <div className="w-8 h-8 rounded-full bg-amber-500 text-[#0a0a0b] font-bold text-[14px] flex items-center justify-center" style={clash}>{s.n}</div>
                  <h3 className="text-[18px] font-semibold tracking-tight leading-tight" style={clash}>{s.t}</h3>
                  <p className="text-[13px] leading-relaxed text-white/60" style={serifFont}>{s.d}</p>
                </motion.div>
              ))}
            </div>

            {/* Mobile: vertical list */}
            <div className="md:hidden space-y-0">
              {[
                { n: 1, t: "Read the Passage", d: "Real CLAT-format passages - legal principle plus fact scenario. Read at your own pace, like the actual exam." },
                { n: 2, t: "Explain Your Reasoning", d: "The AI examiner asks questions from the passage. Explain out loud - no hiding behind option elimination." },
                { n: 3, t: "Get Challenged", d: "Follow-ups twist the facts - \"What if she lied about her age?\" Tests whether you actually understood the principle." },
                { n: 4, t: "Know Where You Stand", d: "See exactly where you're strong and weak across Constitutional Law, Torts, Contracts, Criminal Law, and current legislation." },
              ].map((s, i) => (
                <div key={s.n} className={`grid grid-cols-[28px_1fr] gap-3.5 py-3.5 ${i > 0 ? "border-t border-dashed border-white/[0.08]" : ""}`}>
                  <div className="w-[26px] h-[26px] rounded-full bg-amber-500 text-[#0a0a0b] font-bold text-[12px] flex items-center justify-center shrink-0 mt-0.5">{s.n}</div>
                  <div>
                    <div className="text-[14px] font-semibold mb-1" style={clash}>{s.t}</div>
                    <p className="text-[12.5px] leading-relaxed text-white/60" style={serifFont}>{s.d}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* ─── KNOWLEDGE GRAPH ─── */}
        <section className="border-t border-white/[0.08]">
          <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-16 md:py-[72px]">
            <div className="grid grid-cols-1 lg:grid-cols-[1fr_1.15fr] gap-10 lg:gap-14 items-center">
              {/* Left: Copy */}
              <motion.div initial={{ opacity: 0, x: -20 }} whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true }} transition={{ duration: 0.5 }}>
                <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-400">the memory</div>
                <h2 className="text-[32px] md:text-[44px] font-semibold tracking-tight leading-[1.02] mt-2.5" style={clash}>
                  A <span className="text-amber-400">knowledge graph</span> of <em className="font-normal" style={serifFont}>your</em> reasoning.
                </h2>
                <p className="text-[15px] leading-relaxed text-white/65 mt-5 max-w-[460px]" style={serifFont}>
                  Every session, VOXAM builds a live map of <strong className="text-white font-medium">what you know</strong>, <strong className="text-white font-medium">what you half-know</strong>, and <strong className="text-white font-medium">where your reasoning slipped</strong>. Not a score. A graph - concepts linked to the cases, principles, and past mistakes that anchor them.
                </p>
                <p className="text-[15px] leading-relaxed text-white/65 mt-3.5 max-w-[460px]" style={serifFont}>
                  The examiner reads this graph before every new exam. It revisits weak edges first. Re-examines a concept the moment the model predicts it&apos;s about to slip. <span className="text-amber-400 italic">The longer you use it, the sharper it gets at you.</span>
                </p>
                <div className="flex gap-7 mt-8">
                  {[
                    { k: "4.2k", v: "concepts mapped" },
                    { k: "18", v: "edges per student avg" },
                    { k: "94%", v: "retrieval after re-exam" },
                  ].map(x => (
                    <div key={x.v}>
                      <div className="text-[24px] font-semibold text-amber-400 leading-none tracking-tight" style={clash}>{x.k}</div>
                      <div className="text-[11px] text-white/45 mt-1.5 tracking-[0.02em]">{x.v}</div>
                    </div>
                  ))}
                </div>
              </motion.div>

              {/* Right: Graph */}
              <motion.div initial={{ opacity: 0, x: 20 }} whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true }} transition={{ duration: 0.6, delay: 0.15 }}>
                <KnowledgeGraphViz />
              </motion.div>
            </div>
          </div>
        </section>

        {/* ─── WHY VOXAM (comparison) ─── */}
        <section className="border-t border-white/[0.08]">
          <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-14 md:py-14">
            <motion.div initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ duration: 0.5 }}>
              <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-400 mb-2.5">the problem</div>
              <h2 className="text-[28px] md:text-[40px] font-semibold tracking-tight leading-tight mb-4" style={clash}>
                Coaching tests what you <span className="text-red-400">remember</span>.<br className="hidden md:block" />{" "}
                CLAT tests how you <span className="text-amber-400">reason</span>.
              </h2>
              <p className="text-[14px] md:text-[15px] leading-relaxed text-white/70 max-w-[600px] mb-6" style={serifFont}>
                You&apos;ve done 40+ mocks. Your score plateaued at 85. The gap isn&apos;t effort - it&apos;s that mocks grade the answer, not the reasoning behind it.
              </p>
            </motion.div>
            <div className="border border-white/[0.08] rounded-md overflow-hidden">
              {[
                ["Traditional mocks", false, "Grade the final letter. Reveal nothing about why you got it."],
                ["Coaching classes", false, "1 teacher, 60 students. No one hears your reasoning."],
                ["VOXAM", true, "Asks you to explain. Probes the edge cases. Remembers your weak spots."],
              ].map(([name, isVoxam, desc], i) => (
                <div key={i} className={`px-5 py-4 ${i > 0 ? "border-t border-white/[0.08]" : ""} ${isVoxam ? "bg-amber-500/[0.04]" : ""}`}>
                  <div className="flex items-center gap-2.5 mb-1">
                    <span className={`text-[11px] w-5 h-5 rounded inline-flex items-center justify-center ${isVoxam ? "bg-amber-500/15 text-amber-400" : "bg-red-400/10 text-red-400"}`}>
                      {isVoxam ? "✓" : "✗"}
                    </span>
                    <span className={`text-[13px] font-medium ${isVoxam ? "text-white" : "text-white/80"}`}>{name as string}</span>
                  </div>
                  <div className="text-[11.5px] text-white/55 leading-relaxed pl-[30px]">{desc as string}</div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* ─── PRICING ─── */}
        <section id="pricing" className="border-t border-white/[0.08]">
          <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-14 md:py-14 text-center">
            <motion.div initial={{ opacity: 0, y: 20 }} whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ duration: 0.5 }}>
              <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-400">one plan · everything included</div>
              <div className="text-[64px] md:text-[90px] font-semibold tracking-tight text-amber-400 mt-3 leading-none" style={clash}>₹4,999</div>
              <div className="text-[14px] md:text-[16px] text-white/60 italic mt-1" style={serifFont}>one-time · until CLAT 2027</div>
              <div className="flex flex-wrap justify-center gap-x-7 gap-y-3 mt-7">
                {["300 min voice", "all 5 CLAT sections", "daily GK", "correction reports", "mastery tracking", "unlimited chat"].map(f => (
                  <span key={f} className="inline-flex items-center gap-1.5 text-[13px] text-white/75">
                    <Check className="h-3.5 w-3.5 text-amber-400" /> {f}
                  </span>
                ))}
              </div>
              <div className="mt-8 flex flex-wrap justify-center gap-3">
                <Link href="/clat/pricing">
                  <button className="bg-amber-500 text-[#0a0a0b] px-6 py-3.5 rounded-full text-[14px] font-semibold inline-flex items-center gap-1.5 hover:bg-amber-400 transition-colors">
                    Get the CLAT 2027 pass <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </Link>
                <Link href="/clat/pre-exam">
                  <button className="border border-white/20 text-white/80 px-6 py-3.5 rounded-full text-[14px] font-medium hover:border-white/40 hover:text-white transition-colors">
                    Try free first
                  </button>
                </Link>
              </div>
              <p className="text-[10.5px] text-white/40 italic mt-3" style={serifFont}>7-day refund · no questions asked</p>
            </motion.div>
          </div>
        </section>

        {/* ─── FAQ ─── */}
        <section className="border-t border-white/[0.08]">
          <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-14 md:py-14">
            <div className="max-w-[720px] mx-auto">
              <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-400">questions aspirants ask</div>
              <h2 className="text-[24px] md:text-[32px] font-semibold tracking-tight mt-2.5 mb-5" style={clash}>FAQ</h2>
              {[
                ["Does it work in Indian English accents?", "Yes. The speech-to-text handles Indian English regional accents well. We don't grade your pronunciation - only your reasoning."],
                ["What if I fumble mid-sentence?", "The AI waits. You can pause, restart, or say \"let me re-try.\" It's an examiner, not a stenographer."],
                ["Is this CLAT-aligned or NLSAT?", "Built for CLAT 2026 and 2027 syllabi - passage-based reasoning across all 5 sections. We'll add AILET in July."],
                ["Can my parents see progress?", "Weekly digest to any email or WhatsApp. Score, time spent, topics attempted. Nothing about specific wrong answers."],
                ["Offline?", "Not yet. VOXAM needs a live connection for voice. Works on 2G in our testing."],
              ].map(([q, a], i) => (
                <div key={i} className={`py-3.5 ${i === 0 ? "border-t border-white/[0.08]" : "border-t border-dashed border-white/[0.08]"}`}>
                  <div className="flex items-start gap-2.5">
                    <span className="text-[10.5px] text-amber-500/70 mt-0.5 shrink-0" style={monoFont}>Q{i + 1}</span>
                    <span className="text-[13.5px] font-medium leading-snug">{q}</span>
                  </div>
                  <p className="text-[12.5px] leading-relaxed text-white/60 mt-1.5 pl-7" style={serifFont}>{a}</p>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* ─── FINAL CTA ─── */}
        <section className="border-t border-white/[0.08]" style={{ background: "linear-gradient(180deg, rgba(245,158,11,0.06) 0%, transparent 70%)" }}>
          <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-16 md:py-20 text-center">
            <motion.div initial={{ opacity: 0, scale: 0.95 }} whileInView={{ opacity: 1, scale: 1 }} viewport={{ once: true }} transition={{ duration: 0.6 }}>
              <h2 className="text-[32px] md:text-[48px] font-semibold tracking-tight leading-tight" style={clash}>
                Your first 15 minutes<br />are free.
              </h2>
              <p className="text-[14px] text-white/60 italic mt-3" style={serifFont}>
                One passage. Three questions. One probe.<br />Decide after.
              </p>
              <Link href="/clat/pre-exam">
                <button className="bg-amber-500 text-[#0a0a0b] px-6 py-4 rounded-full text-[14px] font-semibold inline-flex items-center gap-1.5 hover:bg-amber-400 transition-colors mt-6">
                  Take your first exam <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </Link>
              <p className="text-[10.5px] text-white/40 mt-3">No card · no sign-up for first 15 minutes</p>
            </motion.div>
          </div>
        </section>
      </main>

      {/* ─── FOOTER ─── */}
      <footer className="border-t border-white/[0.08] bg-[#060607]">
        <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-10 md:py-16">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-8 mb-10">
            <div className="col-span-2 md:col-span-1">
              <Link href="/" className="text-[17px] font-semibold tracking-tight block mb-3.5" style={clash}>VOXAM</Link>
              <p className="text-[13px] text-white/40 leading-relaxed">
                AI-powered voice examination. Know what you actually understand.
              </p>
            </div>
            {[
              { h: "Product", items: [{ l: "Features", href: "/#features" }, { l: "Pricing", href: "#pricing" }, { l: "How it Works", href: "#" }] },
              { h: "Exam Prep", items: [{ l: "CLAT Prep", href: "/clat", amber: true }, { l: "Blog", href: "/blog" }, { l: "About", href: "/about" }] },
              { h: "Contact", items: [{ l: "vasanthan@voxam.in", href: "mailto:vasanthan@voxam.in" }] },
            ].map(col => (
              <div key={col.h}>
                <h3 className="text-[9.5px] text-amber-400 tracking-[0.16em] uppercase font-semibold mb-3">{col.h}</h3>
                <ul className="space-y-2.5">
                  {col.items.map(item => (
                    <li key={item.l}>
                      <Link href={item.href} className={`text-[12px] ${(item as { amber?: boolean }).amber ? "text-amber-400 hover:text-amber-300" : "text-white/55 hover:text-white"} transition-colors`}>
                        {item.l}
                      </Link>
                    </li>
                  ))}
                  {col.h === "Contact" && (
                    <li className="flex gap-3 pt-1">
                      <a href="https://linkedin.com/in/vasanthan-arutselvan" target="_blank" rel="noopener noreferrer" className="w-[26px] h-[26px] rounded-md border border-white/[0.08] flex items-center justify-center text-white/50 hover:text-white transition-colors" aria-label="LinkedIn">
                        <Linkedin className="h-[11px] w-[11px]" />
                      </a>
                    </li>
                  )}
                </ul>
              </div>
            ))}
          </div>
          <div className="flex flex-col md:flex-row justify-between items-center pt-6 border-t border-white/[0.08] text-[10px] text-white/35">
            <p style={serifFont} className="italic">Bengaluru · Remote</p>
            <p>&copy; {new Date().getFullYear()} VOXAM. All rights reserved.</p>
          </div>
        </div>
      </footer>
    </div>
  )
}
