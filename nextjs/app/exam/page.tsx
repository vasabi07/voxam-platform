"use client"

import React, { useState, useEffect, useRef, Suspense } from "react"
import { useSearchParams, useRouter } from "next/navigation"
import { LiveKitRoom, RoomAudioRenderer, useVoiceAssistant, useLocalParticipant, useRemoteParticipants, useDataChannel, useRoomContext } from "@livekit/components-react"
import "@livekit/components-styles"
import { Room } from "livekit-client"
import { v4 as uuidv4 } from "uuid"
import { Source_Serif_4 } from "next/font/google"
import { createClient } from "@/lib/supabase/client"
import { Button } from "@/components/ui/button"
import { ScrollArea } from "@/components/ui/scroll-area"
// Tabs removed - mobile uses collapsible passage instead
import {
  Mic,
  MicOff,
  PhoneOff,
  Loader2,
  AlertTriangle,
  Clock,
  BookOpen,
  Check,
  Maximize2,
  X,
} from "lucide-react"
import { toast } from "sonner"
import { cn } from "@/lib/utils"

const serifFont = Source_Serif_4({
  subsets: ["latin"],
  weight: ["400", "600"],
  variable: "--font-serif-passage",
})

interface ExamSessionResponse {
  success: boolean
  room_name: string
  token: string
  livekit_url: string
  qp_id: string
  thread_id: string
  session_id: string
  mode: string
  image_urls?: string[]
  message?: string
  error?: string
}

/**
 * Question image renderer used in both desktop and mobile question panes.
 *
 * The image renders ABOVE the question text on purpose: questions for
 * image-bearing content begin with an orienting sentence ("The diagram
 * shows...") and we want the student looking at the figure while that
 * clause is being TTS'd, not after.
 *
 * Click/tap to open a fullscreen modal for detail viewing — important for
 * dense diagrams where the inline render is too small to read labels.
 *
 * No on-screen caption: image_description is the LLM's multimodal scratch
 * pad, not student-facing text. The orienting clause inside question.text
 * already describes the figure for the student.
 */
