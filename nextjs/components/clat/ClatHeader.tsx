"use client"

/**
 * The CLAT app header: VO(X)AM CLAT logo and the DAILY GK / MOCK / VOICE EXAM / GET PASS nav, amber rule below.
 * Used by the CLAT app shell (app/clat/(app)/layout.tsx) and by the CLAT exam results page, so every logged-in
 * CLAT page starts with the same bar.
 */
import Link from "next/link"
import { usePathname } from "next/navigation"

export function ClatHeader() {
  const pathname = usePathname()
  return (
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
          className={`text-xs tracking-[0.12em] font-semibold transition-colors ${
            pathname?.startsWith("/clat/pre-exam")
              ? "text-[#E8C547]"
              : "text-[#BFBFBF] hover:text-white"
          }`}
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
  )
}
