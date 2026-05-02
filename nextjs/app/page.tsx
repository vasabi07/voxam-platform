"use client"

// Track Q — Dark Engineering homepage for voxam.in (parent brand)
// "The system that remembers." Calm, technical, engineering trust.

import { Fragment, useEffect, useRef, useState } from "react"
import Link from "next/link"
import { motion, useInView } from "motion/react"
import { Inter, IBM_Plex_Mono, Source_Serif_4 } from "next/font/google"

const inter = Inter({
  subsets: ["latin"],
  weight: ["400", "500", "600", "700"],
  variable: "--font-inter-q",
  display: "swap",
})
const mono = IBM_Plex_Mono({
  subsets: ["latin"],
  weight: ["400", "500", "600"],
  variable: "--font-mono-q",
  display: "swap",
})
const serif = Source_Serif_4({
  subsets: ["latin"],
  weight: ["400", "500"],
  style: ["normal", "italic"],
  variable: "--font-serif-q",
  display: "swap",
})

// Color tokens — mirror the design exactly so desktop/mobile share palette.
const c = {
  bg: "#0b0c0e",
  bgRaised: "#121317",
  bgPanel: "#16181d",
  bgTicker: "#0d0e11",
  bgTag: "#0a1820",
  borderTag: "#1a3340",
  fg: "#e8e6df",
  fgDim: "#9b9a93",
  fgFaint: "#5a5a55",
  line: "#22242a",
  accent: "#7dd3fc",
  warn: "#f97316",
  warnSoft: "#fbbf24",
  ok: "#34d399",
}

// Font tokens
const fSans = "var(--font-inter-q), -apple-system, system-ui, sans-serif"
const fMono = "var(--font-mono-q), ui-monospace, monospace"
const fSerif = "var(--font-serif-q), Georgia, serif"