function QuestionImage({ url, variant }: {
  url: string
  variant: "desktop" | "mobile"
}) {
  const [expanded, setExpanded] = useState(false)
  const [errored, setErrored] = useState(false)
  const [loaded, setLoaded] = useState(false)

  // Close modal on Escape
  useEffect(() => {
    if (!expanded) return
    const onKey = (e: KeyboardEvent) => { if (e.key === "Escape") setExpanded(false) }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [expanded])

  if (errored) {
    return (
      <div className="my-4 p-4 rounded-lg border border-zinc-800 bg-zinc-900/40 text-[12.5px] text-zinc-400">
        Image unavailable
      </div>
    )
  }

  const heightClass = variant === "desktop"
    ? "max-h-[min(50vh,440px)]"
    : "max-h-[min(40vh,320px)]"

  return (
    <>
      <div className={cn("my-5", variant === "mobile" ? "-mx-1" : "")}>
        <button
          type="button"
          onClick={() => setExpanded(true)}
          aria-label="Expand image"
          className={cn(
            "group relative block w-full overflow-hidden rounded-lg border border-zinc-800 bg-zinc-900/40",
            "hover:border-zinc-700 transition-colors cursor-zoom-in"
          )}
        >
          {!loaded && (
            <div className={cn("w-full animate-pulse bg-zinc-900",
              variant === "desktop" ? "h-64" : "h-44")} />
          )}
          <img
            src={url}
            alt="Question image"
            onLoad={() => setLoaded(true)}
            onError={() => setErrored(true)}
            className={cn(
              "w-full object-contain bg-black/20",
              heightClass,
              loaded ? "block" : "hidden"
            )}
          />
          {loaded && (
            <span className="absolute top-2 right-2 inline-flex items-center gap-1 rounded-md bg-black/60 backdrop-blur px-1.5 py-1 text-[10px] text-white/80 opacity-0 group-hover:opacity-100 transition-opacity">
              <Maximize2 className="h-3 w-3" />
              <span className="hidden sm:inline">Tap to expand</span>
            </span>
          )}
        </button>
      </div>

      {expanded && (
        <div
          role="dialog"
          aria-modal="true"
          aria-label="Question image fullscreen"
          onClick={() => setExpanded(false)}
          className="fixed inset-0 z-[100] bg-black/95 flex items-center justify-center p-4"
        >
          <button
            type="button"
            onClick={(e) => { e.stopPropagation(); setExpanded(false) }}
            aria-label="Close fullscreen image"
            className="absolute top-4 right-4 inline-flex items-center justify-center w-10 h-10 rounded-full bg-white/10 hover:bg-white/20 text-white transition-colors"
          >
            <X className="h-5 w-5" />
          </button>
          <img
            src={url}
            alt="Question image"
            onClick={(e) => e.stopPropagation()}
            className="max-w-[95vw] max-h-[85vh] object-contain"
          />
        </div>
      )}
    </>
  )
}

/**
 * Locate `snippet` inside `passage`, tolerating case, whitespace, and
 * punctuation drift. Normalizes both sides (lowercase alphanumerics +
 * collapsed single-space) while keeping a map back to original passage
 * indices so the returned range wraps the original un-normalized text.
 *
 * Returns null on no match — caller renders the passage unhighlighted
 * (silent fail: audio still works, worst case is today's UX).
 */
function findSnippetRange(passage: string, snippet: string): { start: number; end: number } | null {
  if (!passage || !snippet) return null

  let norm = ""
  const map: number[] = []
  for (let i = 0; i < passage.length; i++) {
    const c = passage[i].toLowerCase()
    if (/[a-z0-9]/.test(c)) {
      norm += c
      map.push(i)
    } else if (/\s/.test(c) && norm.slice(-1) !== " ") {
      norm += " "
      map.push(i)
    }
  }

  const needle = snippet
    .toLowerCase()
    .replace(/[^a-z0-9\s]/g, "")
    .replace(/\s+/g, " ")
    .trim()
  if (!needle) return null

  const hit = norm.indexOf(needle)
  if (hit === -1) return null

  return { start: map[hit], end: map[hit + needle.length - 1] + 1 }
}

function PassageText({
  text,
  highlight,
  className,
}: {
  text: string
  highlight?: string | null
  className?: string
}) {
  const range = highlight ? findSnippetRange(text, highlight) : null
  if (!range) return <div className={className}>{text}</div>
  return (
    <div className={className}>
      {text.slice(0, range.start)}
      <mark className="bg-amber-400/25 text-white rounded-[3px] px-0.5 py-px ring-1 ring-amber-400/30">
        {text.slice(range.start, range.end)}
      </mark>
      {text.slice(range.end)}
    </div>
  )
}

const ExamPage = () => {
  const router = useRouter()
  const [examStarted, setExamStarted] = useState(false)
  const [sessionInfo, setSessionInfo] = useState<ExamSessionResponse | null>(null)
  const [examMode, setExamMode] = useState<"exam" | "learn">("exam")
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [isMounted, setIsMounted] = useState(false)
  const [timeRemaining, setTimeRemaining] = useState<number | null>(null) // seconds
  const [timerStarted, setTimerStarted] = useState(false) // only start when first question arrives
  const [examDuration, setExamDuration] = useState<number>(60) // minutes
  const [warningsShown, setWarningsShown] = useState<Set<string>>(new Set())
  const [isEnding, setIsEnding] = useState(false)
  const [isDisconnected, setIsDisconnected] = useState(false)
  const searchParams = useSearchParams()

  // Create room instance with optimizations
  const [room] = useState(() => new Room({
    adaptiveStream: true,
    dynacast: true,
  }))

  // Guard against double-firing endExam (onDisconnected callback + manual call)
  const isEndingRef = useRef(false)
  const isClatRef = useRef(false)

  // For demo purposes - in production these come from your app state
  const qpId = "qp1"
  const [threadId] = useState(() => `session_${uuidv4()}`)

  useEffect(() => {
    setIsMounted(true)

    const roomName = searchParams.get("room")
    const token = searchParams.get("token")
    const url = searchParams.get("url")
    const qpIdParam = searchParams.get("qp_id")
    const threadIdParam = searchParams.get("thread_id")
    const sessionIdParam = searchParams.get("session_id")
    const durationParam = searchParams.get("duration")
    const modeParam = searchParams.get("mode")
    const productParam = searchParams.get("product")

    if (productParam === "CLAT") isClatRef.current = true

    // Set duration and mode from URL params
    if (durationParam) {
      const mins = parseInt(durationParam)
      if (!isNaN(mins) && mins > 0) {
        setExamDuration(mins)
        setTimeRemaining(mins * 60) // Convert to seconds
      }
    }
    if (modeParam === "exam" || modeParam === "learn") {
      setExamMode(modeParam)
    }

    if (roomName && token && url) {
      setSessionInfo({
        success: true,
        room_name: roomName,
        token: token,
        livekit_url: url,
        qp_id: qpIdParam || "unknown",
        thread_id: threadIdParam || "unknown",
        session_id: sessionIdParam || "unknown",
        mode: modeParam || "exam"
      })
      setExamStarted(true)
    }
  }, [searchParams])

  // Countdown timer effect - only starts when first question is presented
  useEffect(() => {
    if (!examStarted || !timerStarted || timeRemaining === null || examMode === "learn" || isClatRef.current) return

    const interval = setInterval(() => {
      setTimeRemaining(prev => {
        if (prev === null || prev <= 0) {
          clearInterval(interval)
          return 0
        }
        return prev - 1
      })
    }, 1000)

    return () => clearInterval(interval)
  }, [examStarted, examMode, timerStarted])

  // Time-up notifications and auto-submit
  useEffect(() => {
    if (!examStarted || timeRemaining === null || examMode === "learn" || isClatRef.current) return

    // 5 minute warning
    if (timeRemaining === 300 && !warningsShown.has("5min")) {
      setWarningsShown(prev => new Set(prev).add("5min"))
      toast.warning("5 minutes remaining", {
        description: "Start wrapping up your answers.",
        icon: <Clock className="h-4 w-4" />,
        duration: 5000,
      })
    }

    // 1 minute warning
    if (timeRemaining === 60 && !warningsShown.has("1min")) {
      setWarningsShown(prev => new Set(prev).add("1min"))
      toast.warning("1 minute remaining!", {
        description: "Exam will auto-submit soon.",
        icon: <AlertTriangle className="h-4 w-4" />,
        duration: 5000,
      })
    }

    // 30 second warning
    if (timeRemaining === 30 && !warningsShown.has("30sec")) {
      setWarningsShown(prev => new Set(prev).add("30sec"))
      toast.error("30 seconds remaining!", {
        description: "Your exam will be submitted automatically.",
        duration: 5000,
      })
    }

    // Time's up - auto submit
    if (timeRemaining === 0 && !warningsShown.has("timeup")) {
      setWarningsShown(prev => new Set(prev).add("timeup"))
      toast.error("Time's up!", {
        description: "Your exam has been automatically submitted.",
        duration: 8000,
      })
      // Trigger end exam - give a small delay for toast to show
      setTimeout(() => {
        endExam()
      }, 1500)
    }
  }, [timeRemaining, examStarted, examMode, warningsShown])

  if (!isMounted) return null

  const startExam = async () => {
    setIsLoading(true)
    setError(null)

    try {
      // Fetch user's stored region for TTS routing
      let userRegion = "india"
      try {
        const regionResponse = await fetch("/api/user/region")
        if (regionResponse.ok) {
          const regionData = await regionResponse.json()
          userRegion = regionData.region || "india"
        }
      } catch (err) {
        console.warn("Could not fetch user region, using default:", err)
      }

      // Get auth token
      const supabase = createClient()
      const { data: { session } } = await supabase.auth.getSession()
      if (!session?.access_token) {
        throw new Error("Not authenticated")
      }

      const apiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
      const response = await fetch(`${apiUrl}/start-exam-session`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "Authorization": `Bearer ${session.access_token}`
        },
        body: JSON.stringify({
          qp_id: qpId,
          thread_id: threadId,
          mode: examMode,
          region: userRegion,  // Pass user's stored region for TTS
        }),
      })

      const data: ExamSessionResponse = await response.json()

      if (!data.success) {
        throw new Error(data.error || "Failed to start exam session")
      }

      // Pre-fetch question images so they render instantly
      if (data.image_urls?.length) {
        data.image_urls.forEach((url: string) => {
          const img = new Image()
          img.src = url
        })
      }

      setSessionInfo(data)
      setExamStarted(true)
    } catch (err) {
      console.error("❌ Error starting exam:", err)
      setError(err instanceof Error ? err.message : "Failed to start exam")
    } finally {
      setIsLoading(false)
    }
  }

  const endExam = async () => {
    // Guard against double-firing (onDisconnected callback + manual call)
    if (isEndingRef.current) return
    isEndingRef.current = true
    setIsEnding(true)

    // Call /end-exam API to trigger correction + credit deduction
    if (sessionInfo?.session_id && sessionInfo.session_id !== "unknown") {
      try {
        const supabase = createClient()
        const { data: { session } } = await supabase.auth.getSession()

        if (session?.access_token) {
          const apiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
          const response = await fetch(`${apiUrl}/end-exam`, {
            method: "POST",
            headers: {
              "Content-Type": "application/json",
              "Authorization": `Bearer ${session.access_token}`
            },
            body: JSON.stringify({
              session_id: sessionInfo.session_id,
              thread_id: sessionInfo.thread_id,
              qp_id: sessionInfo.qp_id,
            }),
          })

          if (!response.ok) {
            throw new Error(`Server error: ${response.status}`)
          }

          const data = await response.json()
          if (data.error) {
            throw new Error(data.error)
          }
        }
      } catch (err) {
        console.error("Error calling /end-exam:", err)
        toast.error("Failed to submit exam", {
          description: "Please try again. Your progress is saved.",
          duration: 5000,
        })
        // Reset guards so user can retry
        isEndingRef.current = false
        setIsEnding(false)
        return
      }
    }

    // Success - show toast, disconnect, navigate
    toast.success(examMode === "exam" ? "Exam submitted!" : "Session ended!", {
      description: examMode === "exam" ? "Your answers have been recorded." : "Your learning session has ended."
    })

    room.disconnect()

    // Redirect to results page if we have a valid session ID
    if (sessionInfo?.session_id && sessionInfo.session_id !== "unknown") {
      const resultsUrl = `/exam/${sessionInfo.session_id}/results`
      router.push(resultsUrl)
    } else {
      setExamStarted(false)
      setSessionInfo(null)
    }
  }

  const handleDisconnect = () => {
    // Don't end exam on disconnect - show reconnecting state
    // Only ignore if user already initiated end
    if (isEndingRef.current) return
    setIsDisconnected(true)
  }

  return (
    <div className={cn(serifFont.variable, "relative flex w-full flex-col overflow-hidden bg-zinc-950 text-zinc-100 selection:bg-zinc-700/40")} style={{ height: "100dvh" }}>

      {!examStarted ? (
        <div className="flex-1 flex items-center justify-center p-4 md:p-8">
          <div className="flex flex-col items-center justify-center gap-8">
            <div className="text-center space-y-3">
              <h1 className="text-3xl font-semibold tracking-tight text-zinc-100" style={{ fontFamily: "'Clash Display', sans-serif" }}>VOXAM</h1>
              <p className="text-sm text-zinc-500">
                {examMode === "exam" ? "Timed examination" : "Interactive learning"}
              </p>
            </div>

            {error && (
              <div className="text-red-400 text-sm px-4 py-2 rounded-lg bg-red-500/5 border border-red-500/10">
                {error}
              </div>
            )}

            <div className="flex flex-col gap-5 items-center">
              <div className="flex items-center gap-1 p-1 rounded-lg bg-zinc-900 border border-zinc-800">
                <button
                  onClick={() => setExamMode("exam")}
                  className={cn("px-4 py-1.5 rounded-md text-sm font-medium transition-colors", examMode === "exam" ? "bg-zinc-100 text-zinc-900" : "text-zinc-500 hover:text-zinc-300")}
                >
                  Exam
                </button>
                <button
                  onClick={() => setExamMode("learn")}
                  className={cn("px-4 py-1.5 rounded-md text-sm font-medium transition-colors", examMode === "learn" ? "bg-zinc-100 text-zinc-900" : "text-zinc-500 hover:text-zinc-300")}
                >
                  Learn
                </button>
              </div>

              <Button
                onClick={startExam}
                disabled={isLoading}
                className="rounded-lg px-8 h-11 text-sm font-medium bg-zinc-100 text-zinc-900 hover:bg-zinc-200"
              >
                {isLoading ? (
                  <>
                    <Loader2 className="mr-2 h-4 w-4 animate-spin" />
                    Connecting...
                  </>
                ) : (
                  "Start Session"
                )}
              </Button>
            </div>
          </div>
        </div>
      ) : (
        // Active Exam Room
        sessionInfo && (
          <LiveKitRoom
              room={room}
              serverUrl={sessionInfo.livekit_url}
              token={sessionInfo.token}
              connect={true}
              audio={true}
              video={false}
              onDisconnected={handleDisconnect}
              className="flex-1 flex flex-col h-full"
            >
              <ExamRoomContent
                examMode={examMode}
                onEndExam={endExam}
                onTimerStart={() => setTimerStarted(true)}
                timeRemaining={timeRemaining}
                examDuration={examDuration}
                isEnding={isEnding}
                isDisconnected={isDisconnected}
                onReconnected={() => setIsDisconnected(false)}
                isClat={isClatRef.current}
              />
              <RoomAudioRenderer />
            </LiveKitRoom>
        )
      )}
    </div>
  )
}

