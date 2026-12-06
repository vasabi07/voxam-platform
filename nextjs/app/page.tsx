"use client"

// voxam.in home page (the Workspace product, and the parent brand of CLAT).
// Same design system as the CLAT pages: near-black #0A0A0A, Inter for everything, light headings, small spaced
// uppercase labels, one accent colour. Workspace accent is blue #5B8DEF; CLAT's is amber #E8C547.
// Plain language for students and parents: no code-style labels, model names or latency figures.
// No entrance animations: content that starts at opacity 0 stays invisible where scripts run late or not at all.

import Link from "next/link"
import { ArrowRight, Mic, FileText, LineChart, Scale, BookOpen } from "lucide-react"
import { SiteHeader, SiteFooter, BLUE, GREY, DIM, LOGIN_HREF } from "@/components/site/SiteChrome"
import { HeroMedia } from "@/components/site/HeroMedia"
import { GateLink, LiveOnly, PausedOnly } from "@/components/site/Paused"
import { AutoplayVideo } from "@/components/site/AutoplayVideo"

const AMBER = "#E8C547"

function Eyebrow({ children, color = BLUE }: { children: React.ReactNode; color?: string }) {
  return <div className="text-[10.5px] font-semibold tracking-[0.2em] uppercase mb-3" style={{ color }}>{children}</div>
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
      <div className="grid grid-cols-1 lg:grid-cols-[1fr_1fr] gap-10 lg:gap-14 pt-12 md:pt-20 pb-10 md:pb-14 lg:items-center">
        <div>
          <p className="text-[13px] font-medium" style={{ color: BLUE }}>
            Voice examination for any subject
          </p>
          <h1 className="text-[42px] md:text-[56px] lg:text-[68px] font-light tracking-tight leading-[1.02] mt-5 text-white">
            Find out what you <span style={{ color: BLUE }}>understand</span>, not just what you recognise.
          </h1>
          <p className="text-[15px] md:text-[17px] leading-relaxed mt-5 max-w-[520px]" style={{ color: GREY }}>
            Upload your notes or a textbook chapter. VOXAM examines you on it out loud, asks follow-up questions the
            way a good teacher would, and shows you exactly where your understanding breaks.
          </p>
          <div className="flex flex-col sm:flex-row gap-3 mt-8">
            <GateLink href={LOGIN_HREF} className="px-6 py-3 rounded-full text-[14px] font-semibold text-white inline-flex items-center justify-center gap-1.5 hover:opacity-90 transition-opacity" style={{ background: BLUE }}>
              <LiveOnly>Start with your notes</LiveOnly><PausedOnly>Ask for access</PausedOnly> <ArrowRight className="h-4 w-4" />
            </GateLink>
            <a href="#how-it-works" className="px-6 py-3 rounded-full text-[14px] font-medium text-white/85 border border-white/20 hover:border-white/45 transition-colors text-center">
              How it works
            </a>
          </div>
          <p className="text-[12px] mt-4" style={{ color: DIM }}>
            <LiveOnly>Free trial, no card needed. Sign in with Google or email.</LiveOnly>
            <PausedOnly>The app is switched off for now. The video shows a real session.</PausedOnly>
          </p>
        </div>
        <div>
          <HeroMedia product="workspace" fallback={<ExamPreview />} />
        </div>
      </div>
    </section>
  )
}

// The study chat, the workspace's second half next to the voice exam. The video replays a real conversation from
// voxam.in on the real chat screen (marketing/remotion/src/ChatReplay), with the actual pages of the uploaded PDF.
function StudyChat() {
  const points = [
    { t: "Answers from your pages", d: "The chapter is searched before anything is written, and the answer is built from its own sections." },
    { t: "The page, one click away", d: "Every answer lists the pages it used. Click one and the PDF beside the chat opens there." },
    { t: "Says when it is not there", d: "Ask about something the chapter does not cover and it tells you so, first." },
  ]
  return (
    <section id="chat" className="border-t border-white/[0.08]">
      <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-14 md:py-20">
        <Eyebrow>Study chat</Eyebrow>
        <h2 className="text-[30px] md:text-[42px] font-light tracking-tight leading-tight max-w-[760px] text-white">
          Ask your textbook a question, and see <span style={{ color: BLUE }}>the page</span> the answer came from.
        </h2>
        <div className="grid grid-cols-1 md:grid-cols-3 gap-6 mt-8">
          {points.map((x) => (
            <div key={x.t}>
              <h3 className="text-[16px] font-medium text-white">{x.t}</h3>
              <p className="text-[14px] leading-relaxed mt-1.5" style={{ color: GREY }}>{x.d}</p>
            </div>
          ))}
        </div>
        <figure className="m-0 mt-10">
          <div className="rounded-xl overflow-hidden border border-white/[0.12] bg-[#0A0A0A]" style={{ aspectRatio: "1600 / 1000" }}>
            <AutoplayVideo className="block w-full h-full object-cover" src="/hero/chat-replay.mp4" poster="/hero/chat-replay-poster.jpg"
              label="Replay of a real chat on a physics chapter" />
          </div>
          <figcaption className="text-[12px] mt-2.5 text-white/45">
            Replay of a real chat on an uploaded NCERT physics chapter: the question and answer are word for word; the textbook pages are blurred apart from the headings.
          </figcaption>
        </figure>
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
          <GateLink href={LOGIN_HREF} className="group rounded-xl border border-white/[0.08] bg-[#111113] p-6 hover:border-[#5B8DEF]/60 transition-colors">
            <div className="flex items-center gap-2 text-[10.5px] font-semibold tracking-[0.2em] uppercase" style={{ color: BLUE }}>
              <BookOpen className="h-3.5 w-3.5" /> Any subject
            </div>
            <h3 className="text-[22px] font-light text-white mt-3">Your own notes and textbooks</h3>
            <p className="text-[14px] leading-relaxed mt-2" style={{ color: GREY }}>
              Upload a chapter and get a voice exam, a study chat that cites your pages, and a report after every session.
            </p>
            <span className="inline-flex items-center gap-1 text-[13px] font-medium mt-4" style={{ color: BLUE }}>
              <LiveOnly>Open the workspace</LiveOnly><PausedOnly>Ask for access</PausedOnly> <ArrowRight className="h-3.5 w-3.5 transition-transform group-hover:translate-x-0.5" />
            </span>
          </GateLink>
        </div>
      </div>
    </section>
  )
}

