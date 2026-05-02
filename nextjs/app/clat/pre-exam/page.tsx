"use client"

import { useState, useEffect, useRef } from "react"
import { useRouter } from "next/navigation"
import { createClient } from "@/lib/supabase/client"
import Link from "next/link"
import { Source_Serif_4, JetBrains_Mono } from "next/font/google"
import {
  Mic,
  MicOff,
  ArrowRight,
  Scale,
  CheckCircle,
  AlertTriangle,
  Loader2,
} from "lucide-react"
import { toast } from "sonner"

const serif = Source_Serif_4({
  subsets: ["latin"],
  weight: ["400", "500"],
  style: ["normal", "italic"],
  variable: "--font-serif-pre",
  display: "swap",
})

const mono = JetBrains_Mono({
  subsets: ["latin"],
  weight: ["400", "500"],
  variable: "--font-mono-pre",
  display: "swap",
})

const clash: React.CSSProperties = { fontFamily: "'Clash Display', sans-serif" }
const serifFont: React.CSSProperties = { fontFamily: "var(--font-serif-pre), Georgia, serif" }
const monoFont: React.CSSProperties = { fontFamily: "var(--font-mono-pre), monospace" }

interface SessionData {
  success: boolean
  room_name: string
  token: string
  livekit_url: string
  session_id: string
  qp_id: string
  thread_id: string
  duration: number
  mode: string
  error?: string
}

