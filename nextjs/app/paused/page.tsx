// Shown instead of the app while the backend is switched off (BACKEND_PAUSED=true on Vercel; see middleware.ts and
// docs/topics/deployment_notes.html "Pausing the backend"). The landing pages, blog and replays stay up; anything that
// needs the API (log in, workspace, exams, the CLAT app) comes here. Visitors are mostly recruiters and hiring
// managers, so the page says plainly what is off, why, and how to get it switched on.

import Link from "next/link"
import type { Metadata } from "next"
import { SiteHeader, SiteFooter, BLUE, GREY, DIM } from "@/components/site/SiteChrome"

export const metadata: Metadata = {
  title: "VOXAM is paused",
  robots: { index: false },
}

const EMAIL = "you@example.com"
const MAILTO = `mailto:${EMAIL}?subject=${encodeURIComponent("Access to VOXAM")}`

export default function PausedPage() {
  return (
    <div className="theme-home min-h-screen bg-[#0A0A0A] text-white flex flex-col">
      <SiteHeader hideActions />
      <main className="flex-1 max-w-[760px] w-full mx-auto px-5 md:px-9 pt-16 md:pt-24 pb-20">
        <div className="text-[10.5px] font-semibold tracking-[0.2em] uppercase" style={{ color: BLUE }}>Paused</div>
        <h1 className="text-[34px] md:text-[48px] font-light tracking-tight leading-tight mt-3">
          The app is switched off for now
        </h1>
        <p className="text-[16px] md:text-[17px] leading-relaxed mt-5" style={{ color: GREY }}>
          VOXAM runs on its own server: voice exams, the study chat, document processing and the reports. To keep
          costs down, that server is paused at the moment. The pages that describe it, and the replays of real
          sessions, are all still here.
        </p>

        <div className="mt-10 rounded-xl border border-white/[0.10] bg-[#111113] p-6 md:p-7">
          <h2 className="text-[19px] font-medium">Recruiter or hiring manager?</h2>
          <p className="text-[15px] leading-relaxed mt-2" style={{ color: GREY }}>
            Email me and I will switch it on for you, so you can upload a document, take a voice exam and read the
            report yourself.
          </p>
          <a href={MAILTO} className="inline-flex items-center mt-5 px-6 py-3 rounded-full text-[14px] font-semibold text-white hover:opacity-90 transition-opacity" style={{ background: BLUE }}>
            Email {EMAIL}
          </a>
        </div>

        <div className="flex flex-wrap gap-x-6 gap-y-2 mt-10 text-[14px]">
          <Link href="/#chat" className="underline underline-offset-4 decoration-1 hover:text-white transition-colors" style={{ color: GREY }}>See the study chat</Link>
          <Link href="/" className="underline underline-offset-4 decoration-1 hover:text-white transition-colors" style={{ color: GREY }}>See the voice exam</Link>
          <Link href="/clat" className="underline underline-offset-4 decoration-1 hover:text-white transition-colors" style={{ color: GREY }}>CLAT preparation</Link>
        </div>
        <p className="text-[12.5px] mt-10" style={{ color: DIM }}>Vasanthan Arutselvan · Chennai</p>
      </main>
      <SiteFooter />
    </div>
  )
}
