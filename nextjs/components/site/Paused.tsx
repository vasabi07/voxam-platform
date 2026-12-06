"use client"

// Pause state for the public pages. BACKEND_PAUSED=true (Vercel environment variable, then redeploy) is read once in
// app/layout.tsx and handed down through this context, so client pages can swap login and exam buttons for
// "Ask for access" without each reading the environment. middleware.ts is what actually blocks the app routes; this
// file only makes the landing pages say so before anyone clicks. See docs/topics/deployment_notes.html section 11.

import { createContext, useContext } from "react"
import Link from "next/link"
import { usePathname } from "next/navigation"

export const ACCESS_EMAIL = "you@example.com"

const PausedContext = createContext(false)

export function PausedProvider({ paused, children }: { paused: boolean; children: React.ReactNode }) {
  return <PausedContext.Provider value={paused}>{children}</PausedContext.Provider>
}

export function usePaused() {
  return useContext(PausedContext)
}

/** Renders its children only while the app is live. */
export function LiveOnly({ children }: { children: React.ReactNode }) {
  return usePaused() ? null : <>{children}</>
}

/** Renders its children only while the app is paused. */
export function PausedOnly({ children }: { children: React.ReactNode }) {
  return usePaused() ? <>{children}</> : null
}

type GateLinkProps = {
  href: string
  className?: string
  style?: React.CSSProperties
  children: React.ReactNode
  /** Content to show while paused; defaults to the normal children. */
  pausedChildren?: React.ReactNode
  /** Drop the link entirely while paused (log in, sign up). */
  hideWhenPaused?: boolean
}

/** A link into the app. While paused it goes to /paused instead, or disappears. */
export function GateLink({ href, className, style, children, pausedChildren, hideWhenPaused = false }: GateLinkProps) {
  const paused = usePaused()
  if (!paused) return <Link href={href} className={className} style={style}>{children}</Link>
  if (hideWhenPaused) return null
  return <Link href="/paused" className={className} style={style}>{pausedChildren ?? children}</Link>
}

/** Thin notice above every public page while paused. Not shown on /paused itself, which says the same in full. */
export function PausedBar() {
  const paused = usePaused()
  const pathname = usePathname()
  if (!paused || pathname === "/paused") return null
  return (
    <div className="bg-[#16161A] border-b border-white/[0.10] text-center text-[12.5px] leading-snug text-white/75 px-4 py-2.5">
      The app is switched off to keep costs down, so there is no log in for now. The replays and pages here show real
      sessions.{" "}
      <Link href="/paused" className="text-white underline underline-offset-4 decoration-1">Ask for access</Link>
    </div>
  )
}
