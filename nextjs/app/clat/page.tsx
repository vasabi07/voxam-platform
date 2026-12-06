"use client"

import { useState, useEffect } from "react"
import Link from "next/link"
import { motion } from "motion/react"
import { HeroMedia } from "@/components/site/HeroMedia"
import { GateLink, LiveOnly, PausedOnly, usePaused } from "@/components/site/Paused"
import {
  ArrowRight, Mic, Check,
  Linkedin, Newspaper
} from "lucide-react"



const clash: React.CSSProperties = { fontFamily: "'Inter', sans-serif" }
const serifFont: React.CSSProperties = { fontFamily: "'Inter', sans-serif" }
const monoFont: React.CSSProperties = { fontFamily: "'Inter', sans-serif", letterSpacing: "0.08em" }

// After sign-in, land on the CLAT voice exam. A `next` under /clat also picks
// the CLAT trial in app/auth/callback/route.ts.
const LOGIN_HREF = "/login?next=/clat/pre-exam"

/* ═══════════════════════════════════════════════════
   Animated Live Exam Demo
   ═══════════════════════════════════════════════════ */
function LiveExamDemo({ compact = false }: { compact?: boolean }) {
  const [step, setStep] = useState(0)
  useEffect(() => {
    const id = setInterval(() => setStep(s => (s + 1) % 4), 2200)
    return () => clearInterval(id)
  }, [])

  // Start from a fixed value so the server and client render the same HTML;
  // the interval below randomises the bars after hydration.
  const [bars, setBars] = useState<number[]>(() => Array(20).fill(0.3))
  useEffect(() => {
    const id = setInterval(() => setBars(Array(20).fill(0).map(() => Math.random())), 120)
    return () => clearInterval(id)
  }, [])

  const options = compact
    ? ["Sale of a bicycle", "Loan for college, guardian co-signs", "Land purchase, alone"]
    : ["Sale of a bicycle he uses daily", "Loan for college fees, with his guardian co-signing", "Purchase of land he signed for alone", "None of the above"]
  const letters = compact ? ["A", "B", "C"] : ["A", "B", "C", "D"]

  return (
    <div className="border border-white/[0.14] rounded-xl overflow-hidden bg-[#0F0F0F] shadow-[0_30px_80px_-20px_rgba(232,197,71,0.15)]">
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
            <div key={i} className={`grid ${compact ? "grid-cols-[22px_1fr]" : "grid-cols-[26px_1fr_auto]"} gap-2.5 items-center ${compact ? "px-2.5 py-2" : "px-3 py-2.5"} mb-1.5 rounded-lg border transition-colors duration-300 ${isSel ? "bg-amber-500/[0.08] border-amber-500" : "bg-white/[0.025] border-white/[0.08]"}`}>
              <span className={`${compact ? "w-5 h-5 text-[10px]" : "w-[22px] h-[22px] text-[11px]"} rounded-[5px] inline-flex items-center justify-center font-medium ${isSel ? "bg-amber-500/20 text-amber-400" : "bg-white/[0.06] text-white/50"}`} style={monoFont}>
                {letters[i]}
              </span>
              <span className={`${compact ? "text-[11.5px]" : "text-[12.5px]"} ${isSel ? "text-white" : "text-white/70"}`}>{opt}</span>
              {/* Rendered on the chosen row from the start (invisible until picked) so the row never re-wraps. */}
              {!compact && i === 1 && (
                <span className={`text-[9.5px] text-amber-400 tracking-[0.1em] flex items-center gap-1 transition-opacity duration-300 ${isSel ? "opacity-100" : "opacity-0"}`} style={monoFont}>
                  <Check className="h-3 w-3" /> YOUR ANSWER
                </span>
              )}
            </div>
          )
        })}

        {/* Always in the layout (space reserved), faded in at step 2, so the hero never changes height. */}
        <div aria-hidden={step < 2} className={`mt-2.5 ${compact ? "px-2.5 py-2" : "px-3 py-2.5"} bg-amber-500/[0.04] border-l-2 border-amber-500 rounded-sm transition-opacity duration-500 ${step >= 2 ? "opacity-100" : "opacity-0"}`}>
            <div className={`${compact ? "text-[8.5px]" : "text-[9.5px]"} text-amber-500/80 tracking-[0.14em] uppercase mb-1`}>Examiner asked</div>
            <p className={`${compact ? "text-[11.5px] leading-snug" : "text-[13px]"} text-white/85`} style={serifFont}>
              &ldquo;And if the loan was for necessaries - food, not college - would that change anything?&rdquo;
            </p>
          </div>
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
              background: step === 3 ? "#E8C547" : "rgba(255,255,255,0.2)",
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
    <div className="border border-white/[0.14] rounded-[10px] bg-[#0F0F0F] overflow-hidden shadow-[0_30px_80px_-30px_rgba(232,197,71,0.15)]">
      {/* Title bar */}
      <div className="h-8 border-b border-white/[0.08] flex items-center px-3.5 gap-2.5 text-[10px] text-white/40" style={monoFont}>
        <span>your progress map · legal reasoning</span>
        <span className="ml-auto text-amber-400">mock-up</span>
      </div>

      {/* Graph */}
      <div className="relative h-[280px] md:h-[360px]">
        <svg viewBox="0 0 600 360" width="100%" height="100%" className="block">
          <defs>
            <radialGradient id="gMastered" cx="50%" cy="50%" r="50%"><stop offset="0%" stopColor="#E8C547" stopOpacity="0.9" /><stop offset="100%" stopColor="#f59e0b" stopOpacity="0.15" /></radialGradient>
            <radialGradient id="gShaky" cx="50%" cy="50%" r="50%"><stop offset="0%" stopColor="#E8C547" stopOpacity="0.55" /><stop offset="100%" stopColor="#f59e0b" stopOpacity="0.05" /></radialGradient>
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
            const stroke = kind === "center" ? "#E8C547" : kind === "mastered" ? "rgba(232,197,71,0.7)" : kind === "shaky" ? "rgba(232,197,71,0.4)" : "rgba(239,68,68,0.6)"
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
          <line x1="300" y1="180" x2="430" y2="270" stroke="#E8C547" strokeWidth="1.5" strokeDasharray="4 3">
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
            return <div key={i} className="flex-1 rounded-sm" style={{ height: `${h * 0.9}px`, background: i < 14 ? "rgba(232,197,71,0.45)" : "#E8C547" }} />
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
  const paused = usePaused()
  return (
    <div className={`theme-clat min-h-screen bg-[#0A0A0A] text-white overflow-x-hidden`}>

      {/* ─── HEADER ─── */}
      <header className="sticky top-0 z-50 border-b border-[#E8C547] bg-[#0A0A0A]/90 backdrop-blur-xl">
        <div className="max-w-[1200px] mx-auto h-14 flex items-center justify-between px-5 md:px-9">
          <div className="flex items-center gap-7">
            {/* Same logo as the CLAT app header (app/clat/(app)/layout.tsx), so the landing and the app read as one product. */}
            <Link href="/clat" className="flex items-baseline gap-3" aria-label="VOXAM CLAT">
              <span className="text-lg font-black tracking-[0.15em] text-white">VO<span className="text-[#E8C547]">X</span>AM</span>
              <span className="text-xs tracking-[0.2em] text-[#BFBFBF] font-medium">CLAT</span>
            </Link>
            <div className="hidden md:flex gap-6 text-xs tracking-[0.12em] font-semibold text-[#BFBFBF]">
              <a href="#gk" className="hover:text-white transition-colors">DAILY GK</a>
              <a href="#how-it-works" className="hover:text-white transition-colors">HOW IT WORKS</a>
            </div>
          </div>
          <div className="flex items-center gap-2 md:gap-3">
            <GateLink
              href={LOGIN_HREF}
              hideWhenPaused
              className="border border-white/25 text-white/85 px-3.5 md:px-4 py-2 rounded-full text-[13px] font-medium hover:border-white/50 hover:text-white transition-colors"
            >
              Log in
            </GateLink>
            <GateLink href="/clat/pre-exam">
              <button className="bg-amber-500 text-[#0A0A0A] px-4 md:px-[18px] py-2.5 rounded-full text-[13px] font-semibold inline-flex items-center gap-1.5 hover:bg-amber-400 transition-colors">
                <span className="hidden sm:inline"><LiveOnly>Start CLAT Exam</LiveOnly><PausedOnly>Ask for access</PausedOnly></span>
                <span className="sm:hidden"><LiveOnly>Start</LiveOnly><PausedOnly>Access</PausedOnly></span> <ArrowRight className="h-3.5 w-3.5" />
              </button>
            </GateLink>
          </div>
        </div>
      </header>

      <main>
        {/* ─── HERO ─── */}
        <section className="max-w-[1200px] mx-auto px-5 md:px-9">
          <div className="grid grid-cols-1 lg:grid-cols-[1fr_1.1fr] gap-10 lg:gap-10 py-8 md:py-8 lg:items-center lg:min-h-[520px]">
            {/* Left: Copy */}
            <motion.div animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, delay: 0.1 }}>
              <p className="text-[13px] font-medium text-amber-400">
                CLAT 2027 beta
              </p>
              <h1 className="text-[46px] md:text-[56px] lg:text-[76px] font-light tracking-tight leading-[0.98] mt-4 md:mt-5" style={clash}>
                CLAT practice<br />that <span className="text-amber-400">examines</span><br />your reasoning.
              </h1>
              <p className="text-[14.5px] md:text-[17px] leading-relaxed text-white/65 max-w-[380px] mt-4 md:mt-5" style={serifFont}>
                Not quizzes you. Not grades you. <em>Examines</em> you - the way a professor would, live, by voice.
              </p>
              <div className="flex items-center gap-2.5 mt-6 md:mt-7">
                <GateLink href="/clat/pre-exam">
                  <button className="bg-amber-500 text-[#0A0A0A] px-5 md:px-[22px] py-3.5 rounded-full text-[14px] font-semibold inline-flex items-center gap-1.5 hover:bg-amber-400 transition-colors">
                    <LiveOnly>Take Your First Exam</LiveOnly><PausedOnly>Ask for access</PausedOnly> <ArrowRight className="h-3.5 w-3.5" />
                  </button>
                </GateLink>
                <span className="text-[12px] text-white/40">
                  <LiveOnly>Sign in with Google or email</LiveOnly>
                  <PausedOnly>The app is switched off for now</PausedOnly>
                </span>
              </div>
            </motion.div>

            {/* Right: Live Demo */}
            <motion.div animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.7, delay: 0.3 }}>
              <HeroMedia
                product="clat"
                fallback={<>
                  <div className="hidden lg:block"><LiveExamDemo /></div>
                  <div className="lg:hidden"><LiveExamDemo compact /></div>
                </>}
              />
            </motion.div>
          </div>
        </section>

        {/* ─── STARTUP PROGRAMS (not investors) ─── */}
        <section className="max-w-[1200px] mx-auto px-5 md:px-9 pb-5 md:pb-5">
          <motion.div className="flex flex-col md:flex-row items-center justify-center gap-3.5 md:gap-0" whileInView={{ opacity: 1 }} viewport={{ once: true }} transition={{ duration: 0.6 }}>
            <span className="text-[9px] md:text-[10px] font-semibold tracking-[0.18em] uppercase text-white/50 md:mr-6">Part of the startup programs of</span>
            <div className="flex items-center gap-4 md:gap-0">
              {[
                { n: "Deepgram", color: "#ffffff", d: "M11.203 24H1.517a.364.364 0 0 1-.258-.62l6.239-6.275a.366.366 0 0 1 .259-.108h3.52c2.723 0 5.025-2.127 5.107-4.845a5.004 5.004 0 0 0-4.999-5.148H7.613v4.646c0 .2-.164.364-.365.364H.968a.365.365 0 0 1-.363-.364V.364C.605.164.768 0 .969 0h10.416c6.684 0 12.111 5.485 12.01 12.187C23.293 18.77 17.794 24 11.202 24z" },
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
        <section id="features" className="border-t border-white/[0.08]">
          <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-14 md:py-14">
            <motion.div className="flex flex-col md:flex-row md:justify-between md:items-end mb-8" whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ duration: 0.5 }}>
              <h2 className="text-[28px] md:text-[40px] font-light tracking-tight leading-tight max-w-[420px]" style={clash}>
                Two things VOXAM does today. One I&apos;m building.
              </h2>
              <span className="text-[11px] text-white/35 mt-2 md:mt-0" style={monoFont}>§ 01-03</span>
            </motion.div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-3.5">
              {[
                { n: "01", t: "Voice examination", d: "Speak your reasoning. The AI checks if you actually understood." },
                { n: "02", t: "Follow-up probes", d: "Facts get twisted. \"What if she lied about her age?\" Tests the principle, not the memory." },
                { n: "03", t: "Cross-session memory", d: "Remembering where your reasoning broke last time, and re-examining it before it slips. I'm working on it.", wip: true },
              ].map((item, i) => (
                <motion.div key={item.n} className="border border-white/[0.08] rounded-md p-6 md:p-7 md:h-[280px] flex flex-col justify-between"
                  whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ duration: 0.4, delay: i * 0.1 }}>
                  <div>
                    <div className="flex items-start justify-between gap-3">
                      <div className="text-[44px] font-medium text-amber-500/70 leading-none" style={monoFont}>{item.n}</div>
                      {item.wip && (
                        <span className="text-[9.5px] tracking-[0.14em] uppercase text-amber-300 border border-amber-300/40 rounded px-2 py-1" style={monoFont}>
                          In progress
                        </span>
                      )}
                    </div>
                    <h3 className="text-[22px] font-medium tracking-tight mt-5 mb-2.5" style={clash}>{item.t}</h3>
                    <p className="text-[14px] leading-relaxed text-white/60" style={serifFont}>{item.d}</p>
                  </div>
                </motion.div>
              ))}
            </div>
          </div>
        </section>

        {/* ─── HOW THE EXAMINATION WORKS ─── */}
        <section id="how-it-works" className="border-t border-white/[0.08] bg-amber-500/[0.025]">
          <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-16 md:py-16">
            <motion.div className="flex flex-col md:flex-row md:justify-between md:items-end mb-9" whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ duration: 0.5 }}>
              <div>
                <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-400">see how it works</div>
                <h2 className="text-[30px] md:text-[40px] font-light tracking-tight leading-tight mt-2.5 max-w-[540px]" style={clash}>
                  Your AI Agent Examiner, <span className="text-amber-400">Live</span>.
                </h2>
                <p className="text-[15px] text-white/55 mt-3 max-w-[540px]" style={serifFont}>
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
                <motion.div key={s.n} className="bg-[#0A0A0A] p-6 flex flex-col gap-3.5 min-h-[240px]" whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ duration: 0.4, delay: i * 0.1 }}>
                  <div className="w-8 h-8 rounded-full bg-amber-500 text-[#0A0A0A] font-semibold text-[14px] flex items-center justify-center" style={clash}>{s.n}</div>
                  <h3 className="text-[18px] font-medium tracking-tight leading-tight" style={clash}>{s.t}</h3>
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
                  <div className="w-[26px] h-[26px] rounded-full bg-amber-500 text-[#0A0A0A] font-semibold text-[12px] flex items-center justify-center shrink-0 mt-0.5">{s.n}</div>
                  <div>
                    <div className="text-[14px] font-semibold mb-1" style={clash}>{s.t}</div>
                    <p className="text-[12.5px] leading-relaxed text-white/60" style={serifFont}>{s.d}</p>
                  </div>
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* ─── DAILY GK SCRAPER AGENT ─── */}
        <section id="gk" className="border-t border-white/[0.08]">
          <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-16 md:py-[72px]">
            <div className="grid grid-cols-1 lg:grid-cols-[1fr_1.1fr] gap-10 lg:gap-14 items-center">
              {/* Left: Copy */}
              <motion.div whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true }} transition={{ duration: 0.5 }}>
                <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-400">the daily gk agent</div>
                <h2 className="text-[32px] md:text-[44px] font-light tracking-tight leading-[1.02] mt-2.5" style={clash}>
                  Current affairs, <span className="text-amber-400">rebuilt every morning</span>.
                </h2>
                <p className="text-[15px] leading-relaxed text-white/65 mt-5 max-w-[480px]" style={serifFont}>
                  The current-affairs section of CLAT moves every day, so a scraper agent rebuilds the GK feed every morning at 4:00 AM IST. It reads 14 news feeds (LiveLaw, Bar &amp; Bench, The Hindu, The Indian Express, PIB and others), picks the stories most likely to matter for CLAT, and writes each one up as a short nugget with practice MCQs.
                </p>
                <p className="text-[15px] leading-relaxed text-white/65 mt-3.5 max-w-[480px]" style={serifFont}>
                  A quality gate drops paywall residue, partisan or hyperlocal stories and anything unsuitable for 16 and 17 year olds. When a story continues over several days, the new nugget is linked to the earlier ones, so you can follow it as it develops.
                </p>
                <div className="flex gap-7 mt-8">
                  {[
                    { k: "14", v: "news feeds read" },
                    { k: "~10", v: "nuggets a day" },
                    { k: "04:00", v: "IST, every day" },
                  ].map(x => (
                    <div key={x.v}>
                      <div className="text-[24px] font-semibold text-amber-400 leading-none tracking-tight" style={clash}>{x.k}</div>
                      <div className="text-[11px] text-white/45 mt-1.5 tracking-[0.02em]">{x.v}</div>
                    </div>
                  ))}
                </div>
                <LiveOnly>
                  <Link href="/clat/daily" className="inline-flex items-center gap-1.5 mt-8 text-[13px] font-medium text-amber-400 hover:text-amber-300 transition-colors">
                    Open the Daily GK feed <ArrowRight className="h-3.5 w-3.5" />
                  </Link>
                </LiveOnly>
                <PausedOnly>
                  <p className="text-[13px] text-white/50 mt-8 max-w-[480px]">The scraper is switched off while the app is paused, so the feed is not updating.</p>
                </PausedOnly>
              </motion.div>

              {/* Right: what happens each morning, in students' words (the agent's internal steps are in the
                  technical docs, not on the landing page) */}
              <motion.div whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true }} transition={{ duration: 0.6, delay: 0.15 }}>
                <div className="border border-white/[0.14] rounded-[10px] bg-[#0F0F0F] overflow-hidden shadow-[0_30px_80px_-30px_rgba(232,197,71,0.15)]">
                  <div className="h-8 border-b border-white/[0.08] flex items-center px-3.5 gap-2.5 text-[10px] text-white/40" style={monoFont}>
                    <Newspaper className="h-3 w-3 text-amber-400" />
                    <span>every morning</span>
                    <span className="ml-auto text-amber-400">ready by 04:00 IST</span>
                  </div>
                  <ol>
                    {[
                      ["Reads the day's news", "14 trusted sources, from LiveLaw and Bar & Bench to PIB"],
                      ["Keeps what CLAT asks about", "legal, constitutional, national and international stories"],
                      ["Reads each story in full", "not just the headline"],
                      ["Adds one static GK topic", "a fact from the syllabus, every day"],
                      ["Writes short notes with practice questions", "about 10 a day, each a few minutes to read"],
                      ["Checks every note", "no paywalled, one-sided, local-only or unsuitable stories"],
                      ["Connects running stories", "follow a story as it develops over several days"],
                    ].map(([title, what], i) => (
                      <li key={title} className={`grid grid-cols-[28px_1fr] gap-x-3 gap-y-0.5 px-4 py-2.5 ${i > 0 ? "border-t border-dashed border-white/[0.08]" : ""}`}>
                        <span className="text-[10.5px] text-amber-500/70 pt-px" style={monoFont}>{String(i + 1).padStart(2, "0")}</span>
                        <span className="text-[13px] text-white/90 font-medium">{title}</span>
                        <span className="col-start-2 text-[12px] text-white/55 leading-snug" style={serifFont}>{what}</span>
                      </li>
                    ))}
                  </ol>
                </div>
              </motion.div>
            </div>
          </div>
        </section>

        {/* ─── KNOWLEDGE GRAPH (in progress) ─── */}
        <section className="border-t border-white/[0.08]">
          <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-16 md:py-[72px]">
            <div className="grid grid-cols-1 lg:grid-cols-[1fr_1.15fr] gap-10 lg:gap-14 items-center">
              {/* Left: Copy */}
              <motion.div whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true }} transition={{ duration: 0.5 }}>
                <div className="flex items-center gap-3">
                  <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-400">the memory</div>
                  <span className="text-[9.5px] tracking-[0.14em] uppercase text-amber-300 border border-amber-300/40 rounded px-2 py-0.5" style={monoFont}>
                    In progress
                  </span>
                </div>
                <h2 className="text-[32px] md:text-[44px] font-light tracking-tight leading-[1.02] mt-2.5" style={clash}>
                  A <span className="text-amber-400">knowledge graph</span> of <em className="font-normal" style={serifFont}>your</em> reasoning.
                </h2>
                <p className="text-[15px] leading-relaxed text-white/65 mt-5 max-w-[460px]" style={serifFont}>
                  <span className="text-white font-medium">I&apos;m working on it.</span> The goal: after every session, VOXAM updates a map of <strong className="text-white font-medium">what you know</strong>, <strong className="text-white font-medium">what you half-know</strong>, and <strong className="text-white font-medium">where your reasoning slipped</strong>. Not a score. A graph, with concepts linked to the cases, principles and past mistakes that anchor them.
                </p>
                <p className="text-[15px] leading-relaxed text-white/65 mt-3.5 max-w-[460px]" style={serifFont}>
                  The examiner will read this graph before every new exam, revisit weak edges first, and re-examine a concept just before it is likely to slip. <span className="text-amber-400 italic">The graph on the right is a mock-up of where this is going, not live data.</span>
                </p>
              </motion.div>

              {/* Right: Graph */}
              <motion.div whileInView={{ opacity: 1, x: 0 }} viewport={{ once: true }} transition={{ duration: 0.6, delay: 0.15 }}>
                <KnowledgeGraphViz />
              </motion.div>
            </div>
          </div>
        </section>

        {/* ─── WHY VOXAM (comparison) ─── */}
        <section className="border-t border-white/[0.08]">
          <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-14 md:py-14">
            <motion.div whileInView={{ opacity: 1, y: 0 }} viewport={{ once: true }} transition={{ duration: 0.5 }}>
              <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-400 mb-2.5">the problem</div>
              <h2 className="text-[28px] md:text-[40px] font-light tracking-tight leading-tight mb-4" style={clash}>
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

        {/* ─── FAQ ─── */}
        <section className="border-t border-white/[0.08]">
          <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-14 md:py-14">
            <div className="max-w-[720px] mx-auto">
              <div className="text-[10.5px] font-semibold tracking-[0.18em] uppercase text-amber-400">questions aspirants ask</div>
              <h2 className="text-[24px] md:text-[32px] font-light tracking-tight mt-2.5 mb-5" style={clash}>FAQ</h2>
              {[
                ["Does it work in Indian English accents?", "Yes. The speech-to-text handles Indian English regional accents well. We don't grade your pronunciation - only your reasoning."],
                ["What if I fumble mid-sentence?", "The AI waits. You can pause, restart, or say \"let me re-try.\" It's an examiner, not a stenographer."],
                ["Is this CLAT-aligned or NLSAT?", "Built for CLAT 2026 and 2027 syllabi - passage-based reasoning across all 5 sections."],
                ["Can my parents see progress?", "Not yet. A weekly progress digest for parents is planned; today you can share your results page."],
                ["Offline?", "Not yet. VOXAM needs a live connection for voice."],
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
        <section className="border-t border-white/[0.08]">
          <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-16 md:py-20 text-center">
            <motion.div whileInView={{ opacity: 1, scale: 1 }} viewport={{ once: true }} transition={{ duration: 0.6 }}>
              <h2 className="text-[32px] md:text-[48px] font-light tracking-tight leading-tight" style={clash}>
                Sit your first<br />examination.
              </h2>
              <p className="text-[14px] text-white/60 mt-3" style={serifFont}>
                One passage. Three questions. One probe.
              </p>
              <GateLink href="/clat/pre-exam">
                <button className="bg-amber-500 text-[#0A0A0A] px-6 py-4 rounded-full text-[14px] font-semibold inline-flex items-center gap-1.5 hover:bg-amber-400 transition-colors mt-6">
                  <LiveOnly>Take your first exam</LiveOnly><PausedOnly>Ask for access</PausedOnly> <ArrowRight className="h-3.5 w-3.5" />
                </button>
              </GateLink>
              <p className="text-[10.5px] text-white/40 mt-3">
                <LiveOnly>
                  Sign in with Google or email to start ·{" "}
                  <Link href={LOGIN_HREF} className="underline hover:text-white transition-colors">Log in</Link>
                </LiveOnly>
                <PausedOnly>The app is switched off for now. Email to have it switched on.</PausedOnly>
              </p>
            </motion.div>
          </div>
        </section>
      </main>

      {/* ─── FOOTER ─── */}
      <footer className="border-t border-white/[0.08] bg-[#070707]">
        <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-10 md:py-16">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-8 mb-10">
            <div className="col-span-2 md:col-span-1">
              <Link href="/clat" className="block mb-3.5 text-lg font-black tracking-[0.15em] text-white" aria-label="VOXAM">VO<span className="text-[#E8C547]">X</span>AM</Link>
              <p className="text-[13px] text-white/40 leading-relaxed">
                CLAT practice you answer out loud, marked on your reasoning
              </p>
            </div>
            {[
              { h: "Product", items: [{ l: "Features", href: "#features" }, { l: "How it Works", href: "#how-it-works" }, { l: "Daily GK", href: "#gk" }, ...(paused ? [] : [{ l: "Log in", href: LOGIN_HREF }])] },
              { h: "Exam Prep", items: [{ l: "CLAT Prep", href: "/clat", amber: true }, { l: "Blog", href: "/blog" }] },
              { h: "Contact", items: [{ l: "vasanthan@voxam.in", href: "mailto:vasanthan@voxam.in" }] },
            ].map(col => (
              <div key={col.h}>
                <h3 className="text-[9.5px] text-amber-400 tracking-[0.16em] uppercase font-medium mb-3">{col.h}</h3>
                <ul className="space-y-2.5">
                  {col.items.map(item => (
                    <li key={item.l}>
                      {/* In-page anchors as <a> so they scroll smoothly; page links stay Next links. */}
                      {item.href.startsWith("#") ? (
                        <a href={item.href} className="text-[12px] text-white/55 hover:text-white transition-colors">{item.l}</a>
                      ) : (
                        <Link href={item.href} className={`text-[12px] ${(item as { amber?: boolean }).amber ? "text-amber-400 hover:text-amber-300" : "text-white/55 hover:text-white"} transition-colors`}>
                          {item.l}
                        </Link>
                      )}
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
            <p style={serifFont}>Chennai, India</p>
            <p>&copy; {new Date().getFullYear()} VOXAM. All rights reserved.</p>
          </div>
        </div>
      </footer>
    </div>
  )
}
