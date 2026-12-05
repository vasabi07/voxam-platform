"use client"

// voxam.in home page (the Workspace product, and the parent brand of CLAT).
// Same design system as the CLAT pages: near-black #0A0A0A, Inter for everything, light headings, small spaced
// uppercase labels, one accent colour. Workspace accent is blue #5B8DEF; CLAT's is amber #E8C547.
// Plain language for students and parents: no code-style labels, model names or latency figures.
// No entrance animations: content that starts at opacity 0 stays invisible where scripts run late or not at all.

import Link from "next/link"
import { ArrowRight, Mic, FileText, LineChart, Scale, BookOpen } from "lucide-react"

const BLUE = "#5B8DEF"
const AMBER = "#E8C547"
const GREY = "#BFBFBF"
const DIM = "#7A7A7A"

// After sign-in, land in the Workspace (the `next` value also picks the Workspace trial in app/auth/callback/route.ts).
const LOGIN_HREF = "/login?next=/workspace"

function Eyebrow({ children, color = BLUE }: { children: React.ReactNode; color?: string }) {
  return <div className="text-[10.5px] font-semibold tracking-[0.2em] uppercase mb-3" style={{ color }}>{children}</div>
}

function Logo() {
  return (
    <Link href="/" className="flex items-baseline gap-3" aria-label="VOXAM">
      <span className="text-lg font-black tracking-[0.15em] text-white">VO<span style={{ color: BLUE }}>X</span>AM</span>
    </Link>
  )
}

function Header() {
  return (
    <header className="sticky top-0 z-50 bg-[#0A0A0A]/90 backdrop-blur-xl" style={{ borderBottom: `1px solid ${BLUE}` }}>
      <div className="max-w-[1200px] mx-auto h-14 flex items-center justify-between px-5 md:px-9">
        <div className="flex items-center gap-8">
          <Logo />
          <nav className="hidden md:flex gap-6 text-xs tracking-[0.12em] font-semibold" style={{ color: GREY }}>
            <a href="#how-it-works" className="hover:text-white transition-colors">HOW IT WORKS</a>
            <a href="#subjects" className="hover:text-white transition-colors">SUBJECTS</a>
            <Link href="/clat" className="hover:text-white transition-colors">CLAT</Link>
            <Link href="/blog" className="hover:text-white transition-colors">BLOG</Link>
          </nav>
        </div>
        <div className="flex items-center gap-2 md:gap-3">
          <Link href={LOGIN_HREF} className="border border-white/25 text-white/85 px-3.5 md:px-4 py-2 rounded-full text-[13px] font-medium hover:border-white/50 hover:text-white transition-colors">
            Log in
          </Link>
          <Link href={LOGIN_HREF} className="px-4 py-2 rounded-full text-[13px] font-semibold text-white inline-flex items-center gap-1.5 hover:opacity-90 transition-opacity" style={{ background: BLUE }}>
            <span className="hidden sm:inline">Get started</span><span className="sm:hidden">Start</span> <ArrowRight className="h-3.5 w-3.5" />
          </Link>
        </div>
      </div>
    </header>
  )
}

// A still of the exam screen: one question, the student's choice, and the examiner's follow-up.
function ExamPreview() {
  const options = [
    "It doubles",
    "It quadruples",
    "It stays the same",
    "It halves",
  ]
  return (
    <div className="border border-white/[0.12] rounded-xl overflow-hidden bg-[#111113]" style={{ boxShadow: "0 30px 80px -30px rgba(91,141,239,0.25)" }}>
      <div className="h-9 border-b border-white/[0.08] flex items-center px-4 text-[11px] text-white/45">
        <span>Physics · Work and energy</span>
        <span className="ml-auto tabular-nums" style={{ color: BLUE }}>Question 3 of 10</span>
      </div>
      <div className="p-5 md:p-6">
        <p className="text-[15px] md:text-[16px] text-white leading-snug">
          A car doubles its speed. What happens to its kinetic energy?
        </p>
        <div className="mt-4 space-y-2">
          {options.map((o, i) => {
            const picked = i === 1
            return (
              <div key={o} className="flex items-center gap-3 rounded-md px-3 py-2.5 text-[13.5px]"
                style={{ border: `1px solid ${picked ? BLUE : "rgba(255,255,255,0.08)"}`, background: picked ? "rgba(91,141,239,0.10)" : "transparent", color: picked ? "#fff" : GREY }}>
                <span className="w-5 h-5 rounded text-[11px] font-semibold inline-flex items-center justify-center"
                  style={{ background: picked ? "rgba(91,141,239,0.25)" : "rgba(255,255,255,0.06)", color: picked ? "#fff" : DIM }}>
                  {String.fromCharCode(65 + i)}
                </span>
                {o}
              </div>
            )
          })}
        </div>
        <div className="mt-5 rounded-md px-4 py-3" style={{ background: "rgba(91,141,239,0.06)", borderLeft: `2px solid ${BLUE}` }}>
          <div className="text-[10px] font-semibold tracking-[0.2em] uppercase mb-1" style={{ color: BLUE }}>Examiner asks</div>
          <p className="text-[13.5px] text-white/85 leading-relaxed">
            Good. Now explain why it is four times and not two. What in the formula makes the difference?
          </p>
        </div>
        <div className="mt-4 flex items-center gap-2 text-[12px]" style={{ color: DIM }}>
          <Mic className="h-3.5 w-3.5" style={{ color: BLUE }} /> You answer out loud
        </div>
      </div>
    </div>
  )
}