// ─────────────────────────────────────────────────────────────────────────────
// NAV
// ─────────────────────────────────────────────────────────────────────────────
function Nav() {
  return (
    <div
      className="flex items-center justify-between border-b px-5 md:px-12 py-4 md:py-5"
      style={{ borderColor: c.line, fontFamily: fMono }}
    >
      <div className="flex items-center gap-7">
        <Link
          href="/"
          className="font-bold text-base md:text-lg tracking-tight"
          style={{ fontFamily: fSans, color: c.fg, letterSpacing: "-0.01em" }}
        >
          voxam
        </Link>
      </div>

      {/* Desktop nav */}
      <div className="hidden md:flex items-center gap-7 text-xs" style={{ color: c.fgDim }}>
        <a href="#subjects" className="hover:text-white transition-colors">/subjects</a>
        <a href="#method" className="hover:text-white transition-colors">/method</a>
        <a href="#pricing" className="hover:text-white transition-colors">/pricing</a>
        <Link href="/blog" className="hover:text-white transition-colors">/docs</Link>
        <Link
          href="/clat/pre-exam"
          className="font-semibold text-xs"
          style={{
            padding: "8px 14px",
            background: c.accent,
            color: c.bg,
            fontFamily: fSans,
          }}
        >
          $ start_exam
        </Link>
      </div>

      {/* Mobile nav: just menu hint + start button */}
      <div className="flex md:hidden items-center gap-3">
        <Link
          href="/clat/pre-exam"
          className="font-semibold text-xs"
          style={{
            padding: "7px 12px",
            background: c.accent,
            color: c.bg,
            fontFamily: fSans,
          }}
        >
          $ start
        </Link>
      </div>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// STATUS BAR (live ticker under nav)
// ─────────────────────────────────────────────────────────────────────────────
function StatusBar() {
  return (
    <div
      className="border-b px-5 md:px-12 py-2 flex items-center gap-5 md:gap-8 overflow-x-hidden whitespace-nowrap"
      style={{
        borderColor: c.line,
        fontFamily: fMono,
        fontSize: 11,
        color: c.fgDim,
        background: c.bgTicker,
      }}
    >
      <span className="flex items-center gap-2">
        <span
          className="inline-block"
          style={{
            width: 6,
            height: 6,
            borderRadius: "50%",
            background: c.ok,
            boxShadow: `0 0 8px ${c.ok}`,
          }}
        />
        <span style={{ color: c.fg }}>system.online</span>
      </span>
      <span>latency · ~1s</span>
      <span className="hidden md:inline">voice + text</span>
      <span className="ml-auto" style={{ color: c.accent }}>► live transcript stream</span>
    </div>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// HERO
// ─────────────────────────────────────────────────────────────────────────────
function Hero() {
  return (
    <section
      className="relative overflow-hidden border-b px-5 md:px-12 py-12 md:py-24"
      style={{ borderColor: c.line }}
    >
      <div
        className="absolute inset-0 pointer-events-none opacity-40"
        style={{
          backgroundImage: `radial-gradient(${c.line} 1px, transparent 1px)`,
          backgroundSize: "32px 32px",
        }}
      />

      <div className="relative grid grid-cols-1 lg:grid-cols-[1.3fr_1fr] gap-10 lg:gap-16 items-start">
        {/* Left: thesis */}
        <div>
          <div
            className="uppercase mb-5 md:mb-7"
            style={{
              fontFamily: fMono,
              fontSize: 11,
              color: c.accent,
              letterSpacing: "0.14em",
            }}
          >
            {`// problem statement`}
          </div>

          <h1
            className="text-[44px] md:text-[72px] lg:text-[96px]"
            style={{
              fontFamily: fSans,
              fontWeight: 600,
              lineHeight: 0.96,
              letterSpacing: "-0.04em",
              color: c.fg,
              margin: 0,
            }}
          >
            MCQs measure
            <br />
            <span
              style={{
                color: c.fgFaint,
                textDecoration: "line-through",
                textDecorationColor: c.warn,
                textDecorationThickness: 4,
              }}
            >
              recognition.
            </span>
            <br />
            We measure
            <br />
            <span style={{ color: c.accent }}>understanding.</span>
          </h1>

          <p
            className="text-[14px] md:text-[18px]"
            style={{
              fontFamily: fSans,
              lineHeight: 1.55,
              color: c.fgDim,
              margin: "24px 0 24px",
              maxWidth: 580,
            }}
          >
            Voxam is an AI examiner that listens to you explain concepts aloud,
            probes your reasoning, and remembers what you struggle with — across
            every session, in your language.
          </p>

          <div className="flex flex-col md:flex-row gap-2 md:gap-3 mb-8 md:mb-10 md:items-center">
            <Link
              href="/clat/pre-exam"
              className="text-[13px] text-center md:text-left"
              style={{
                padding: "14px 22px",
                background: c.accent,
                color: c.bg,
                fontFamily: fMono,
                fontWeight: 600,
                letterSpacing: "0.02em",
              }}
            >
              $ start_examination
            </Link>
            <a
              href="#method"
              className="text-[13px] text-center md:text-left"
              style={{
                padding: "14px 22px",
                border: `1px solid ${c.line}`,
                color: c.fg,
                fontFamily: fMono,
              }}
            >
              $ how_it_works
            </a>
          </div>

          {/* Stat strip — separate mobile (2x2) and desktop (4-col) for clean alignment */}
          <HeroStats />
        </div>

        {/* Right: live transcript card */}
        <div
          className="mt-2 lg:mt-0"
          style={{ background: c.bgPanel, border: `1px solid ${c.line}` }}
        >
          <div
            className="flex justify-between items-center"
            style={{
              padding: "12px 16px",
              borderBottom: `1px solid ${c.line}`,
              fontFamily: fMono,
              fontSize: 11,
              color: c.fgDim,
            }}
          >
            <div className="flex gap-1.5">
              <span style={{ width: 9, height: 9, borderRadius: "50%", background: "#3a3a3a" }} />
              <span style={{ width: 9, height: 9, borderRadius: "50%", background: "#3a3a3a" }} />
              <span style={{ width: 9, height: 9, borderRadius: "50%", background: "#3a3a3a" }} />
            </div>
            <span>~/exam/econ-204/live</span>
            <span className="flex items-center gap-1.5">
              <span
                style={{
                  width: 6,
                  height: 6,
                  borderRadius: "50%",
                  background: c.warn,
                  animation: "qPulse 1.4s infinite",
                }}
              />
              REC 14:22
            </span>
          </div>

          <div style={{ padding: 20, fontFamily: fMono, fontSize: 13, lineHeight: 1.65, color: c.fg }}>
            <div style={{ color: c.fgFaint, fontSize: 11, letterSpacing: "0.1em" }}>
              $ session start --topic &quot;price ceilings&quot; --lang en
            </div>
            <div style={{ color: c.ok, marginTop: 4, fontSize: 11 }}>
              ✓ knowledge_graph loaded · 47 concepts · 3 prerequisites flagged
            </div>

            <div
              style={{
                marginTop: 20,
                paddingLeft: 12,
                borderLeft: `2px solid ${c.accent}`,
              }}
            >
              <div
                style={{
                  fontSize: 10,
                  color: c.accent,
                  letterSpacing: "0.12em",
                  marginBottom: 6,
                }}
              >
                EXAMINER · Q3
              </div>
              <div
                style={{
                  color: c.fg,
                  fontFamily: fSerif,
                  fontSize: 16,
                  lineHeight: 1.45,
                }}
              >
                Walk me through why a price ceiling below equilibrium causes a
                shortage. Don&apos;t just state the law — give me the mechanism.
              </div>
            </div>

            <div
              style={{
                marginTop: 20,
                paddingLeft: 12,
                borderLeft: `2px solid ${c.warn}`,
              }}
            >
              <div
                className="flex justify-between"
                style={{
                  fontSize: 10,
                  color: c.warn,
                  letterSpacing: "0.12em",
                  marginBottom: 6,
                }}
              >
                <span>YOU · transcribing</span>
                <span style={{ color: c.fgFaint }}>00:18 / —</span>
              </div>
              <div
                style={{
                  color: c.fgDim,
                  fontStyle: "italic",
                  fontFamily: fSerif,
                  fontSize: 15,
                  lineHeight: 1.45,
                }}
              >
                &quot;Right, so if the ceiling is below equilibrium, suppliers won&apos;t
                make as much because the price they get is lower than… than what
                they&apos;d want, and demand is higher because—&quot;
              </div>
              <div
                className="flex items-center gap-0.5"
                style={{ marginTop: 14, height: 28 }}
              >
                {[6, 14, 22, 10, 18, 26, 14, 20, 8, 16, 24, 12, 18, 22, 10, 14, 20, 26, 18, 12, 8, 16, 22, 10, 6, 14, 18].map(
                  (h, i) => (
                    <div
                      key={i}
                      style={{
                        width: 2,
                        height: h,
                        background: c.accent,
                        opacity: 0.4 + (i % 4) * 0.15,
                      }}
                    />
                  ),
                )}
              </div>
            </div>

            <div
              className="flex justify-between items-center"
              style={{
                marginTop: 20,
                paddingTop: 14,
                borderTop: `1px solid ${c.line}`,
                fontSize: 11,
                color: c.fgFaint,
              }}
            >
              <span>next_probe = &quot;what happens to total surplus?&quot;</span>
              <span style={{ color: c.accent }}>queued ▸</span>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// LIVE DEMO — animated sequence of an actual exam (Track Q themed)
// ─────────────────────────────────────────────────────────────────────────────
function LiveDemo() {
  const ref = useRef<HTMLDivElement>(null)
  const inView = useInView(ref, { once: true, amount: 0.3 })
  const [step, setStep] = useState(0)
  // 0=idle, 1=passage, 2=question, 3=options, 4=student answers, 5=examiner probes

  useEffect(() => {
    if (!inView) return
    const timers: ReturnType<typeof setTimeout>[] = []
    timers.push(setTimeout(() => setStep(1), 200))
    timers.push(setTimeout(() => setStep(2), 1100))
    timers.push(setTimeout(() => setStep(3), 2000))
    timers.push(setTimeout(() => setStep(4), 3400))
    timers.push(setTimeout(() => setStep(5), 5200))
    return () => timers.forEach(clearTimeout)
  }, [inView])

  const options = [
    { l: "A", t: "Sale of a bicycle he uses daily" },
    { l: "B", t: "Loan for college fees, with his guardian co-signing", picked: true },
    { l: "C", t: "Purchase of land he signed for alone" },
    { l: "D", t: "None of the above" },
  ]

  return (
    <section
      ref={ref}
      className="border-b px-5 md:px-12 py-12 md:py-24"
      style={{ borderColor: c.line }}
    >
      <SectionLabel left="// 02 — live demo" right="watch one question play out" />
      <SectionH2>The exam happens aloud.</SectionH2>

      <div
        className="max-w-[820px] mx-auto"
        style={{ background: c.bgPanel, border: `1px solid ${c.line}` }}
      >
        {/* Window chrome */}
        <div
          className="flex items-center justify-between"
          style={{
            padding: "12px 16px",
            borderBottom: `1px solid ${c.line}`,
            fontFamily: fMono,
            fontSize: 11,
            color: c.fgDim,
          }}
        >
          <div className="flex gap-1.5">
            <span style={{ width: 9, height: 9, borderRadius: "50%", background: "#3a3a3a" }} />
            <span style={{ width: 9, height: 9, borderRadius: "50%", background: "#3a3a3a" }} />
            <span style={{ width: 9, height: 9, borderRadius: "50%", background: "#3a3a3a" }} />
          </div>
          <span className="hidden sm:inline">voxam · clat · legal reasoning · q3 of 10</span>
          <span className="sm:hidden">q3 of 10</span>
          <span className="flex items-center gap-1.5">
            <span
              style={{
                width: 6,
                height: 6,
                borderRadius: "50%",
                background: c.warn,
                animation: step >= 4 ? "qPulse 1.4s infinite" : "none",
              }}
            />
            12:34
          </span>
        </div>

        {/* Body */}
        <div className="p-5 md:p-7 space-y-5 md:space-y-6">
          {/* Passage */}
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: step >= 1 ? 1 : 0, y: step >= 1 ? 0 : 8 }}
            transition={{ duration: 0.4 }}
          >
            <div
              className="uppercase mb-2"
              style={{
                fontFamily: fMono,
                fontSize: 10,
                color: c.fgFaint,
                letterSpacing: "0.14em",
              }}
            >
              passage · contract act s.11
            </div>
            <p
              style={{
                fontFamily: fSerif,
                fontSize: 15,
                lineHeight: 1.6,
                color: c.fg,
                margin: 0,
              }}
            >
              A minor cannot contract. An agreement with a person who is not of the age of majority is{" "}
              <span style={{ fontStyle: "italic", color: c.fgDim }}>void ab initio</span>, per the principle
              laid down in <span style={{ fontWeight: 600 }}>Mohori Bibee v. Dharmodas Ghose</span>...
            </p>
          </motion.div>

          {/* Question */}
          <motion.div
            initial={{ opacity: 0, y: 8 }}
            animate={{ opacity: step >= 2 ? 1 : 0, y: step >= 2 ? 0 : 8 }}
            transition={{ duration: 0.4 }}
            style={{ borderTop: `1px solid ${c.line}`, paddingTop: 16 }}
          >
            <p
              style={{
                fontFamily: fSans,
                fontSize: 15,
                lineHeight: 1.55,
                color: c.fg,
                margin: 0,
              }}
            >
              Which of the following contracts is enforceable against Ramesh, aged 17?
            </p>
          </motion.div>

          {/* Options */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: step >= 3 ? 1 : 0 }}
            transition={{ duration: 0.4 }}
            className="space-y-2"
          >
            {options.map((opt) => {
              const showPicked = step >= 4 && opt.picked
              return (
                <div
                  key={opt.l}
                  className="flex items-center gap-3 transition-colors"
                  style={{
                    padding: "12px 14px",
                    border: `1px solid ${showPicked ? c.accent : c.line}`,
                    background: showPicked ? "#0a1820" : "transparent",
                  }}
                >
                  <span
                    className="flex items-center justify-center"
                    style={{
                      width: 28,
                      height: 28,
                      border: `1px solid ${showPicked ? c.accent : c.line}`,
                      fontFamily: fMono,
                      fontSize: 11,
                      color: showPicked ? c.accent : c.fgDim,
                      flexShrink: 0,
                    }}
                  >
                    {opt.l}
                  </span>
                  <span
                    className="flex-1 text-sm"
                    style={{
                      fontFamily: fSans,
                      color: showPicked ? c.fg : c.fgDim,
                    }}
                  >
                    {opt.t}
                  </span>
                  {showPicked && (
                    <motion.span
                      initial={{ opacity: 0, x: -4 }}
                      animate={{ opacity: 1, x: 0 }}
                      transition={{ duration: 0.3 }}
                      className="uppercase whitespace-nowrap"
                      style={{
                        fontFamily: fMono,
                        fontSize: 10,
                        color: c.accent,
                        letterSpacing: "0.12em",
                      }}
                    >
                      ✓ your answer
                    </motion.span>
                  )}
                </div>
              )
            })}
          </motion.div>

          {/* Examiner probe footer */}
          <motion.div
            initial={{ opacity: 0 }}
            animate={{ opacity: step >= 5 ? 1 : 0 }}
            transition={{ duration: 0.4 }}
            className="flex items-center gap-3 flex-wrap"
            style={{
              borderTop: `1px solid ${c.line}`,
              paddingTop: 16,
            }}
          >
            <span
              className="flex items-center justify-center"
              style={{
                width: 32,
                height: 32,
                border: `1px solid ${c.line}`,
                borderRadius: "50%",
                background: c.bg,
              }}
            >
              <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke={c.fgDim} strokeWidth="2">
                <path d="M12 1a3 3 0 0 0-3 3v8a3 3 0 0 0 6 0V4a3 3 0 0 0-3-3z" />
                <path d="M19 10v2a7 7 0 0 1-14 0v-2" />
                <line x1="12" y1="19" x2="12" y2="23" />
                <line x1="8" y1="23" x2="16" y2="23" />
              </svg>
            </span>
            <div className="flex items-center gap-1 flex-1 min-w-0" style={{ height: 22 }}>
              {[6, 12, 18, 9, 14, 20, 12, 16, 7, 13, 18, 10, 14, 18, 8, 12, 16, 20, 14, 10, 7, 12, 18, 9].map(
                (h, i) => (
                  <div
                    key={i}
                    style={{
                      width: 1.5,
                      height: h,
                      background: c.accent,
                      opacity: 0.4 + (i % 4) * 0.15,
                    }}
                  />
                ),
              )}
            </div>
            <span
              className="uppercase whitespace-nowrap"
              style={{
                fontFamily: fMono,
                fontSize: 10,
                color: c.warn,
                letterSpacing: "0.14em",
                padding: "5px 9px",
                border: `1px solid ${c.warn}40`,
                background: "#1a0f08",
              }}
            >
              examiner probing
            </span>
          </motion.div>
        </div>
      </div>
    </section>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// PROBLEM CARDS
// ─────────────────────────────────────────────────────────────────────────────
function Problem() {
  const cards = [
    {
      n: "F-01",
      t: "Recognition ≠ recall",
      q: "You picked from four. You never produced.",
      a: "Voxam asks you to say the answer, in your own words.",
    },
    {
      n: "F-02",
      t: "Memory ≠ understanding",
      q: "You repeated the formula, not the reasoning.",
      a: "Voxam follows up. Why does it work? When does it fail?",
    },
    {
      n: "F-03",
      t: "A score ≠ a profile",
      q: "You got 78% — and then the test forgot you.",
      a: "Voxam tracks every concept. Forgetting curves. Gaps. Decay.",
    },
  ]
  return (
    <section
      className="border-b px-5 md:px-12 py-12 md:py-24"
      style={{ borderColor: c.line }}
    >
      <SectionLabel left="// 03 — what every test misses" right="3 failures" />
      <SectionH2>The exam was solved 100 years ago. Then nothing changed.</SectionH2>

      <div className="grid grid-cols-1 md:grid-cols-3 gap-3 md:gap-4">
        {cards.map((card, i) => (
          <motion.div
            key={i}
            initial={{ opacity: 0, y: 20 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, margin: "-50px" }}
            transition={{ duration: 0.4, delay: i * 0.05 }}
            style={{
              background: c.bgPanel,
              border: `1px solid ${c.line}`,
              padding: "24px 22px md:28px md:24px",
            }}
            className="p-6 md:p-7"
          >
            <div className="flex justify-between mb-4 md:mb-5">
              <span style={{ fontFamily: fMono, fontSize: 11, color: c.warn, letterSpacing: "0.1em" }}>
                {card.n}
              </span>
              <span style={{ fontFamily: fMono, fontSize: 11, color: c.fgFaint }}>↓</span>
            </div>
            <div
              className="text-[18px] md:text-[22px]"
              style={{
                fontFamily: fSans,
                fontWeight: 600,
                color: c.fg,
                marginBottom: 14,
                letterSpacing: "-0.01em",
              }}
            >
              {card.t}
            </div>
            <div
              style={{
                fontFamily: fSerif,
                fontStyle: "italic",
                fontSize: 13,
                color: c.fgDim,
                marginBottom: 12,
                lineHeight: 1.5,
                paddingLeft: 12,
                borderLeft: `2px solid ${c.line}`,
              }}
            >
              {card.q}
            </div>
            <div style={{ fontFamily: fSans, fontSize: 13, color: c.fg, lineHeight: 1.6 }}>
              {card.a}
            </div>
          </motion.div>
        ))}
      </div>
    </section>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// ARCHITECTURE / how it works
// ─────────────────────────────────────────────────────────────────────────────
function Architecture() {
  const steps = [
    {
      n: "01",
      t: "INGEST",
      sub: "You bring the material.",
      d: "PDFs · slides · handwritten notes. Voxam extracts every concept and builds your private knowledge graph.",
      tag: "concepts → graph",
      icon: "◰",
    },
    {
      n: "02",
      t: "EXAMINE",
      sub: "You sit the exam.",
      d: "Questions appear. You explain aloud. The examiner transcribes, evaluates, probes follow-ups, adapts in real time.",
      tag: "voice ↔ examiner",
      icon: "◊",
    },
    {
      n: "03",
      t: "CALIBRATE",
      sub: "You see exactly where you stand.",
      d: "Mastery per concept. Decay rates. Prerequisite gaps. Next session is calibrated to where understanding broke.",
      tag: "graph → curriculum",
      icon: "◉",
    },
  ]
  return (
    <section
      id="method"
      className="border-b px-5 md:px-12 py-12 md:py-24"
      style={{ borderColor: c.line, background: c.bgRaised }}
    >
      <SectionLabel left="// 04 — the loop" right="3 movements" />
      <SectionH2>Three steps. Then it gets smarter every time.</SectionH2>

      <div className="grid grid-cols-1 md:grid-cols-[1fr_40px_1fr_40px_1fr] gap-3 md:gap-0 items-stretch">
        {steps.map((s, i) => (
          <Fragment key={i}>
            <motion.div
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-50px" }}
              transition={{ duration: 0.4, delay: i * 0.08 }}
              style={{
                background: c.bgPanel,
                border: `1px solid ${c.line}`,
              }}
              className="p-6 md:p-7"
            >
              <div className="flex justify-between items-center mb-5">
                <span
                  style={{
                    fontFamily: fMono,
                    fontSize: 11,
                    color: c.accent,
                    letterSpacing: "0.14em",
                  }}
                >
                  {s.n}
                </span>
                <span style={{ fontFamily: fMono, fontSize: 22, color: c.accent }}>{s.icon}</span>
              </div>
              <div
                className="mb-2"
                style={{
                  fontFamily: fMono,
                  fontSize: 11,
                  color: c.fgFaint,
                  letterSpacing: "0.18em",
                }}
              >
                {s.t}
              </div>
              <div
                className="mb-3 text-[18px] md:text-[22px]"
                style={{
                  fontFamily: fSans,
                  fontWeight: 600,
                  color: c.fg,
                  letterSpacing: "-0.01em",
                }}
              >
                {s.sub}
              </div>
              <div
                className="mb-5"
                style={{ fontFamily: fSans, fontSize: 13, color: c.fgDim, lineHeight: 1.6 }}
              >
                {s.d}
              </div>
              <div
                className="inline-block"
                style={{
                  fontFamily: fMono,
                  fontSize: 11,
                  color: c.accent,
                  padding: "8px 10px",
                  background: c.bgTag,
                  border: `1px solid ${c.borderTag}`,
                }}
              >
                {s.tag}
              </div>
            </motion.div>
            {i < steps.length - 1 && (
              <div
                className="hidden md:flex items-center justify-center"
                style={{ fontFamily: fMono, color: c.accent, fontSize: 18 }}
              >
                →
              </div>
            )}
          </Fragment>
        ))}
      </div>
    </section>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// BACKED BY
// ─────────────────────────────────────────────────────────────────────────────
function BackedBy() {
  const partners = [
    {
      fill: c.fg,
      role: "speech",
      meta: "Nova-3 STT · sub-300ms RTT",
      svg: (
        <path d="M11.203 24H1.517a.364.364 0 0 1-.258-.62l6.239-6.275a.366.366 0 0 1 .259-.108h3.52c2.723 0 5.025-2.127 5.107-4.845a5.004 5.004 0 0 0-4.999-5.148H7.613v4.646c0 .2-.164.364-.365.364H.968a.365.365 0 0 1-.363-.364V.364C.605.164.768 0 .969 0h10.416c6.684 0 12.111 5.485 12.01 12.187C23.293 18.77 17.794 24 11.202 24z" />
      ),
      name: "Deepgram",
    },
    {
      fill: "#FF4438",
      role: "memory",
      meta: "session state · streaming",
      svg: (
        <path d="M22.71 13.145c-1.66 2.092-3.452 4.483-7.038 4.483-3.203 0-4.397-2.825-4.48-5.12.701 1.484 2.073 2.685 4.214 2.63 4.117-.133 6.94-3.852 6.94-7.239 0-4.05-3.022-6.972-8.268-6.972-3.752 0-8.4 1.428-11.455 3.685C2.59 6.937 3.885 9.958 4.35 9.626c2.648-1.904 4.748-3.13 6.784-3.744C8.12 9.244.886 17.05 0 18.425c.1 1.261 1.66 4.648 2.424 4.648.232 0 .431-.133.664-.365a100.49 100.49 0 0 0 5.54-6.765c.222 3.104 1.748 6.898 6.014 6.898 3.819 0 7.604-2.756 9.33-8.965.2-.764-.73-1.361-1.261-.73zm-4.349-5.013c0 1.959-1.926 2.922-3.685 2.922-.941 0-1.664-.247-2.235-.568 1.051-1.592 2.092-3.225 3.21-4.973 1.972.334 2.71 1.43 2.71 2.619z" />
      ),
      name: "Redis",
    },
    {
      fill: "#4581C3",
      role: "graph",
      meta: "concept dependencies",
      svg: (
        <path d="M9.629 13.227c-.593 0-1.139.2-1.58.533l-2.892-1.976a2.61 2.61 0 0 0 .101-.711 2.633 2.633 0 0 0-2.629-2.629A2.632 2.632 0 0 0 0 11.073a2.632 2.632 0 0 0 2.629 2.629c.593 0 1.139-.2 1.579-.533L7.1 15.145c-.063.226-.1.465-.1.711 0 .247.037.484.1.711l-2.892 1.976a2.608 2.608 0 0 0-1.579-.533A2.632 2.632 0 0 0 0 20.639a2.632 2.632 0 0 0 2.629 2.629 2.632 2.632 0 0 0 2.629-2.629c0-.247-.037-.485-.101-.711l2.892-1.976c.441.333.987.533 1.58.533a2.633 2.633 0 0 0 2.629-2.629c0-1.45-1.18-2.629-2.629-2.629ZM16.112.732c-4.72 0-7.888 2.748-7.888 8.082v3.802a3.525 3.525 0 0 1 3.071.008v-3.81c0-3.459 1.907-5.237 4.817-5.237s4.817 1.778 4.817 5.237v8.309H24V8.814C24 3.448 20.832.732 16.112.732Z" />
      ),
      name: "Neo4j",
    },
  ]
  return (
    <section
      className="border-b px-5 md:px-12 py-10 md:py-16"
      style={{ borderColor: c.line, background: c.bg }}
    >
      <SectionLabel left="// 05 — backed by · startup programs" right="infra partners" />

      <div className="grid grid-cols-1 md:grid-cols-3 gap-2 md:gap-4">
        {partners.map((p, i) => (
          <div
            key={i}
            className="flex items-center gap-3 md:gap-4"
            style={{
              border: `1px solid ${c.line}`,
              padding: "16px 18px",
            }}
          >
            <svg width="28" height="28" viewBox="0 0 24 24" fill={p.fill}>
              {p.svg}
            </svg>
            <div className="flex-1 min-w-0">
              <div
                className="text-[15px] md:text-[18px]"
                style={{
                  fontFamily: fSans,
                  fontWeight: 600,
                  color: c.fg,
                  letterSpacing: "-0.01em",
                }}
              >
                {p.name}
              </div>
              <div
                className="truncate"
                style={{ fontFamily: fMono, fontSize: 11, color: c.fgFaint, marginTop: 2 }}
              >
                {p.meta}
              </div>
            </div>
            <div
              className="uppercase"
              style={{
                fontFamily: fMono,
                fontSize: 10,
                color: c.accent,
                letterSpacing: "0.14em",
              }}
            >
              {p.role}
            </div>
          </div>
        ))}
      </div>
    </section>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// MASTERY
// ─────────────────────────────────────────────────────────────────────────────
function Mastery() {
  const rows = [
    { c: "demand_supply", s: "stable", d: "0.02", m: 92 },
    { c: "price_elasticity", s: "stable", d: "0.04", m: 78 },
    { c: "consumer_surplus", s: "fading", d: "0.18", m: 64, warn: true },
    { c: "price_ceilings", s: "fading", d: "0.21", m: 51, warn: true },
    { c: "deadweight_loss", s: "gap", d: "—", m: 38, danger: true },
    { c: "tax_incidence", s: "unseen", d: "—", m: 0, faint: true },
  ]
  const fns = [
    { t: "forgetting_curve()", d: "Per-concept decay — re-examined right before it slips." },
    { t: "prerequisite_trace()", d: "Stuck on Kirchhoff? Graph knows Ohm wasn't solid. Fixes the root." },
    { t: "capability_profile()", d: "Pushes harder where weak. Skims where strong. Per session." },
  ]
  return (
    <section
      className="border-b px-5 md:px-12 py-12 md:py-24"
      style={{ borderColor: c.line }}
    >
      <SectionLabel left="// 06 — the memory" right="state.persists()" />

      <div className="grid grid-cols-1 lg:grid-cols-[1fr_580px] gap-8 lg:gap-14 items-start">
        <div>
          <h2
            className="text-[28px] md:text-[48px] lg:text-[64px]"
            style={{
              fontFamily: fSans,
              fontWeight: 600,
              lineHeight: 1.0,
              letterSpacing: "-0.035em",
              color: c.fg,
              margin: "0 0 20px",
            }}
          >
            Most tests
            <br />
            forget you.
            <br />
            <span style={{ color: c.accent }}>This one doesn&apos;t.</span>
          </h2>
          <p
            className="text-[13px] md:text-[16px]"
            style={{
              fontFamily: fSans,
              lineHeight: 1.6,
              color: c.fgDim,
              margin: "0 0 28px",
              maxWidth: 480,
            }}
          >
            Voxam runs a per-student knowledge graph. Every concept you&apos;ve
            touched lives in it. Decay rates, dependencies, mastery scores — all
            updated every session.
          </p>

          <div style={{ borderTop: `1px solid ${c.line}` }}>
            {fns.map((row, i) => (
              <div
                key={i}
                className="grid grid-cols-1 md:grid-cols-[220px_1fr] gap-2 md:gap-6 py-4 md:py-5"
                style={{ borderBottom: `1px solid ${c.line}` }}
              >
                <div style={{ fontFamily: fMono, fontSize: 13, color: c.accent }}>{row.t}</div>
                <div
                  style={{
                    fontFamily: fSans,
                    fontSize: 13,
                    color: c.fg,
                    lineHeight: 1.55,
                  }}
                >
                  {row.d}
                </div>
              </div>
            ))}
          </div>
        </div>

        {/* Mastery panel */}
        <div style={{ background: c.bgPanel, border: `1px solid ${c.line}` }}>
          <div
            className="flex justify-between items-center"
            style={{
              padding: "14px 20px",
              borderBottom: `1px solid ${c.line}`,
              fontFamily: fMono,
              fontSize: 11,
              color: c.fgDim,
            }}
          >
            <span>~/student/sj-2847/graph</span>
            <span style={{ color: c.ok }}>● synced 2m ago</span>
          </div>

          <div
            className="hidden md:grid grid-cols-[1fr_90px_70px_70px]"
            style={{
              padding: "12px 20px",
              borderBottom: `1px solid ${c.line}`,
              fontFamily: fMono,
              fontSize: 10,
              color: c.fgFaint,
              letterSpacing: "0.12em",
              textTransform: "uppercase",
            }}
          >
            <span>concept</span>
            <span>state</span>
            <span style={{ textAlign: "right" }}>decay</span>
            <span style={{ textAlign: "right" }}>mastery</span>
          </div>

          {rows.map((row, i) => (
            <div
              key={i}
              className="grid grid-cols-1 md:grid-cols-[1fr_90px_70px_70px] gap-2 md:gap-3 items-center"
              style={{
                padding: "14px 20px",
                borderBottom: i < rows.length - 1 ? `1px solid ${c.line}` : "none",
              }}
            >
              <div>
                <div
                  className="flex justify-between items-baseline md:block"
                  style={{
                    fontFamily: fMono,
                    fontSize: 12,
                    color: row.faint ? c.fgFaint : c.fg,
                    marginBottom: 6,
                  }}
                >
                  <span>{row.c}</span>
                  <span className="md:hidden flex gap-2 items-baseline">
                    <span
                      style={{
                        fontSize: 9,
                        color: row.danger
                          ? c.warn
                          : row.warn
                          ? c.warnSoft
                          : row.faint
                          ? c.fgFaint
                          : c.ok,
                        letterSpacing: "0.1em",
                        textTransform: "uppercase",
                      }}
                    >
                      {row.s}
                    </span>
                    <span style={{ color: c.fg }}>{row.m}%</span>
                  </span>
                </div>
                <div
                  style={{
                    height: 2,
                    background: c.line,
                    position: "relative",
                  }}
                >
                  <div
                    style={{
                      position: "absolute",
                      left: 0,
                      top: 0,
                      height: "100%",
                      width: `${row.m}%`,
                      background: row.danger
                        ? c.warn
                        : row.warn
                        ? c.warnSoft
                        : c.accent,
                    }}
                  />
                </div>
              </div>
              <span
                className="hidden md:inline"
                style={{
                  fontFamily: fMono,
                  fontSize: 10,
                  color: row.danger
                    ? c.warn
                    : row.warn
                    ? c.warnSoft
                    : row.faint
                    ? c.fgFaint
                    : c.ok,
                  letterSpacing: "0.1em",
                  textTransform: "uppercase",
                }}
              >
                {row.s}
              </span>
              <span
                className="hidden md:inline"
                style={{ fontFamily: fMono, fontSize: 11, color: c.fgDim, textAlign: "right" }}
              >
                {row.d}
              </span>
              <span
                className="hidden md:inline"
                style={{
                  fontFamily: fMono,
                  fontSize: 12,
                  color: row.faint ? c.fgFaint : c.fg,
                  textAlign: "right",
                }}
              >
                {row.m}%
              </span>
            </div>
          ))}

          <div
            className="flex flex-col md:flex-row md:justify-between gap-1"
            style={{
              padding: "14px 20px",
              borderTop: `1px solid ${c.line}`,
              fontFamily: fMono,
              fontSize: 11,
              color: c.accent,
            }}
          >
            <span className="break-words">$ next_session.calibrate([&apos;consumer_surplus&apos;, &apos;price_ceilings&apos;, &apos;deadweight_loss&apos;])</span>
            <span className="hidden md:inline">↵</span>
          </div>
        </div>
      </div>
    </section>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// SUBJECTS
// ─────────────────────────────────────────────────────────────────────────────
function Subjects() {
  const subjects = [
    { id: "clat", name: "CLAT", sub: "Common Law Admission Test", stat: "1,000+ passages", live: true, tag: "flagship", href: "/clat" },
    { id: "custom", name: "Your own", sub: "PDFs · notes · slides", stat: "Any subject", live: true, tag: "open" },
  ]
  return (
    <section
      id="subjects"
      className="border-b px-5 md:px-12 py-12 md:py-24"
      style={{ borderColor: c.line, background: c.bgRaised }}
    >
      <SectionLabel left="// 07 — subjects" right="2 deployed · more queued" />
      <SectionH2>Built libraries, or your own paper.</SectionH2>

      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 md:gap-4">
        {subjects.map((s, i) => {
          const inner = (
            <div
              style={{
                background: c.bgPanel,
                border: `1px solid ${c.line}`,
                padding: "20px 18px",
                minHeight: 180,
              }}
              className="flex flex-col justify-between h-full"
            >
              <div>
                <div className="flex justify-between items-center mb-5">
                  <span
                    className="uppercase"
                    style={{
                      fontFamily: fMono,
                      fontSize: 10,
                      color: s.live ? c.ok : c.fgFaint,
                      letterSpacing: "0.12em",
                    }}
                  >
                    {s.live ? "● live" : "○ " + s.tag}
                  </span>
                  <span style={{ fontFamily: fMono, fontSize: 10, color: c.fgFaint }}>
                    0{i + 1}/0{subjects.length}
                  </span>
                </div>
                <div
                  className="text-[22px] md:text-[28px]"
                  style={{
                    fontFamily: fSans,
                    fontWeight: 700,
                    color: c.fg,
                    lineHeight: 1.05,
                    marginBottom: 6,
                    letterSpacing: "-0.02em",
                  }}
                >
                  {s.name}
                </div>
                <div style={{ fontFamily: fMono, fontSize: 11, color: c.fgDim }}>{s.sub}</div>
              </div>
              <div
                className="flex justify-between items-center"
                style={{
                  marginTop: 20,
                  paddingTop: 12,
                  borderTop: `1px solid ${c.line}`,
                  fontFamily: fMono,
                  fontSize: 12,
                  color: c.fg,
                }}
              >
                <span>{s.stat}</span>
                <span style={{ color: s.live ? c.accent : c.fgFaint }}>
                  {s.live ? "→" : "○"}
                </span>
              </div>
            </div>
          )
          return s.href ? (
            <Link key={i} href={s.href} className="block">
              {inner}
            </Link>
          ) : (
            <div key={i}>{inner}</div>
          )
        })}
      </div>
    </section>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// MULTILINGUAL
// ─────────────────────────────────────────────────────────────────────────────
function Multilingual() {
  const langs = [
    { l: "English", s: "English", live: true },
    { l: "Hindi", s: "हिन्दी", live: true },
    { l: "Tamil", s: "தமிழ்", live: true },
    { l: "Telugu", s: "తెలుగు", live: false },
    { l: "Bengali", s: "বাংলা", live: false },
    { l: "Kannada", s: "ಕನ್ನಡ", live: false },
    { l: "Marathi", s: "मराठी", live: false },
    { l: "Gujarati", s: "ગુજરાતી", live: false },
  ]
  return (
    <section
      className="border-b px-5 md:px-12 py-12 md:py-24"
      style={{ borderColor: c.line }}
    >
      <SectionLabel left="// 08 — i18n" right="locale.set(student.tongue)" />

      <div className="grid grid-cols-1 lg:grid-cols-[1fr_1.1fr] gap-8 lg:gap-14 items-start lg:items-center">
        <h2
          className="text-[28px] md:text-[48px] lg:text-[64px]"
          style={{
            fontFamily: fSans,
            fontWeight: 600,
            lineHeight: 1.0,
            letterSpacing: "-0.035em",
            color: c.fg,
            margin: 0,
          }}
        >
          The exam is
          <br />
          <span style={{ color: c.accent }}>multilingual.</span>
          <br />
          Your answer is yours.
        </h2>

        <div>
          <p
            className="text-[13px] md:text-[16px]"
            style={{
              fontFamily: fSans,
              lineHeight: 1.6,
              color: c.fgDim,
              margin: "0 0 24px",
            }}
          >
            Hindi, Tamil, English — speak in the language you reason in. Voxam
            transcribes, evaluates, and follows up in the same one.
          </p>
          <div
            className="grid grid-cols-1 md:grid-cols-2"
            style={{ border: `1px solid ${c.line}` }}
          >
            {langs.map((lang, i) => {
              const isLastInDesktopRow = i % 2 === 1
              const isInLastDesktopRow = i >= langs.length - 2
              const isLastMobile = i === langs.length - 1
              return (
              <div
                key={i}
                className={`flex justify-between items-baseline ${
                  isLastInDesktopRow ? "" : "md:border-r"
                } ${isInLastDesktopRow ? "md:!border-b-0" : ""} ${
                  isLastMobile ? "" : "border-b md:border-b"
                }`}
                style={{
                  padding: "14px 18px",
                  borderColor: c.line,
                }}
              >
                <div className="flex gap-3 items-baseline">
                  <span
                    style={{
                      fontFamily: fMono,
                      fontSize: 11,
                      color: lang.live ? c.ok : c.fgFaint,
                      width: 12,
                    }}
                  >
                    {lang.live ? "●" : "○"}
                  </span>
                  <span
                    style={{
                      fontFamily: fSans,
                      fontSize: 14,
                      color: lang.live ? c.fg : c.fgDim,
                      fontWeight: 500,
                    }}
                  >
                    {lang.l}
                  </span>
                  <span
                    style={{
                      fontFamily: fSerif,
                      fontStyle: "italic",
                      fontSize: 13,
                      color: c.fgDim,
                    }}
                  >
                    {lang.s}
                  </span>
                </div>
                <span
                  className="uppercase"
                  style={{
                    fontFamily: fMono,
                    fontSize: 9,
                    color: c.fgFaint,
                    letterSpacing: "0.1em",
                  }}
                >
                  {lang.live ? "live" : "soon"}
                </span>
              </div>
              )
            })}
          </div>
        </div>
      </div>
    </section>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// PRICING
// ─────────────────────────────────────────────────────────────────────────────
function Pricing() {
  const tiers = [
    { n: "trial", p: "₹0", sub: "a taste", f: ["15 min voice", "10 chat msgs", "1 doc · 20 pp"], hi: false },
    { n: "starter", p: "₹399", sub: "first paper", f: ["100 min voice", "500 chat msgs", "100 doc pp", "AI report"], hi: false },
    { n: "standard", p: "₹699", sub: "recommended", f: ["200 min voice", "1,000 chat msgs", "250 doc pp", "AI report"], hi: true },
    { n: "achiever", p: "₹1,299", sub: "serious prep", f: ["350 min voice", "1,500 chat msgs", "500 doc pp", "AI report"], hi: false },
  ]
  return (
    <section
      id="pricing"
      className="border-b px-5 md:px-12 py-12 md:py-24"
      style={{ borderColor: c.line, background: c.bgRaised }}
    >
      <SectionLabel left="// 09 — pricing" right="credits, not subscriptions" />
      <SectionH2>Pay for minutes. Use any time.</SectionH2>

      <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-2 md:gap-3">
        {tiers.map((tier, i) => (
          <div
            key={i}
            className="relative p-5 md:p-7"
            style={{
              background: tier.hi ? c.bgPanel : c.bg,
              border: `1px solid ${tier.hi ? c.accent : c.line}`,
            }}
          >
            {tier.hi && (
              <div
                className="absolute uppercase"
                style={{
                  top: -1,
                  right: -1,
                  padding: "4px 10px",
                  background: c.accent,
                  color: c.bg,
                  fontFamily: fMono,
                  fontSize: 10,
                  letterSpacing: "0.1em",
                }}
              >
                recommended
              </div>
            )}
            <div
              className="mb-3"
              style={{
                fontFamily: fMono,
                fontSize: 11,
                color: tier.hi ? c.accent : c.fgDim,
                letterSpacing: "0.14em",
              }}
            >
              {tier.n}
            </div>
            <div
              className="text-[32px] md:text-[44px]"
              style={{
                fontFamily: fSans,
                fontWeight: 600,
                color: c.fg,
                lineHeight: 1,
                letterSpacing: "-0.025em",
                marginBottom: 8,
              }}
            >
              {tier.p}
            </div>
            <div style={{ fontFamily: fMono, fontSize: 11, color: c.fgFaint, marginBottom: 20 }}>
              {tier.sub}
            </div>
            <div style={{ borderTop: `1px solid ${c.line}`, paddingTop: 14 }}>
              {tier.f.map((feat, j) => (
                <div
                  key={j}
                  className="flex items-center gap-2"
                  style={{
                    fontFamily: fMono,
                    fontSize: 12,
                    padding: "5px 0",
                    color: c.fgDim,
                  }}
                >
                  <span style={{ color: c.ok }}>✓</span>
                  <span>{feat}</span>
                </div>
              ))}
            </div>
            <Link
              href="/clat/pre-exam"
              className="block text-center mt-5"
              style={{
                padding: "10px 12px",
                background: tier.hi ? c.accent : "transparent",
                border: tier.hi ? "none" : `1px solid ${c.line}`,
                color: tier.hi ? c.bg : c.fg,
                fontFamily: fMono,
                fontSize: 12,
                fontWeight: 600,
                letterSpacing: "0.04em",
              }}
            >
              $ purchase →
            </Link>
          </div>
        ))}
      </div>
    </section>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// CTA
// ─────────────────────────────────────────────────────────────────────────────
function CTA() {
  return (
    <section
      className="relative overflow-hidden border-b px-5 md:px-12 py-16 md:py-32"
      style={{ borderColor: c.line }}
    >
      <div
        className="absolute inset-0 pointer-events-none opacity-50"
        style={{
          backgroundImage: `radial-gradient(circle at 50% 50%, ${c.line} 1px, transparent 1px)`,
          backgroundSize: "24px 24px",
        }}
      />
      <div className="relative text-center max-w-[900px] mx-auto">
        <div
          className="uppercase mb-5 md:mb-7"
          style={{
            fontFamily: fMono,
            fontSize: 11,
            color: c.accent,
            letterSpacing: "0.18em",
          }}
        >
          {`// 10 — cta`}
        </div>
        <h2
          className="text-[44px] md:text-[64px] lg:text-[88px]"
          style={{
            fontFamily: fSans,
            fontWeight: 600,
            lineHeight: 0.98,
            letterSpacing: "-0.04em",
            color: c.fg,
            margin: "0 0 24px",
          }}
        >
          Stop guessing.
          <br />
          <span style={{ color: c.accent }}>Start knowing.</span>
        </h2>
        <p
          className="text-[13px] md:text-[17px] mx-auto"
          style={{
            fontFamily: fSans,
            color: c.fgDim,
            lineHeight: 1.55,
            margin: "0 0 32px",
            maxWidth: 580,
          }}
        >
          Upload your notes, sit the examination, and find out exactly where your
          understanding breaks down.
        </p>
        <div className="flex flex-col md:flex-row items-stretch md:items-center justify-center gap-2 md:gap-3 max-w-md md:max-w-none mx-auto">
          <Link
            href="/clat/pre-exam"
            className="text-[14px] text-center"
            style={{
              padding: "16px 28px",
              background: c.accent,
              color: c.bg,
              fontFamily: fMono,
              fontWeight: 600,
              letterSpacing: "0.02em",
            }}
          >
            $ start_examination
          </Link>
          <Link
            href="/blog"
            className="text-[14px] text-center"
            style={{
              padding: "16px 24px",
              border: `1px solid ${c.line}`,
              color: c.fg,
              fontFamily: fMono,
            }}
          >
            $ docs
          </Link>
        </div>
        <div
          className="mt-6"
          style={{
            fontFamily: fMono,
            fontSize: 11,
            color: c.fgFaint,
            letterSpacing: "0.1em",
          }}
        >
          NO_CREDIT_CARD · 15_MIN_FREE · CANCEL_ANY_TIME
        </div>
      </div>
    </section>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// FOOTER
// ─────────────────────────────────────────────────────────────────────────────
function Footer() {
  return (
    <footer
      className="flex flex-col md:flex-row md:justify-between md:items-baseline gap-4 md:gap-6 px-5 md:px-12 py-8 md:py-9"
      style={{
        fontFamily: fMono,
        fontSize: 11,
        color: c.fgFaint,
        letterSpacing: "0.04em",
      }}
    >
      <div className="flex flex-wrap gap-4 md:gap-6">
        <span style={{ fontFamily: fSans, fontSize: 14, color: c.fg, fontWeight: 700 }}>
          voxam
        </span>
        <span>© 2026</span>
        <a href="mailto:vasanthan@voxam.in" className="hover:text-white transition-colors">
          vasanthan@voxam.in
        </a>
      </div>
      <div className="flex flex-wrap gap-4 md:gap-6">
        <Link href="/about" className="hover:text-white transition-colors">/about</Link>
        <a href="#method" className="hover:text-white transition-colors">/method</a>
        <a href="#pricing" className="hover:text-white transition-colors">/pricing</a>
        <Link href="/privacy" className="hover:text-white transition-colors">/privacy</Link>
        <Link href="/blog" className="hover:text-white transition-colors">/blog</Link>
      </div>
    </footer>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// SHARED HELPERS
// ─────────────────────────────────────────────────────────────────────────────
// Hero stat strip — separate mobile and desktop layouts for clean alignment.
// Each value cell needs equal width on desktop; on mobile we use a 2x2 grid.
function HeroStats() {
  const stats = [
    { k: "response", v: "~1s" },
    { k: "follow-ups", v: "≤ 3 / Q" },
    { k: "languages", v: "EN · HI · TA" },
    { k: "concepts", v: "∞" },
  ]
  const Cell = ({ s }: { s: { k: string; v: string } }) => (
    <div className="min-w-0">
      <div
        className="uppercase mb-2"
        style={{
          fontFamily: fMono,
          fontSize: 10,
          color: c.fgFaint,
          letterSpacing: "0.12em",
        }}
      >
        {s.k}
      </div>
      <div
        className="whitespace-nowrap"
        style={{
          fontFamily: fMono,
          fontSize: 14,
          color: c.fg,
          fontWeight: 500,
        }}
      >
        {s.v}
      </div>
    </div>
  )
  return (
    <>
      {/* Desktop: 4 equal columns with 3 vertical dividers */}
      <div
        className="hidden md:grid md:grid-cols-4 pt-5"
        style={{ borderTop: `1px solid ${c.line}` }}
      >
        {stats.map((s, i) => (
          <div
            key={`d-${i}`}
            className="px-4 first:pl-0"
            style={{
              borderRight: i < stats.length - 1 ? `1px solid ${c.line}` : "none",
            }}
          >
            <Cell s={s} />
          </div>
        ))}
      </div>
      {/* Mobile: 2x2 with both axis dividers */}
      <div
        className="md:hidden grid grid-cols-2 pt-4"
        style={{ borderTop: `1px solid ${c.line}` }}
      >
        {stats.map((s, i) => (
          <div
            key={`m-${i}`}
            className="px-3 py-3 first:pl-0"
            style={{
              borderRight: i % 2 === 0 ? `1px solid ${c.line}` : "none",
              borderBottom: i < 2 ? `1px solid ${c.line}` : "none",
            }}
          >
            <Cell s={s} />
          </div>
        ))}
      </div>
    </>
  )
}

function SectionLabel({ left, right }: { num?: string; left: string; right: string }) {
  return (
    <div
      className="flex justify-between mb-8 md:mb-12 uppercase"
      style={{
        fontFamily: fMono,
        fontSize: 11,
        color: c.accent,
        letterSpacing: "0.14em",
      }}
    >
      <span>{left}</span>
      <span>{right}</span>
    </div>
  )
}

function SectionH2({ children }: { children: React.ReactNode }) {
  return (
    <h2
      className="text-[28px] md:text-[44px] lg:text-[56px] mb-10 md:mb-16"
      style={{
        fontFamily: fSans,
        fontWeight: 600,
        lineHeight: 1.05,
        letterSpacing: "-0.03em",
        color: c.fg,
        margin: "0 0 48px",
        maxWidth: 880,
      }}
    >
      {children}
    </h2>
  )
}

// ─────────────────────────────────────────────────────────────────────────────
// PAGE
// ─────────────────────────────────────────────────────────────────────────────
export default function Home() {
  return (
    <div
      className={`${inter.variable} ${mono.variable} ${serif.variable} min-h-screen`}
      style={{
        background: c.bg,
        color: c.fg,
        fontFamily: fSans,
      }}
    >
      <style>{`@keyframes qPulse { 0%,100% { opacity: 1; } 50% { opacity: 0.3; } }`}</style>
      <Nav />
      <StatusBar />
      <Hero />
      <LiveDemo />
      <Problem />
      <Architecture />
      <BackedBy />
      <Mastery />
      <Subjects />
      <Multilingual />
      <Pricing />
      <CTA />
      <Footer />
    </div>
  )
}