export default function CLATPreExamPage() {
  const router = useRouter()
  const [isAuthenticated, setIsAuthenticated] = useState<boolean | null>(null)
  const [micPermission, setMicPermission] = useState<"granted" | "denied" | "prompt" | "checking">("checking")
  const [isStarting, setIsStarting] = useState(false)
  const [prefetchedSession, setPrefetchedSession] = useState<SessionData | null>(null)
  const [isPrefetching, setIsPrefetching] = useState(false)
  const prefetchAttempted = useRef(false)

  // Check auth on mount
  useEffect(() => {
    const checkAuth = async () => {
      const supabase = createClient()
      const { data: { session } } = await supabase.auth.getSession()
      if (!session) {
        router.push("/login?next=/clat/pre-exam")
        return
      }
      setIsAuthenticated(true)
    }
    checkAuth()
  }, [router])

  // Check mic permission on mount
  useEffect(() => {
    const checkMic = async () => {
      try {
        const result = await navigator.permissions.query({ name: "microphone" as PermissionName })
        setMicPermission(result.state as "granted" | "denied" | "prompt")
        result.onchange = () => {
          setMicPermission(result.state as "granted" | "denied" | "prompt")
        }
      } catch {
        setMicPermission("prompt")
      }
    }
    checkMic()
  }, [])

  // Pre-fetch session once auth + mic are ready
  useEffect(() => {
    if (isAuthenticated && micPermission === "granted" && !prefetchAttempted.current && !prefetchedSession) {
      prefetchAttempted.current = true
      prefetchSession()
    }
  }, [isAuthenticated, micPermission])

  const prefetchSession = async () => {
    setIsPrefetching(true)
    try {
      const supabase = createClient()
      const { data: { session } } = await supabase.auth.getSession()
      if (!session?.access_token) return

      const apiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
      const response = await fetch(`${apiUrl}/start-clat-beta-exam`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${session.access_token}`,
        },
        body: JSON.stringify({ region: "india", language: "en" }),
      })

      const data: SessionData = await response.json()
      if (data.success) {
        setPrefetchedSession(data)
      }
    } catch (err) {
      console.warn("Pre-fetch error:", err)
    } finally {
      setIsPrefetching(false)
    }
  }

  const requestMicPermission = async () => {
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true })
      stream.getTracks().forEach(track => track.stop())
      setMicPermission("granted")
    } catch {
      setMicPermission("denied")
      toast.error("Microphone access denied", {
        description: "Please allow microphone access in your browser settings to take the exam.",
      })
    }
  }

  const startExam = async () => {
    if (micPermission !== "granted") {
      toast.error("Microphone required", {
        description: "Please enable your microphone before starting the exam.",
      })
      return
    }

    setIsStarting(true)

    try {
      let data: SessionData
      if (prefetchedSession) {
        data = prefetchedSession
      } else {
        const supabase = createClient()
        const { data: { session } } = await supabase.auth.getSession()

        if (!session?.access_token) {
          router.push("/login?next=/clat/pre-exam")
          return
        }

        const apiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
        const response = await fetch(`${apiUrl}/start-clat-beta-exam`, {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            "Authorization": `Bearer ${session.access_token}`,
          },
          body: JSON.stringify({ region: "india", language: "en" }),
        })

        data = await response.json()
      }

      if (!data.success) {
        throw new Error(data.error || "Failed to start exam")
      }

      const params = new URLSearchParams({
        room: data.room_name,
        token: data.token,
        url: data.livekit_url,
        session_id: data.session_id,
        qp_id: data.qp_id,
        thread_id: data.thread_id,
        duration: String(data.duration),
        mode: data.mode,
        language: "en",
        clat: "true",
      })

      router.push(`/authenticated/exam?${params.toString()}`)
    } catch (err) {
      console.error("Error starting CLAT beta exam:", err)
      toast.error("Failed to start exam", {
        description: err instanceof Error ? err.message : "Please try again.",
      })
      setIsStarting(false)
    }
  }

  // Loading skeleton
  if (isAuthenticated === null) {
    return (
      <div className="min-h-screen bg-[#0a0a0b] flex flex-col items-center justify-center px-5">
        <div className="w-full max-w-md space-y-6 animate-pulse">
          <div className="h-8 w-32 bg-white/10 rounded mx-auto" />
          <div className="h-4 w-48 bg-white/5 rounded mx-auto" />
          <div className="space-y-3 mt-8">
            <div className="h-12 w-full bg-white/10 rounded-lg" />
            <div className="h-12 w-full bg-white/5 rounded-lg" />
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className={`${serif.variable} ${mono.variable} min-h-screen bg-[#0a0a0b] text-white overflow-x-hidden`}>

      {/* Header */}
      <header className="sticky top-0 z-50 border-b border-white/[0.08] bg-[#0a0a0b]/80 backdrop-blur-xl">
        <div className="max-w-[1200px] mx-auto h-14 flex items-center justify-between px-5">
          <Link href="/clat" className="text-[17px] font-semibold tracking-tight" style={clash}>VOXAM</Link>
          <span className="text-[12px] text-amber-400 font-medium">CLAT Legal Reasoning · Beta</span>
        </div>
      </header>

      <main className="max-w-[560px] mx-auto px-5 py-10 md:py-12">

        {/* Title */}
        <span className="inline-flex items-center gap-1.5 px-2.5 py-1 rounded-full bg-amber-500/10 border border-amber-500/25 text-amber-400 text-[11px] font-medium">
          <Scale className="h-[13px] w-[13px]" /> Beta Exam
        </span>
        <h1 className="text-[32px] md:text-[42px] font-semibold tracking-tight leading-tight mt-4" style={clash}>
          CLAT Legal Reasoning
        </h1>
        <p className="text-[14px] md:text-[16px] text-white/60 italic mt-2" style={serifFont}>
          10 questions &middot; voice examination &middot; AI proctor
        </p>

        {/* Exam Details Grid */}
        <div className="grid grid-cols-2 gap-2 mt-8">
          {[
            ["Questions", "10"],
            ["Duration", "15 min"],
            ["Format", "Passage · MCQ"],
            ["Topics", "Constitutional + Criminal"],
          ].map(([k, v]) => (
            <div key={k} className="px-4 py-3.5 border border-white/[0.08] rounded-md bg-white/[0.025]">
              <div className="text-[10.5px] text-white/40 uppercase tracking-[0.14em]">{k}</div>
              <div className="text-[15px] md:text-[17px] font-medium mt-1" style={monoFont}>{v}</div>
            </div>
          ))}
        </div>

        {/* How it works */}
        <div className="mt-6 px-5 py-5 border border-white/[0.08] rounded-md bg-white/[0.025]">
          <div className="text-[9.5px] md:text-[10.5px] font-semibold tracking-[0.18em] uppercase text-white/50 mb-3.5">How it works</div>
          {[
            "A legal passage appears. Read it, then tell the AI you're ready.",
            "The AI asks questions one at a time. You answer by speaking.",
            "Say the option letter (A/B/C/D) and explain your reasoning.",
            "Follow-ups will twist the facts. Answer what the principle requires.",
            "After 10 questions, you get a detailed correction report.",
          ].map((t, i) => (
            <div key={i} className={`flex gap-3 py-2.5 ${i > 0 ? "border-t border-dashed border-white/[0.08]" : ""}`}>
              <span className="text-[10.5px] text-amber-400 w-5 shrink-0" style={monoFont}>0{i + 1}</span>
              <span className="text-[12.5px] md:text-[13.5px] leading-relaxed text-white/75">{t}</span>
            </div>
          ))}
        </div>

        {/* Exam mode warning */}
        <div className="mt-4 px-5 py-4 bg-amber-500/[0.04] border border-amber-500/20 rounded-md">
          <div className="flex items-center gap-2 text-[11.5px] md:text-[12px] text-amber-400 font-medium mb-2">
            <AlertTriangle className="h-[14px] w-[14px]" /> Exam mode - strict
          </div>
          <ul className="ml-0 text-[11.5px] md:text-[12.5px] leading-relaxed text-white/65 space-y-1">
            <li className="flex items-start gap-2"><span className="text-amber-400 mt-0.5">-</span> The AI will not hint or reveal answers.</li>
            <li className="flex items-start gap-2"><span className="text-amber-400 mt-0.5">-</span> Timer auto-submits at 00:00.</li>
            <li className="flex items-start gap-2"><span className="text-amber-400 mt-0.5">-</span> Speak clearly. The AI will ask you to repeat if unclear.</li>
          </ul>
        </div>

        {/* Mic check */}
        <div className="mt-4 px-4 py-4 border border-white/[0.08] rounded-md bg-white/[0.025] flex items-center gap-3">
          <div className={`w-9 h-9 rounded-lg flex items-center justify-center shrink-0 ${
            micPermission === "granted"
              ? "bg-emerald-400/10 border border-emerald-400/30 text-emerald-400"
              : micPermission === "denied"
              ? "bg-red-400/10 border border-red-400/30 text-red-400"
              : "bg-white/[0.06] border border-white/[0.08] text-white/50"
          }`}>
            {micPermission === "granted" ? <CheckCircle className="h-4 w-4" /> :
             micPermission === "denied" ? <MicOff className="h-4 w-4" /> :
             <Mic className="h-4 w-4" />}
          </div>
          <div className="flex-1 min-w-0">
            <div className="text-[13px] md:text-[13.5px] font-medium">
              {micPermission === "granted" ? "Microphone ready" :
               micPermission === "denied" ? "Microphone blocked" :
               "Microphone permission needed"}
            </div>
            <div className="text-[10.5px] md:text-[11.5px] text-white/45">
              {micPermission === "granted" ? "Input detected" :
               micPermission === "denied" ? "Enable mic in browser settings" :
               "Click to allow microphone access"}
            </div>
          </div>
          {micPermission === "granted" && (
            <div className="flex gap-[2px] items-center h-4">
              {[0.3, 0.7, 0.4, 0.9, 0.5, 0.2].map((h, i) => (
                <div key={i} className="w-[2px] rounded-sm bg-emerald-400" style={{ height: `${h * 14}px` }} />
              ))}
            </div>
          )}
          {micPermission !== "granted" && micPermission !== "checking" && (
            <button
              onClick={requestMicPermission}
              className="text-[11px] text-amber-400 font-medium px-3 py-1.5 rounded-md border border-amber-500/30 hover:bg-amber-500/10 transition-colors shrink-0"
            >
              Enable Mic
            </button>
          )}
        </div>

        {/* Start button */}
        <div className="mt-8 text-center">
          <button
            onClick={startExam}
            disabled={isStarting || micPermission !== "granted"}
            className="bg-amber-500 text-[#0a0a0b] px-8 py-3.5 rounded-full text-[14px] font-semibold inline-flex items-center gap-1.5 hover:bg-amber-400 transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
          >
            {isStarting ? (
              <><Loader2 className="h-[18px] w-[18px] animate-spin" /> Starting Exam...</>
            ) : isPrefetching ? (
              <><Loader2 className="h-[18px] w-[18px] animate-spin" /> Preparing...</>
            ) : (
              <>Start Exam <ArrowRight className="h-[14px] w-[14px]" /></>
            )}
          </button>
          {micPermission !== "granted" && (
            <p className="text-[11px] text-white/30 mt-2.5">Enable your microphone to start</p>
          )}
          <p className="text-[11px] text-white/40 italic mt-2" style={serifFont}>
            Once you start, the timer begins and can&apos;t be paused.
          </p>
        </div>
      </main>
    </div>
  )
}