function Hero() {
  return (
    <section className="max-w-[1200px] mx-auto px-5 md:px-9">
      <div className="grid grid-cols-1 lg:grid-cols-[1fr_1fr] gap-10 lg:gap-14 py-12 md:py-20 lg:items-center">
        <div>
          <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full text-[11px] font-medium"
            style={{ background: "rgba(91,141,239,0.10)", border: "1px solid rgba(91,141,239,0.3)", color: BLUE }}>
            Voice examination for any subject
          </span>
          <h1 className="text-[42px] md:text-[56px] lg:text-[68px] font-light tracking-tight leading-[1.02] mt-5 text-white">
            Find out what you <span style={{ color: BLUE }}>understand</span>, not just what you recognise.
          </h1>
          <p className="text-[15px] md:text-[17px] leading-relaxed mt-5 max-w-[520px]" style={{ color: GREY }}>
            Upload your notes or a textbook chapter. VOXAM examines you on it out loud, asks follow-up questions the
            way a good teacher would, and shows you exactly where your understanding breaks.
          </p>
          <div className="flex flex-col sm:flex-row gap-3 mt-8">
            <Link href={LOGIN_HREF} className="px-6 py-3 rounded-full text-[14px] font-semibold text-white inline-flex items-center justify-center gap-1.5 hover:opacity-90 transition-opacity" style={{ background: BLUE }}>
              Start with your notes <ArrowRight className="h-4 w-4" />
            </Link>
            <a href="#how-it-works" className="px-6 py-3 rounded-full text-[14px] font-medium text-white/85 border border-white/20 hover:border-white/45 transition-colors text-center">
              How it works
            </a>
          </div>
          <p className="text-[12px] mt-4" style={{ color: DIM }}>Free trial, no card needed. Sign in with Google or email.</p>
        </div>
        <div>
          <ExamPreview />
        </div>
      </div>
    </section>
  )
}

