"use client"

import { useEffect, useState } from "react"
import { useRouter, usePathname } from "next/navigation"
import { createClient } from "@/lib/supabase/client"
import { ClatHeader } from "@/components/clat/ClatHeader"

/**
 * CLAT authenticated shell.
 *
 * Wraps authed CLAT pages (daily GK, analytics, settings — when they exist).
 * The voice pre-exam (/clat/pre-exam) lives in this group too, so it has the
 * same header and nav. The marketing landing (/clat) stays outside (no login).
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
    <div className="theme-clat flex h-screen w-full flex-col bg-[#0A0A0A] text-white overflow-hidden">
      {/* Top bar — matches the Remotion card header aesthetic */}
      <ClatHeader />

      <main className="flex-1 min-h-0 overflow-auto">{children}</main>
    </div>
  )
}