// Right under the hero, same strip as the CLAT landing.
function StartupPrograms() {
  const partners = [
    { name: "Deepgram", fill: "#FFFFFF", d: "M11.203 24H1.517a.364.364 0 0 1-.258-.62l6.239-6.275a.366.366 0 0 1 .259-.108h3.52c2.723 0 5.025-2.127 5.107-4.845a5.004 5.004 0 0 0-4.999-5.148H7.613v4.646c0 .2-.164.364-.365.364H.968a.365.365 0 0 1-.363-.364V.364C.605.164.768 0 .969 0h10.416c6.684 0 12.111 5.485 12.01 12.187C23.293 18.77 17.794 24 11.202 24z" },
    { name: "Neo4j", fill: "#4581C3", d: "M9.629 13.227c-.593 0-1.139.2-1.58.533l-2.892-1.976a2.61 2.61 0 0 0 .101-.711 2.633 2.633 0 0 0-2.629-2.629A2.632 2.632 0 0 0 0 11.073a2.632 2.632 0 0 0 2.629 2.629c.593 0 1.139-.2 1.579-.533L7.1 15.145c-.063.226-.1.465-.1.711 0 .247.037.484.1.711l-2.892 1.976a2.608 2.608 0 0 0-1.579-.533A2.632 2.632 0 0 0 0 20.639a2.632 2.632 0 0 0 2.629 2.629 2.632 2.632 0 0 0 2.629-2.629c0-.247-.037-.485-.101-.711l2.892-1.976c.441.333.987.533 1.58.533a2.633 2.633 0 0 0 2.629-2.629c0-1.45-1.18-2.629-2.629-2.629ZM16.112.732c-4.72 0-7.888 2.748-7.888 8.082v3.802a3.525 3.525 0 0 1 3.071.008v-3.81c0-3.459 1.907-5.237 4.817-5.237s4.817 1.778 4.817 5.237v8.309H24V8.814C24 3.448 20.832.732 16.112.732Z" },
  ]
  return (
    <section className="max-w-[1200px] mx-auto px-5 md:px-9 pb-10 md:pb-12">
      <div className="flex flex-col md:flex-row items-center justify-center gap-3.5 md:gap-0">
        <span className="text-[9px] md:text-[10px] font-semibold tracking-[0.18em] uppercase text-white/50 md:mr-6">Part of the startup programs of</span>
        <div className="flex items-center gap-4 md:gap-0">
          {partners.map((p, i) => (
            <div key={p.name} className="flex items-center">
              {i > 0 && <div className="hidden md:block w-px h-7 bg-white/15 mx-7" />}
              <div className="inline-flex items-center gap-1.5 md:gap-2.5 opacity-75">
                <svg className="w-[14px] h-[14px] md:w-[22px] md:h-[22px] shrink-0" viewBox="0 0 24 24" fill={p.fill} aria-hidden="true"><path d={p.d} /></svg>
                <span className="text-[11px] md:text-[15px] font-semibold text-white/85 tracking-tight">{p.name}</span>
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
    <section className="border-t border-white/[0.08]">
      <div className="max-w-[900px] mx-auto px-5 md:px-9 py-16 md:py-24 text-center">
        <h2 className="text-[34px] md:text-[52px] font-light tracking-tight leading-tight text-white">
          Try it on one chapter of <span style={{ color: BLUE }}>your own notes</span>
        </h2>
        <p className="text-[15px] md:text-[17px] leading-relaxed mt-4 max-w-[560px] mx-auto" style={{ color: GREY }}>
          Upload your notes, sit the exam, and find out exactly where your understanding breaks down.
        </p>
        <GateLink href={LOGIN_HREF} className="mt-8 px-7 py-3.5 rounded-full text-[14px] font-semibold text-white inline-flex items-center gap-1.5 hover:opacity-90 transition-opacity" style={{ background: BLUE }}>
          <LiveOnly>Get started</LiveOnly><PausedOnly>Ask for access</PausedOnly> <ArrowRight className="h-4 w-4" />
        </GateLink>
      </div>
    </section>
  )
}

export default function Home() {
  return (
    <div className="theme-home min-h-screen bg-[#0A0A0A] text-white overflow-x-hidden">
      <SiteHeader onHome />
      <main>
        <Hero />
        <StartupPrograms />
        <StudyChat />
        <Problem />
        <HowItWorks />
        <Memory />
        <Subjects />
        <CTA />
      </main>
      <SiteFooter />
    </div>
  )
}