function ExamRoomContent({
  examMode,
  onEndExam,
  onTimerStart,
  timeRemaining,
  examDuration,
  isEnding,
  isDisconnected,
  onReconnected,
  isClat,
}: {
  examMode: "exam" | "learn"
  onEndExam: () => void
  onTimerStart: () => void
  timeRemaining: number | null
  examDuration: number
  isEnding: boolean
  isDisconnected: boolean
  onReconnected: () => void
  isClat?: boolean
}) {
  // Track elapsed time for CLAT count-up timer
  const [elapsedSeconds, setElapsedSeconds] = useState(0)
  const [timerActive, setTimerActive] = useState(false)

  useEffect(() => {
    if (!timerActive || !isClat) return
    const interval = setInterval(() => {
      setElapsedSeconds(prev => prev + 1)
    }, 1000)
    return () => clearInterval(interval)
  }, [timerActive, isClat])

  // Format time as MM:SS
  const formatTime = (seconds: number | null): string => {
    if (seconds === null) return `${examDuration}:00`
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`
  }
  const { state } = useVoiceAssistant()
  const { localParticipant } = useLocalParticipant()

  const lkRoom = useRoomContext()
  const [isMuted, setIsMuted] = useState(false)
  const [passageExpanded, setPassageExpanded] = useState(true)
  const remoteParticipants = useRemoteParticipants()
  const [agentConnected, setAgentConnected] = useState(false)
  const [instructionMessage, setInstructionMessage] = useState<string | null>(null)

  // === Data Channel for receiving question data from agent ===
  const [currentQuestion, setCurrentQuestion] = useState<{
    type: string
    text: string
    options?: string[] | null
    questionNumber?: number
    totalQuestions?: number
    questionType?: string
    difficulty?: string
    imageUrl?: string | null
    passageId?: string | null
    passageText?: string | null
    passageChapter?: string | null
    passageSection?: string | null
    passageHighlight?: string | null
  } | null>(null)
  const [currentPassage, setCurrentPassage] = useState<{
    passageText?: string | null
    passageChapter?: string | null
    passageSection?: string | null
    passageHighlight?: string | null
  } | null>(null)
  const [questionProgress, setQuestionProgress] = useState<{
    current: number
    total: number
  }>({ current: 0, total: 10 })
  const [currentProbe, setCurrentProbe] = useState<string | null>(null)
  const [selectedOption, setSelectedOption] = useState<string | null>(null)
  const [passageInfo, setPassageInfo] = useState<{ num: number; total: number } | null>(null)

  const handleOptionClick = (optionLetter: string) => {
    if (selectedOption) return // Already locked in (click or voice detection)
    setSelectedOption(optionLetter)
    try {
      const payload = JSON.stringify({
        type: "option_selected",
        option: optionLetter,
        question_number: currentQuestion?.questionNumber || 0,
      })
      lkRoom.localParticipant.publishData(new TextEncoder().encode(payload), { reliable: true })
    } catch (err) {
      console.warn("Failed to send option_selected:", err)
    }
  }

  // Listen to data channel messages from agent
  useDataChannel((msg) => {
    try {
      const payload = JSON.parse(new TextDecoder().decode(msg.payload))
      console.log("📩 Data channel message received:", payload)

      switch (payload.type) {
        case "passage":
          setInstructionMessage(null)
          setCurrentQuestion(null) // Clear old question so new passage shows
          setPassageExpanded(true) // Expand passage on mobile when new passage arrives
          setCurrentPassage({
            passageText: payload.passage_text,
            passageChapter: payload.passage_chapter,
            passageSection: payload.passage_section,
            passageHighlight: payload.passage_highlight ?? null,
          })
          if (payload.passage_number && payload.total_passages) {
            setPassageInfo({ num: payload.passage_number, total: payload.total_passages })
          }
          if (payload.question_number && payload.total_questions) {
            setQuestionProgress({
              current: payload.question_number,
              total: payload.total_questions,
            })
          }
          break

        case "answer_registered":
          setSelectedOption(payload.selected_option || null)
          break

        case "probe":
          setCurrentProbe(payload.text)
          break

        case "question":
          setInstructionMessage(null) // Clear greeting text
          setCurrentProbe(null) // Clear probe when new question arrives
          setSelectedOption(null) // Clear previous answer highlight
          onTimerStart() // Start exam timer on first question
          if (isClat) setTimerActive(true) // Start elapsed timer for CLAT
          // Mobile: collapse passage to give question/image room — UNLESS this
          // question carries a passage_highlight, in which case the highlight
          // is the whole point and the passage must be visible.
          setPassageExpanded(!!payload.passage_highlight)
          setCurrentPassage(null) // Clear passage-only state
          setCurrentQuestion({
            type: payload.type,
            text: payload.text,
            options: payload.options,
            questionNumber: payload.question_number,
            totalQuestions: payload.total_questions,
            questionType: payload.question_type,
            difficulty: payload.difficulty,
            imageUrl: payload.image_url,
            passageId: payload.passage_id,
            passageText: payload.passage_text,
            passageChapter: payload.passage_chapter,
            passageSection: payload.passage_section,
            passageHighlight: payload.passage_highlight ?? null,
          })
          if (payload.question_number && payload.total_questions) {
            setQuestionProgress({
              current: payload.question_number,
              total: payload.total_questions,
            })
          }
          break

        case "progress":
          setQuestionProgress({
            current: payload.current || payload.question_number || questionProgress.current,
            total: payload.total || payload.total_questions || questionProgress.total,
          })
          break

        case "warning":
          toast.warning(payload.text, {
            icon: <AlertTriangle className="h-4 w-4" />,
            duration: 5000,
          })
          break

        case "force_end":
          toast.error(payload.text, {
            duration: 8000,
          })
          setTimeout(() => onEndExam(), 2000)
          break

        case "exam_complete":
          setSelectedOption(null)
          toast.success("All questions answered!", {
            description: examMode === "exam"
              ? "Your exam is being submitted."
              : "You can end the session or continue discussing.",
            duration: 5000,
          })
          setQuestionProgress(prev => ({
            current: prev.total,
            total: prev.total,
          }))
          if (examMode === "exam") {
            setTimeout(() => onEndExam(), 3000)
          }
          break

        case "instruction":
          // Show greeting text on screen while TTS plays
          setInstructionMessage(payload.text || "")
          break

        default:
          console.log("Unknown data channel message type:", payload.type)
      }
    } catch (e) {
      console.warn("Failed to parse data channel message:", e)
    }
  })

  useEffect(() => {
    if (remoteParticipants.length > 0) {
      setAgentConnected(true)
      if (isDisconnected) onReconnected()
    } else {
      setAgentConnected(false)
    }
  }, [remoteParticipants])

  const toggleMute = async () => {
    if (localParticipant) {
      const newMutedState = !isMuted
      await localParticipant.setMicrophoneEnabled(!newMutedState)
      setIsMuted(newMutedState)
    }
  }

  const handleEndExam = () => {
    onEndExam()
  }

  // Determine passage to show (from passage-only message OR from current question)
  const activePassage = currentQuestion?.passageText
    ? {
        passageText: currentQuestion.passageText,
        passageChapter: currentQuestion.passageChapter,
        passageSection: currentQuestion.passageSection,
        passageHighlight: currentQuestion.passageHighlight,
      }
    : currentPassage

  return (
    <>
      {/* Connection lost overlay */}
      {isDisconnected && (
        <div className="fixed inset-0 z-[60] bg-zinc-950/80 backdrop-blur-sm flex items-center justify-center">
          <div className="text-center space-y-4">
            <Loader2 className="h-6 w-6 animate-spin text-zinc-400 mx-auto" />
            <p className="text-sm text-zinc-300">Connection lost. Reconnecting...</p>
            <p className="text-xs text-zinc-500">Your progress is saved. Please wait.</p>
            <button
              onClick={onEndExam}
              className="mt-4 text-xs text-red-400 hover:text-red-300 underline"
            >
              End exam instead
            </button>
          </div>
        </div>
      )}

      {/* Header */}
      <header className="sticky top-0 z-50 flex items-center justify-between px-5 py-2.5 bg-zinc-950/95 backdrop-blur-sm border-b border-zinc-800/60">
        <span className="text-sm font-semibold tracking-tight text-zinc-300" style={{ fontFamily: "'Clash Display', sans-serif" }}>VOXAM</span>

        <div className="flex items-center gap-3">
          {/* Progress */}
          <span className="text-xs text-zinc-500 font-medium tabular-nums">
            Q{questionProgress.current}<span className="text-zinc-700 mx-0.5">/</span>{questionProgress.total}
          </span>

          {/* Timer - CLAT: count-up elapsed, others: countdown */}
          {examMode === "exam" && (isClat ? (
            timerActive && (
              <span className="text-xs font-mono font-medium tabular-nums px-2 py-0.5 rounded-md text-zinc-500">
                {formatTime(elapsedSeconds)}
              </span>
            )
          ) : (
            timeRemaining !== null && (
              <span className={cn(
                "text-[11.5px] font-mono font-medium tabular-nums px-2 py-0.5 rounded-md inline-flex items-center gap-1.5",
                timeRemaining < 60 ? "text-red-400 bg-red-500/8" :
                timeRemaining < 300 ? "text-amber-400 bg-amber-500/8" :
                "text-zinc-400"
              )}>
                {timeRemaining < 300 && (
                  <span className={cn(
                    "inline-block w-[5px] h-[5px] rounded-full animate-[pulse-dot_2s_ease-in-out_infinite]",
                    timeRemaining < 60 ? "bg-red-400" : "bg-amber-400"
                  )} />
                )}
                {formatTime(timeRemaining)}
              </span>
            )
          ))}

          {/* Connection */}
          <div className={cn(
            "h-1.5 w-1.5 rounded-full",
            agentConnected ? "bg-emerald-400" : "bg-zinc-600 animate-pulse"
          )} />
        </div>
      </header>

      {/* Pre-exam: waiting for connection / greeting */}
      {!activePassage?.passageText && !currentQuestion && (
        <main className="flex-1 flex items-center justify-center">
          <div className="flex flex-col items-center justify-center py-24 text-center">
            {instructionMessage ? (
              <>
                <div className="flex items-center gap-[3px] h-5 mb-6">
                  {[4,7,5,8,4,6,3].map((h, i) => (
                    <div key={i} className="w-[2.5px] rounded-full bg-amber-400/60 animate-[waveform_0.8s_ease-in-out_infinite_alternate]" style={{ height: `${h*2.2}px`, animationDelay: `${i*80}ms` }} />
                  ))}
                </div>
                <p className="text-sm text-zinc-400 max-w-sm leading-relaxed whitespace-pre-line">{instructionMessage}</p>
              </>
            ) : (
              <>
                <div className="h-1.5 w-1.5 rounded-full bg-zinc-600 animate-pulse mb-6" />
                <p className="text-sm text-zinc-500">Connecting to examiner...</p>
              </>
            )}
          </div>
        </main>
      )}

      {/* Desktop: Split Pane (passage left, question right) */}
      {(activePassage?.passageText || currentQuestion) && (
        <>
          {/* Desktop: Split Pane (passage left, question right) */}
          <div className="hidden md:grid md:grid-cols-2 flex-1" style={{ height: "calc(100dvh - 45px - 44px - var(--safe-bottom))" }}>
            {/* Left: Passage */}
            <div className="border-r border-zinc-800/40 overflow-hidden flex flex-col">
              <div className="shrink-0 px-7 h-[40px] flex items-center gap-2 border-b border-zinc-800/50">
                <BookOpen className="w-3 h-3 text-amber-500/65 shrink-0" />
                <span className="text-[10px] uppercase tracking-[0.14em] text-zinc-500 font-medium">
                  {passageInfo ? `Passage ${passageInfo.num} of ${passageInfo.total}` : (activePassage?.passageChapter || "Passage")}
                </span>
                {activePassage?.passageChapter && passageInfo && (
                  <>
                    <span className="text-zinc-700">&middot;</span>
                    <span className="text-[10.5px] text-zinc-500">{activePassage.passageChapter}</span>
                  </>
                )}
                {activePassage?.passageSection && (
                  <>
                    <span className="text-zinc-700">&middot;</span>
                    <span className="text-[10.5px] text-zinc-500">{activePassage.passageSection}</span>
                  </>
                )}
              </div>
              <ScrollArea className="flex-1">
                {activePassage?.passageText ? (
                  <PassageText
                    text={activePassage.passageText}
                    highlight={activePassage.passageHighlight}
                    className={cn(serifFont.className, "text-[14.5px] leading-[1.95] text-white/[0.82] px-7 py-5 pr-5 pb-16")}
                  />
                ) : (
                  <div className="flex items-center justify-center h-full py-20">
                    <p className="text-sm text-zinc-600">Waiting for passage...</p>
                  </div>
                )}
              </ScrollArea>
            </div>

            {/* Right: Question */}
            <div className="overflow-hidden flex flex-col">
              <div className="shrink-0 px-7 h-[40px] flex items-center gap-2 border-b border-zinc-800/50">
                {currentQuestion && (
                  <div className="flex items-center gap-2">
                    <span className="text-[13px] tabular-nums">
                      <b className="text-white font-medium">Question {currentQuestion.questionNumber}</b>
                      <span className="text-zinc-700 mx-1">/</span>
                      <span className="text-zinc-500 font-normal">{questionProgress.total}</span>
                    </span>
                    {currentQuestion.difficulty && (
                      <>
                        <span className="text-zinc-700">&middot;</span>
                        <span className={cn(
                          "text-[9.5px] uppercase tracking-[0.14em] font-medium",
                          currentQuestion.difficulty === "advanced" ? "text-red-400/70" :
                          currentQuestion.difficulty === "intermediate" ? "text-amber-400/70" :
                          "text-zinc-600"
                        )}>
                          {currentQuestion.difficulty}
                        </span>
                      </>
                    )}
                  </div>
                )}
              </div>
              <ScrollArea className="flex-1">
                {currentQuestion ? (
                  <div className="px-7 py-6 pb-16">
                    {currentQuestion.imageUrl && (
                      <QuestionImage
                        url={currentQuestion.imageUrl}
                        variant="desktop"
                      />
                    )}
                    <p className="text-[15px] leading-[1.8] text-zinc-200 mb-8">
                      {currentQuestion.text}
                    </p>
                    {currentQuestion.options && currentQuestion.options.length > 0 && (
                      <div className="space-y-2.5">
                        {!selectedOption && (
                          <p className="text-[11px] text-white/30 mb-1">Tap your answer</p>
                        )}
                        {currentQuestion.options.map((option, idx) => {
                          const letter = String.fromCharCode(65 + idx)
                          const isSelected = selectedOption === letter
                          return (
                            <button
                              key={idx}
                              onClick={() => handleOptionClick(letter)}
                              disabled={!!selectedOption && !isSelected}
                              className={cn(
                                "w-full text-left grid grid-cols-[28px_1fr_auto] gap-3 p-3.5 rounded-xl border items-center transition-colors",
                                isSelected
                                  ? "border-amber-500/50 bg-amber-500/[0.07]"
                                  : selectedOption
                                    ? "border-white/[0.05] bg-white/[0.01] opacity-50 cursor-default"
                                    : "border-white/[0.08] bg-white/[0.025] hover:border-white/15 cursor-pointer"
                              )}
                            >
                              <span className={cn(
                                "text-xs font-medium w-[26px] h-[26px] flex items-center justify-center rounded-md",
                                isSelected ? "bg-amber-500/15 text-amber-400" : "bg-white/5 text-white/50"
                              )}>
                                {letter}
                              </span>
                              <span className={cn(
                                "text-[13.5px] leading-relaxed",
                                isSelected ? "text-white/95" : "text-white/75"
                              )}>
                                {option.replace(/^[A-Da-d][\.\)]\s*/, '')}
                              </span>
                              <span className={cn(
                                "items-center gap-1.5 whitespace-nowrap",
                                isSelected ? "inline-flex" : "hidden"
                              )}>
                                <Check className="h-3 w-3 text-amber-400" strokeWidth={2.5} />
                                <span className="hidden sm:inline text-[10px] tracking-[0.1em] uppercase text-amber-400">Your answer</span>
                              </span>
                            </button>
                          )
                        })}
                      </div>
                    )}
                  </div>
                ) : (
                  <div className="flex items-center justify-center h-full py-20">
                    <p className="text-sm text-zinc-600">Waiting for question...</p>
                  </div>
                )}
              </ScrollArea>
            </div>
          </div>

          {/* Mobile: Collapsible passage + question */}
          <div className="md:hidden flex-1 overflow-y-auto" style={{ paddingBottom: "calc(44px + var(--safe-bottom) + 8px)" }}>
            {/* Collapsible Passage */}
            {activePassage?.passageText && (
              <div className="border-b border-zinc-800/50">
                <button
                  onClick={() => setPassageExpanded(!passageExpanded)}
                  className="w-full flex items-center justify-between px-5 py-3 text-left"
                >
                  <div className="flex items-center gap-2">
                    <BookOpen className="w-3 h-3 text-amber-500/65 shrink-0" />
                    <span className="text-[10px] uppercase tracking-[0.14em] text-zinc-500 font-medium">
                      {passageInfo ? `Passage ${passageInfo.num} of ${passageInfo.total}` : (activePassage.passageChapter || "Passage")}
                    </span>
                    {activePassage.passageSection && (
                      <>
                        <span className="text-zinc-700">&middot;</span>
                        <span className="text-[10.5px] text-zinc-500">{activePassage.passageSection}</span>
                      </>
                    )}
                  </div>
                  <span className={cn("text-[11px] text-zinc-500 flex items-center gap-1", passageExpanded && "rotate-180")}>
                    {passageExpanded ? "Collapse" : "Expand"}
                    <svg className="w-3 h-3" fill="none" viewBox="0 0 24 24" stroke="currentColor">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                    </svg>
                  </span>
                </button>
                {passageExpanded && (
                  <div className="max-h-[40dvh] overflow-y-auto border-t border-zinc-800/30">
                    <PassageText
                      text={activePassage.passageText}
                      highlight={activePassage.passageHighlight}
                      className={cn(serifFont.className, "text-[15px] leading-[1.8] text-white/[0.82] px-5 py-4")}
                    />
                  </div>
                )}
              </div>
            )}

            {/* Question + Options */}
            {currentQuestion ? (
              <div className="px-5 py-5">
                <div className="flex items-center gap-3 mb-4">
                  <span className="text-[13px] tabular-nums">
                    <b className="text-white font-medium">Q{currentQuestion.questionNumber}</b>
                    <span className="text-zinc-700 mx-1">/</span>
                    <span className="text-zinc-500 font-normal">{questionProgress.total}</span>
                  </span>
                  {currentQuestion.difficulty && (
                    <>
                      <span className="text-zinc-700">&middot;</span>
                      <span className={cn(
                        "text-[9.5px] uppercase tracking-[0.14em] font-medium",
                        currentQuestion.difficulty === "advanced" ? "text-red-400/70" :
                        currentQuestion.difficulty === "intermediate" ? "text-amber-400/70" :
                        "text-zinc-600"
                      )}>
                        {currentQuestion.difficulty}
                      </span>
                    </>
                  )}
                </div>
                {currentQuestion.imageUrl && (
                  <QuestionImage
                    url={currentQuestion.imageUrl}
                    variant="mobile"
                  />
                )}
                <p className="text-[15px] leading-[1.75] text-white/90 mb-6">{currentQuestion.text}</p>
                {currentQuestion.options && currentQuestion.options.length > 0 && (
                  <div className="space-y-2.5">
                    {!selectedOption && (
                      <p className="text-[11px] text-white/30 mb-1">Tap your answer</p>
                    )}
                    {currentQuestion.options.map((option, idx) => {
                      const letter = String.fromCharCode(65 + idx)
                      const isSelected = selectedOption === letter
                      return (
                        <button
                          key={idx}
                          onClick={() => handleOptionClick(letter)}
                          disabled={!!selectedOption && !isSelected}
                          className={cn(
                            "w-full text-left grid grid-cols-[28px_1fr_auto] gap-3 p-3.5 rounded-xl border items-center transition-colors",
                            isSelected
                              ? "border-amber-500/50 bg-amber-500/[0.07]"
                              : selectedOption
                                ? "border-white/[0.05] bg-white/[0.01] opacity-50 cursor-default"
                                : "border-white/[0.08] bg-white/[0.025] hover:border-white/15 cursor-pointer"
                          )}
                        >
                          <span className={cn(
                            "text-xs font-medium w-[26px] h-[26px] flex items-center justify-center rounded-md",
                            isSelected ? "bg-amber-500/15 text-amber-400" : "bg-white/5 text-white/50"
                          )}>
                            {letter}
                          </span>
                          <span className={cn(
                            "text-[14.5px] leading-relaxed",
                            isSelected ? "text-white/95" : "text-white/75"
                          )}>
                            {option.replace(/^[A-Da-d][\.\)]\s*/, '')}
                          </span>
                          <span className={cn(
                            "items-center gap-1.5",
                            isSelected ? "inline-flex" : "hidden"
                          )}>
                            <Check className="h-3 w-3 text-amber-400" strokeWidth={2.5} />
                          </span>
                        </button>
                      )
                    })}
                  </div>
                )}
              </div>
            ) : (
              <div className="flex items-center justify-center py-20">
                <p className="text-sm text-zinc-600">Waiting for question...</p>
              </div>
            )}
          </div>
        </>
      )}

      {/* Voice UI: Probe strip + Controls */}
      <div className="fixed bottom-0 left-0 right-0 z-50" style={{ paddingBottom: "var(--safe-bottom)" }}>
        {/* Probe strip - persistent follow-up question */}
        {currentProbe && currentQuestion && (
          <div className="px-5 py-3 bg-amber-500/[0.03] backdrop-blur-sm border-t border-white/[0.05]">
            <div className="flex items-start gap-3">
              <span className="w-1.5 h-1.5 rounded-full bg-amber-400 mt-2 shrink-0" />
              <div>
                <div className="text-[9.5px] tracking-[0.14em] uppercase text-amber-400/75 mb-1">Examiner asked</div>
                <p className={cn(serifFont.className, "text-[13.5px] sm:text-[14px] text-white/[0.82] italic leading-relaxed")}>
                  {currentProbe}
                </p>
              </div>
            </div>
          </div>
        )}

        <div className="flex items-center gap-3 px-5 py-2.5 bg-zinc-950/90 backdrop-blur-sm border-t border-zinc-800/40">
          {/* Mic toggle */}
          <button
            className={cn(
              "h-[34px] w-[34px] rounded-lg flex items-center justify-center transition-colors shrink-0",
              isMuted ? "bg-red-500/10 text-red-400" : "bg-white/[0.06] border border-white/[0.08] text-white/85 hover:bg-white/[0.1]"
            )}
            onClick={toggleMute}
          >
            {isMuted ? <MicOff className="h-3.5 w-3.5" /> : <Mic className="h-3.5 w-3.5" />}
          </button>

          {/* Agent state indicator - hidden on mobile */}
          <span className={cn(
            "hidden sm:inline-flex items-center gap-1.5 text-[10px] tracking-[0.12em] uppercase px-2 py-1 rounded",
            state === "listening" ? "text-emerald-400/85 bg-emerald-400/10" :
            state === "speaking" ? "text-amber-400/85 bg-amber-400/10" :
            "text-white/40"
          )}>
            <span className={cn("w-1 h-1 rounded-full", state === "listening" ? "bg-emerald-400" : state === "speaking" ? "bg-amber-400" : "bg-white/30")} />
            {state === "listening" ? "Listening" : state === "speaking" ? "Examiner speaking" : ""}
          </span>

          <div className="flex-1" />

          {/* End exam */}
          <button
            className="px-3 py-1.5 rounded-lg bg-red-500/8 border border-red-500/15 text-red-400/70 text-[11px] font-medium hover:bg-red-500/15 hover:text-red-400 transition-colors shrink-0 flex items-center gap-1.5 disabled:opacity-50"
            onClick={handleEndExam}
            disabled={isEnding}
          >
            {isEnding ? (
              <><Loader2 className="h-3 w-3 animate-spin" /> Submitting...</>
            ) : (
              <><PhoneOff className="h-3 w-3" /> {examMode === "exam" ? "End Exam" : "End Session"}</>
            )}
          </button>
        </div>
      </div>

      {/* Animation keyframes */}
      <style jsx>{`
        @keyframes waveform {
          0% { transform: scaleY(0.4); }
          100% { transform: scaleY(1); }
        }
        @keyframes pulse-dot {
          0%, 100% { opacity: 1; }
          50% { opacity: 0.3; }
        }
      `}</style>
    </>
  )
}

// Wrapper component with Suspense for useSearchParams
export default function ExamPageWrapper() {
  return (
    <Suspense fallback={
      <div className="min-h-screen flex items-center justify-center bg-zinc-950">
        <Loader2 className="h-5 w-5 animate-spin text-zinc-500" />
      </div>
    }>
      <ExamPage />
    </Suspense>
  )
}
