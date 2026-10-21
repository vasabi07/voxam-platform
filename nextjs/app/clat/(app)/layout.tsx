"use client"

import { useEffect, useState } from "react"
import { useRouter, usePathname } from "next/navigation"
import { createClient } from "@/lib/supabase/client"
import Link from "next/link"

/**
 * CLAT authenticated shell.
 *
 * Wraps authed CLAT pages (daily GK, analytics, settings — when they exist).
 * Keeps the marketing landing (/clat) and pre-exam (/clat/pre-exam) outside
 * this route group so they keep their own layout/metadata.
 *
 * Auth check mirrors /clat/pre-exam/page.tsx: Supabase getSession → redirect.
 */
export default function CLATAppLayout({
  children,
}: {
  children: React.ReactNode
}) {
  const router = useRouter()
  const pathname = usePathname()
  const [ready, setReady] = useState(false)

  useEffect(() => {
    const check = async () => {
      const supabase = createClient()
      const {
        data: { session },
      } = await supabase.auth.getSession()
      if (!session) {
        router.push(`/login?next=${encodeURIComponent(pathname || "/clat")}`)
        return
      }
      setReady(true)
    }
    check()
  }, [router, pathname])

  if (!ready) {
    return (
      <div className="flex h-screen items-center justify-center bg-[#0A0A0A]">
        <div className="flex flex-col items-center gap-4">
          <div className="h-8 w-8 animate-spin rounded-full border-2 border-[#E8C547] border-t-transparent" />
          <span
            className="text-sm tracking-[0.2em] text-[#BFBFBF]"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            LOADING
          </span>
        </div>
      </div>
    )
  }

  return (
    <div className="flex h-screen w-full flex-col bg-[#0A0A0A] text-white overflow-hidden">
      {/* Top bar — matches the Remotion card header aesthetic */}
      <header className="flex items-center justify-between border-b border-[#E8C547] px-5 py-3">
        <Link href="/clat" className="flex items-baseline gap-3">
          <span
            className="text-lg font-black tracking-[0.15em] text-white"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            VO<span className="text-[#E8C547]">X</span>AM
          </span>
          <span
            className="text-xs tracking-[0.2em] text-[#BFBFBF] font-medium"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            CLAT
          </span>
        </Link>

        <nav className="flex items-center gap-6">
          <Link
            href="/clat/daily"
            className={`text-xs tracking-[0.12em] font-semibold transition-colors ${
              pathname?.startsWith("/clat/daily")
                ? "text-[#E8C547]"
                : "text-[#BFBFBF] hover:text-white"
            }`}
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            DAILY GK
          </Link>
          <Link
            href="/clat/mock"
            className={`text-xs tracking-[0.12em] font-semibold transition-colors ${
              pathname?.startsWith("/clat/mock")
                ? "text-[#E8C547]"
                : "text-[#BFBFBF] hover:text-white"
            }`}
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            MOCK
          </Link>
          <Link
            href="/clat/pre-exam"
            className="text-xs tracking-[0.12em] font-semibold text-[#BFBFBF] hover:text-white transition-colors"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            VOICE EXAM
          </Link>
          <Link
            href="/clat/pricing"
            className={`text-xs tracking-[0.12em] font-semibold transition-colors ${
              pathname?.startsWith("/clat/pricing")
                ? "text-[#E8C547]"
                : "text-[#BFBFBF] hover:text-[#E8C547]"
            }`}
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            GET PASS
          </Link>
        </nav>
      </header>

      <main className="flex-1 min-h-0 overflow-auto">{children}</main>
    </div>
  )
}