function Problem() {
  const items = [
    { t: "Recognising is not recalling", d: "Picking the right option out of four is easier than producing the answer yourself. VOXAM asks you to say it in your own words." },
    { t: "Remembering is not understanding", d: "Repeating a formula is not the same as knowing why it works. VOXAM follows up: why, and when would it fail?" },
    { t: "A score is not a picture", d: "A percentage tells you little about what to study next. VOXAM reports concept by concept, with what to revisit." },
  ]
  return (
    <section className="border-t border-white/[0.08]">
      <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-14 md:py-20">
        <div>
          <Eyebrow>Why voice</Eyebrow>
          <h2 className="text-[30px] md:text-[42px] font-light tracking-tight leading-tight max-w-[640px] text-white">
            Most tests check whether you recognise the answer. Real exams check whether you can explain it.
          </h2>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mt-10">
          {items.map((x, i) => (
            <div key={x.t}
              className="rounded-xl border border-white/[0.08] bg-[#111113] p-6">
              <h3 className="text-[18px] font-medium text-white">{x.t}</h3>
              <p className="text-[14px] leading-relaxed mt-2.5" style={{ color: GREY }}>{x.d}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}

function HowItWorks() {
  const steps = [
    { n: "1", icon: FileText, t: "Upload your material", d: "PDFs, notes or slides. VOXAM reads them, including equations and figures, and writes questions from them." },
    { n: "2", icon: Mic, t: "Sit the exam out loud", d: "Questions appear one at a time. You answer by speaking, and the examiner asks follow-ups when an answer is thin." },
    { n: "3", icon: LineChart, t: "See where you stand", d: "A report a few minutes later: a score, how you did on each concept, and what to study before the next session." },
  ]
  return (
    <section id="how-it-works" className="border-t border-white/[0.08]" style={{ background: "rgba(91,141,239,0.025)" }}>
      <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-14 md:py-20">
        <div>
          <Eyebrow>How it works</Eyebrow>
          <h2 className="text-[30px] md:text-[42px] font-light tracking-tight leading-tight text-white">Three steps, any subject.</h2>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-4 mt-10">
          {steps.map((s, i) => (
            <div key={s.n}
              className="rounded-xl border border-white/[0.08] bg-[#0A0A0A] p-6">
              <div className="flex items-center gap-3">
                <span className="w-8 h-8 rounded-full text-[14px] font-semibold inline-flex items-center justify-center text-white" style={{ background: BLUE }}>{s.n}</span>
                <s.icon className="h-4 w-4" style={{ color: DIM }} />
              </div>
              <h3 className="text-[18px] font-medium text-white mt-5">{s.t}</h3>
              <p className="text-[14px] leading-relaxed mt-2.5" style={{ color: GREY }}>{s.d}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}

function Memory() {
  const points = [
    { t: "Comes back before you forget", d: "Concepts are re-examined just before they are likely to slip." },
    { t: "Finds the missing foundation", d: "Stuck on a hard topic? It checks the earlier idea it depends on." },
    { t: "Adjusts to your level", d: "Harder where you are weak, quicker where you are strong." },
  ]
  return (
    <section className="border-t border-white/[0.08]">
      <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-14 md:py-20 grid grid-cols-1 lg:grid-cols-[1fr_1.1fr] gap-10 lg:gap-16">
        <div>
          <Eyebrow>Being built</Eyebrow>
          <h2 className="text-[30px] md:text-[42px] font-light tracking-tight leading-tight text-white">
            An examiner that <span style={{ color: BLUE }}>remembers</span> you.
          </h2>
          <p className="text-[15px] leading-relaxed mt-5 max-w-[460px]" style={{ color: GREY }}>
            Every answer you give updates a private map of what you know. Today it already steers which questions you
            get. Next, it will plan your revision for you.
          </p>
        </div>
        <div className="space-y-3">
          {points.map((p, i) => (
            <div key={p.t}
              className="rounded-xl border border-white/[0.08] bg-[#111113] px-5 py-4">
              <div className="text-[15px] font-medium text-white">{p.t}</div>
              <p className="text-[13.5px] leading-relaxed mt-1" style={{ color: GREY }}>{p.d}</p>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}

function Subjects() {
  return (
    <section id="subjects" className="border-t border-white/[0.08]">
      <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-14 md:py-20">
        <div>
          <Eyebrow>Subjects</Eyebrow>
          <h2 className="text-[30px] md:text-[42px] font-light tracking-tight leading-tight text-white">A ready course, or your own material.</h2>
        </div>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-10">
          <Link href="/clat" className="group rounded-xl border border-white/[0.08] bg-[#111113] p-6 hover:border-[#E8C547]/60 transition-colors">
            <div className="flex items-center gap-2 text-[10.5px] font-semibold tracking-[0.2em] uppercase" style={{ color: AMBER }}>
              <Scale className="h-3.5 w-3.5" /> CLAT 2027
            </div>
            <h3 className="text-[22px] font-light text-white mt-3">Common Law Admission Test</h3>
            <p className="text-[14px] leading-relaxed mt-2" style={{ color: GREY }}>
              Full mock papers, daily current-affairs stories and voice practice on legal reasoning.
            </p>
            <span className="inline-flex items-center gap-1 text-[13px] font-medium mt-4" style={{ color: AMBER }}>
              Go to CLAT <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
            </span>
          </Link>
          <Link href={LOGIN_HREF} className="group rounded-xl border border-white/[0.08] bg-[#111113] p-6 hover:border-[#5B8DEF]/60 transition-colors">
            <div className="flex items-center gap-2 text-[10.5px] font-semibold tracking-[0.2em] uppercase" style={{ color: BLUE }}>
              <BookOpen className="h-3.5 w-3.5" /> Any subject
            </div>
            <h3 className="text-[22px] font-light text-white mt-3">Your own notes and textbooks</h3>
            <p className="text-[14px] leading-relaxed mt-2" style={{ color: GREY }}>
              Upload a chapter and get a voice exam, a study chat that cites your pages, and a report after every session.
            </p>
            <span className="inline-flex items-center gap-1 text-[13px] font-medium mt-4" style={{ color: BLUE }}>
              Open the workspace <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
            </span>
          </Link>
        </div>
      </div>
    </section>
  )
}

function StartupPrograms() {
  const partners = [
    { name: "Deepgram", role: "Speech recognition", fill: "#FFFFFF", d: "M11.203 24H1.517a.364.364 0 0 1-.258-.62l6.239-6.275a.366.366 0 0 1 .259-.108h3.52c2.723 0 5.025-2.127 5.107-4.845a5.004 5.004 0 0 0-4.999-5.148H7.613v4.646c0 .2-.164.364-.365.364H.968a.365.365 0 0 1-.363-.364V.364C.605.164.768 0 .969 0h10.416c6.684 0 12.111 5.485 12.01 12.187C23.293 18.77 17.794 24 11.202 24z" },
    { name: "Neo4j", role: "Knowledge graph", fill: "#4581C3", d: "M9.629 13.227c-.593 0-1.139.2-1.58.533l-2.892-1.976a2.61 2.61 0 0 0 .101-.711 2.633 2.633 0 0 0-2.629-2.629A2.632 2.632 0 0 0 0 11.073a2.632 2.632 0 0 0 2.629 2.629c.593 0 1.139-.2 1.579-.533L7.1 15.145c-.063.226-.1.465-.1.711 0 .247.037.484.1.711l-2.892 1.976a2.608 2.608 0 0 0-1.579-.533A2.632 2.632 0 0 0 0 20.639a2.632 2.632 0 0 0 2.629 2.629 2.632 2.632 0 0 0 2.629-2.629c0-.247-.037-.485-.101-.711l2.892-1.976c.441.333.987.533 1.58.533a2.633 2.633 0 0 0 2.629-2.629c0-1.45-1.18-2.629-2.629-2.629ZM16.112.732c-4.72 0-7.888 2.748-7.888 8.082v3.802a3.525 3.525 0 0 1 3.071.008v-3.81c0-3.459 1.907-5.237 4.817-5.237s4.817 1.778 4.817 5.237v8.309H24V8.814C24 3.448 20.832.732 16.112.732Z" },
  ]
  return (
    <section className="border-t border-white/[0.08]">
      <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-12 md:py-16">
        <Eyebrow color={DIM}>Startup programs</Eyebrow>
        <p className="text-[15px]" style={{ color: GREY }}>VOXAM is part of the startup programs of Deepgram and Neo4j.</p>
        <div className="grid grid-cols-1 md:grid-cols-2 gap-4 mt-6">
          {partners.map((p) => (
            <div key={p.name} className="flex items-center gap-4 rounded-xl border border-white/[0.08] px-5 py-4">
              <svg width="26" height="26" viewBox="0 0 24 24" fill={p.fill} aria-hidden="true"><path d={p.d} /></svg>
              <div>
                <div className="text-[16px] font-medium text-white">{p.name}</div>
                <div className="text-[12.5px]" style={{ color: DIM }}>{p.role}</div>
              </div>
            </div>
          ))}
        </div>
      </div>
    </section>
  )
}

function CTA() {
  return (
    <section className="border-t border-white/[0.08]" style={{ background: "linear-gradient(180deg, rgba(91,141,239,0.07) 0%, transparent 75%)" }}>
      <div className="max-w-[900px] mx-auto px-5 md:px-9 py-16 md:py-24 text-center">
        <h2 className="text-[34px] md:text-[52px] font-light tracking-tight leading-tight text-white">
          Stop guessing. <span style={{ color: BLUE }}>Start knowing.</span>
        </h2>
        <p className="text-[15px] md:text-[17px] leading-relaxed mt-4 max-w-[560px] mx-auto" style={{ color: GREY }}>
          Upload your notes, sit the exam, and find out exactly where your understanding breaks down.
        </p>
        <Link href={LOGIN_HREF} className="mt-8 px-7 py-3.5 rounded-full text-[14px] font-semibold text-white inline-flex items-center gap-1.5 hover:opacity-90 transition-opacity" style={{ background: BLUE }}>
          Get started <ArrowRight className="h-4 w-4" />
        </Link>
      </div>
    </section>
  )
}

function Footer() {
  return (
    <footer className="border-t border-white/[0.08] bg-[#070707]">
      <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-10 flex flex-col md:flex-row md:items-center md:justify-between gap-6">
        <div className="flex items-center gap-5">
          <Logo />
          <span className="text-[12.5px]" style={{ color: DIM }}>© 2026</span>
          <a href="mailto:vasanthan@voxam.in" className="text-[12.5px] hover:text-white transition-colors" style={{ color: DIM }}>vasanthan@voxam.in</a>
        </div>
        <nav className="flex flex-wrap gap-5 text-[12.5px]" style={{ color: GREY }}>
          <Link href="/about" className="hover:text-white transition-colors">About</Link>
          <Link href="/clat" className="hover:text-white transition-colors">CLAT</Link>
          <Link href="/blog" className="hover:text-white transition-colors">Blog</Link>
          <Link href="/terms" className="hover:text-white transition-colors">Terms</Link>
          <Link href="/privacy" className="hover:text-white transition-colors">Privacy</Link>
          <Link href={LOGIN_HREF} className="hover:text-white transition-colors">Log in</Link>
        </nav>
      </div>
    </footer>
  )
}

export default function Home() {
  return (
    <div className="theme-home min-h-screen bg-[#0A0A0A] text-white overflow-x-hidden">
      <Header />
      <main>
        <Hero />
        <Problem />
        <HowItWorks />
        <Memory />
        <Subjects />
        <StartupPrograms />
        <CTA />
      </main>
      <Footer />
    </div>
  )
}
