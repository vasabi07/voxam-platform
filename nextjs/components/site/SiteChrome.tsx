// Header and footer for the voxam.in public pages (home, blog). Same pattern as the CLAT landing header: VO(X)AM
// wordmark, spaced uppercase links, one accent rule. Workspace accent is blue #5B8DEF; CLAT's is amber #E8C547.
// No client hooks here, so server pages (the blog) can use it as well as the client home page.

import Link from "next/link"
import { ArrowRight } from "lucide-react"
import { GateLink, LiveOnly, PausedOnly } from "./Paused"

export const BLUE = "#5B8DEF"
export const GREY = "#BFBFBF"
export const DIM = "#7A7A7A"

// After sign-in, land in the Workspace (the `next` value also picks the Workspace trial in app/auth/callback/route.ts).
export const LOGIN_HREF = "/login?next=/workspace"

export function Logo() {
  return (
    <Link href="/" className="flex items-baseline gap-3" aria-label="VOXAM">
      <span className="text-lg font-black tracking-[0.15em] text-white">VO<span style={{ color: BLUE }}>X</span>AM</span>
    </Link>
  )
}

// `onHome` makes the section links plain in-page anchors (smooth scroll); elsewhere they point back to the home page.
// `hideActions` drops the log in / get started buttons (the /paused page, where they would only point back at itself).
export function SiteHeader({ onHome = false, hideActions = false }: { onHome?: boolean; hideActions?: boolean }) {
  const base = onHome ? "" : "/"
  return (
    <header className="sticky top-0 z-50 bg-[#0A0A0A]/90 backdrop-blur-xl" style={{ borderBottom: `1px solid ${BLUE}` }}>
      <div className="max-w-[1200px] mx-auto h-14 flex items-center justify-between px-5 md:px-9">
        <div className="flex items-center gap-8">
          <Logo />
          <nav className="hidden md:flex gap-6 text-xs tracking-[0.12em] font-semibold" style={{ color: GREY }}>
            <a href={`${base}#chat`} className="hover:text-white transition-colors">STUDY CHAT</a>
            <a href={`${base}#how-it-works`} className="hover:text-white transition-colors">HOW IT WORKS</a>
            <a href={`${base}#subjects`} className="hover:text-white transition-colors">SUBJECTS</a>
            <Link href="/clat" className="hover:text-white transition-colors">CLAT</Link>
            <Link href="/blog" className="hover:text-white transition-colors">BLOG</Link>
          </nav>
        </div>
        {!hideActions && (
          <div className="flex items-center gap-2 md:gap-3">
            <GateLink href={LOGIN_HREF} hideWhenPaused className="border border-white/25 text-white/85 px-3.5 md:px-4 py-2 rounded-full text-[13px] font-medium hover:border-white/50 hover:text-white transition-colors">
              Log in
            </GateLink>
            <GateLink href={LOGIN_HREF} className="px-4 py-2 rounded-full text-[13px] font-semibold text-white inline-flex items-center gap-1.5 hover:opacity-90 transition-opacity" style={{ background: BLUE }}>
              <span className="hidden sm:inline"><LiveOnly>Get started</LiveOnly><PausedOnly>Ask for access</PausedOnly></span>
              <span className="sm:hidden"><LiveOnly>Start</LiveOnly><PausedOnly>Access</PausedOnly></span> <ArrowRight className="h-3.5 w-3.5" />
            </GateLink>
          </div>
        )}
      </div>
    </header>
  )
}

export function SiteFooter() {
  return (
    <footer className="border-t border-white/[0.08] bg-[#070707]">
      <div className="max-w-[1200px] mx-auto px-5 md:px-9 py-10 flex flex-col md:flex-row md:items-center md:justify-between gap-6">
        <div className="flex items-center gap-5">
          <Logo />
          <span className="text-[12.5px]" style={{ color: DIM }}>© 2026</span>
          <a href="mailto:vasanthan@voxam.in" className="text-[12.5px] hover:text-white transition-colors" style={{ color: DIM }}>vasanthan@voxam.in</a>
        </div>
        <nav className="flex flex-wrap gap-5 text-[12.5px]" style={{ color: GREY }}>
          <Link href="/clat" className="hover:text-white transition-colors">CLAT</Link>
          <Link href="/blog" className="hover:text-white transition-colors">Blog</Link>
          <Link href="/terms" className="hover:text-white transition-colors">Terms</Link>
          <Link href="/privacy" className="hover:text-white transition-colors">Privacy</Link>
          <GateLink href={LOGIN_HREF} hideWhenPaused className="hover:text-white transition-colors">Log in</GateLink>
        </nav>
      </div>
    </footer>
  )
}
