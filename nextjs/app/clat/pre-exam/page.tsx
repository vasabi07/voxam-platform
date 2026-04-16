"use client"

import { useState, useEffect, useRef } from "react"
import { useRouter } from "next/navigation"
import { createClient } from "@/lib/supabase/client"
import { Button } from "@/components/ui/button"
import { MeshGradientBg } from "@/components/ui/mesh-gradient-bg"
import Link from "next/link"
import {
  Mic,
  MicOff,
  ArrowRight,
  Scale,
  CheckCircle,
  AlertTriangle,
  Loader2,
  Clock,
  FileText,
  Volume2,
} from "lucide-react"
import { toast } from "sonner"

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
  // MAINTENANCE MODE - temporarily disabled while fixing exam agent issues
  return (
    <div className="min-h-screen bg-black text-white flex flex-col items-center justify-center px-6">
      <MeshGradientBg colors={["#000000", "#1a0f00", "#3d2200", "#f59e0b"]} speed={0.3} distortion={0.6} swirl={0.5} veilClassName="bg-black/30" />
      <div className="relative max-w-lg text-center space-y-6">
        <div className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-amber-500/15 border border-amber-500/30 text-sm font-medium text-amber-400">
          <Scale className="h-4 w-4" />
          Beta Exam
        </div>
        <h1 className="text-3xl sm:text-4xl font-bold tracking-tight" style={{ fontFamily: "'Clash Display', sans-serif" }}>We&apos;ll be back soon</h1>
        <p className="text-white/50 text-lg leading-relaxed">We&apos;re making improvements to the CLAT Legal Reasoning exam based on beta feedback. Hang tight.</p>
        <Link href="/clat" className="inline-flex items-center gap-2 text-sm text-amber-400 hover:text-amber-300 transition-colors">Back to CLAT overview</Link>
      </div>
    </div>
  )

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
        // permissions.query not supported in all browsers, try requesting directly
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
        body: JSON.stringify({
          region: "india",
          language: "en",
        }),
      })

      const data: SessionData = await response.json()
      if (data.success) {
        setPrefetchedSession(data)
        console.log("Pre-fetched exam session ready:", data.session_id)
      } else {
        console.warn("Pre-fetch failed:", data.error)
      }
    } catch (err) {
      console.warn("Pre-fetch error (will retry on Start):", err)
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
      // Use pre-fetched session if available, otherwise fetch now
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
          body: JSON.stringify({
            region: "india",
            language: "en",
          }),
        })

        data = await response.json()
      }

      if (!data.success) {
        throw new Error(data.error || "Failed to start exam")
      }

      // Redirect to exam room with all params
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

  if (isAuthenticated === null) {
    return (
      <div className="min-h-screen bg-black flex flex-col items-center justify-center px-6">
        <div className="w-full max-w-md space-y-6 animate-pulse">
          <div className="h-8 w-32 bg-white/10 rounded mx-auto" />
          <div className="h-4 w-48 bg-white/5 rounded mx-auto" />
          <div className="space-y-3 mt-8">
            <div className="h-12 w-full bg-white/10 rounded-lg" />
            <div className="h-12 w-full bg-white/5 rounded-lg" />
          </div>
          <div className="h-11 w-full bg-white/10 rounded-lg mt-4" />
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-black text-white overflow-x-hidden">
      <MeshGradientBg
        colors={["#000000", "#1a0f00", "#3d2200", "#f59e0b"]}
        speed={0.3}
        distortion={0.6}
        swirl={0.5}
        veilClassName="bg-black/30"
      />

      {/* Header */}
      <header className="fixed top-0 z-50 w-full">
        <div className="absolute inset-0 bg-black/60 backdrop-blur-xl border-b border-white/10" />
        <div className="relative container mx-auto flex h-16 items-center justify-between px-6">
          <Link href="/clat" className="flex items-center gap-2">
            <span className="text-xl font-bold tracking-tight text-white" style={{ fontFamily: "'Clash Display', sans-serif" }}>VOXAM</span>
          </Link>
          <span className="text-sm text-amber-400 font-medium">CLAT Legal Reasoning Beta</span>
        </div>
      </header>

      <main className="relative pt-24 pb-16 px-6">
        <div className="max-w-2xl mx-auto space-y-8">
          {/* Title */}
          <div className="text-center space-y-3">
            <div className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-amber-500/15 border border-amber-500/30 text-sm font-medium text-amber-400">
              <Scale className="h-4 w-4" />
              Beta Exam
            </div>
            <h1 className="text-3xl sm:text-4xl font-bold tracking-tight" style={{ fontFamily: "'Clash Display', sans-serif" }}>
              CLAT Legal Reasoning
            </h1>
            <p className="text-white/50 text-lg">
              10-question voice examination with AI proctor
            </p>
          </div>

          {/* Exam Details */}
          <div className="rounded-2xl border border-white/10 bg-white/5 backdrop-blur-sm p-6 space-y-4">
            <h2 className="font-semibold text-lg flex items-center gap-2">
              <FileText className="h-5 w-5 text-amber-400" />
              Exam Format
            </h2>
            <div className="grid grid-cols-2 gap-4 text-sm">
              <div className="p-3 rounded-xl bg-white/5 border border-white/10">
                <div className="text-white/40 mb-1">Questions</div>
                <div className="font-semibold text-lg">10</div>
              </div>
              <div className="p-3 rounded-xl bg-white/5 border border-white/10">
                <div className="text-white/40 mb-1">Duration</div>
                <div className="font-semibold text-lg flex items-center gap-1">
                  <Clock className="h-4 w-4" /> 15 min
                </div>
              </div>
              <div className="p-3 rounded-xl bg-white/5 border border-white/10">
                <div className="text-white/40 mb-1">Format</div>
                <div className="font-semibold">Passage-based MCQ</div>
              </div>
              <div className="p-3 rounded-xl bg-white/5 border border-white/10">
                <div className="text-white/40 mb-1">Topics</div>
                <div className="font-semibold">Constitutional + Criminal</div>
              </div>
            </div>
          </div>

          {/* Instructions */}
          <div className="rounded-2xl border border-white/10 bg-white/5 backdrop-blur-sm p-6 space-y-4">
            <h2 className="font-semibold text-lg flex items-center gap-2">
              <Volume2 className="h-5 w-5 text-amber-400" />
              How It Works
            </h2>
            <div className="space-y-3 text-sm text-white/70">
              {[
                "A legal passage will appear on your screen. Read it carefully, then tell the AI you're ready.",
                "The AI will ask questions about the passage one at a time.",
                "Answer by speaking. Say the option letter (A, B, C, D) and explain your reasoning.",
                "The AI may ask follow-up questions to test your understanding deeper.",
                "After all questions, you'll receive a detailed correction report.",
              ].map((instruction, i) => (
                <div key={i} className="flex items-start gap-3">
                  <span className="shrink-0 w-6 h-6 rounded-full bg-amber-500/20 text-amber-400 flex items-center justify-center text-xs font-bold">
                    {i + 1}
                  </span>
                  <span>{instruction}</span>
                </div>
              ))}
            </div>
          </div>

          {/* Rules */}
          <div className="rounded-2xl border border-amber-500/20 bg-amber-500/5 backdrop-blur-sm p-6 space-y-3">
            <h2 className="font-semibold text-lg flex items-center gap-2">
              <AlertTriangle className="h-5 w-5 text-amber-400" />
              Exam Rules
            </h2>
            <ul className="space-y-2 text-sm text-white/60">
              <li className="flex items-start gap-2">
                <span className="text-amber-400 mt-0.5">-</span>
                This is <span className="text-white font-medium">Exam Mode</span> (strict). The AI will not give hints or reveal answers.
              </li>
              <li className="flex items-start gap-2">
                <span className="text-amber-400 mt-0.5">-</span>
                The exam is timed. It will auto-submit when time runs out.
              </li>
              <li className="flex items-start gap-2">
                <span className="text-amber-400 mt-0.5">-</span>
                Speak clearly. If the AI doesn&apos;t understand, it will ask you to repeat.
              </li>
            </ul>
          </div>

          {/* Mic Check */}
          <div className="rounded-2xl border border-white/10 bg-white/5 backdrop-blur-sm p-6 space-y-4">
            <h2 className="font-semibold text-lg flex items-center gap-2">
              <Mic className="h-5 w-5 text-amber-400" />
              Device Check
            </h2>

            <div className="flex items-center justify-between p-4 rounded-xl bg-white/5 border border-white/10">
              <div className="flex items-center gap-3">
                {micPermission === "granted" ? (
                  <CheckCircle className="h-5 w-5 text-emerald-400" />
                ) : micPermission === "denied" ? (
                  <MicOff className="h-5 w-5 text-red-400" />
                ) : (
                  <Mic className="h-5 w-5 text-white/40" />
                )}
                <div>
                  <div className="font-medium text-sm">
                    {micPermission === "granted" ? "Microphone ready" :
                     micPermission === "denied" ? "Microphone blocked" :
                     "Microphone permission needed"}
                  </div>
                  <div className="text-xs text-white/40">
                    {micPermission === "granted" ? "Your mic is connected and working" :
                     micPermission === "denied" ? "Enable mic in browser settings" :
                     "Click to allow microphone access"}
                  </div>
                </div>
              </div>

              {micPermission !== "granted" && (
                <Button
                  variant="outline"
                  size="sm"
                  onClick={requestMicPermission}
                  className="border-amber-500/30 text-amber-400 hover:bg-amber-500/10"
                >
                  Enable Mic
                </Button>
              )}
            </div>
          </div>

          {/* Start Button */}
          <div className="text-center space-y-3 pt-4">
            <Button
              size="lg"
              onClick={startExam}
              disabled={isStarting || micPermission !== "granted"}
              className="h-14 rounded-full px-10 text-base font-semibold bg-amber-500 hover:bg-amber-600 text-black disabled:opacity-50"
            >
              {isStarting ? (
                <>
                  <Loader2 className="mr-2 h-5 w-5 animate-spin" />
                  Starting Exam...
                </>
              ) : isPrefetching ? (
                <>
                  <Loader2 className="mr-2 h-5 w-5 animate-spin" />
                  Preparing...
                </>
              ) : (
                <>
                  Start Exam
                  <ArrowRight className="ml-2 h-5 w-5" />
                </>
              )}
            </Button>
            {micPermission !== "granted" && (
              <p className="text-xs text-white/30">Enable your microphone to start</p>
            )}
          </div>
        </div>
      </main>
    </div>
  )
}
