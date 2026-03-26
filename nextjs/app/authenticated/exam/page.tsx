"use client"

import React, { useState, useEffect, useRef, Suspense } from "react"
import { useSearchParams, useRouter } from "next/navigation"
import { LiveKitRoom, RoomAudioRenderer, useVoiceAssistant, useLocalParticipant, useRemoteParticipants, useDataChannel } from "@livekit/components-react"
import "@livekit/components-styles"
import { Room } from "livekit-client"
import { v4 as uuidv4 } from "uuid"
import { createClient } from "@/lib/supabase/client"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Sheet, SheetContent, SheetHeader, SheetTitle, SheetTrigger } from "@/components/ui/sheet"
import { Progress } from "@/components/ui/progress"
import {
  Mic,
  MicOff,
  PhoneOff,
  Menu,
  Timer,
  MessageSquare,
  Loader2,
  AlertTriangle,
  Clock,
  Shield,
  BookOpen,
  Infinity
} from "lucide-react"
import { toast } from "sonner"
import { cn } from "@/lib/utils"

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

const ExamPage = () => {
  const router = useRouter()
  const [examStarted, setExamStarted] = useState(false)
  const [sessionInfo, setSessionInfo] = useState<ExamSessionResponse | null>(null)
  const [examMode, setExamMode] = useState<"exam" | "learn">("exam")
  const [isLoading, setIsLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [isMounted, setIsMounted] = useState(false)
  const [timeRemaining, setTimeRemaining] = useState<number | null>(null) // seconds
  const [examDuration, setExamDuration] = useState<number>(60) // minutes
  const [warningsShown, setWarningsShown] = useState<Set<string>>(new Set())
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
    const clatParam = searchParams.get("clat")

    if (clatParam === "true") isClatRef.current = true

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

  // Countdown timer effect
  useEffect(() => {
    if (!examStarted || timeRemaining === null || examMode === "learn") return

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
  }, [examStarted, examMode, timeRemaining !== null])

  // Time-up notifications and auto-submit
  useEffect(() => {
    if (!examStarted || timeRemaining === null || examMode === "learn") return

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

  // Format time as MM:SS
  const formatTime = (seconds: number | null): string => {
    if (seconds === null) return `${examDuration}:00`
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`
  }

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

    // Call /end-exam API to trigger correction + credit deduction
    if (sessionInfo?.session_id && sessionInfo.session_id !== "unknown") {
      try {
        const supabase = createClient()
        const { data: { session } } = await supabase.auth.getSession()

        if (session?.access_token) {
          const apiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"
          await fetch(`${apiUrl}/end-exam`, {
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
        }
      } catch (err) {
        console.error("Error calling /end-exam:", err)
      }
    }

    room.disconnect()

    // Redirect to results page if we have a valid session ID
    if (sessionInfo?.session_id && sessionInfo.session_id !== "unknown") {
      const resultsUrl = `/authenticated/exam/${sessionInfo.session_id}/results${isClatRef.current ? "?clat=true" : ""}`
      router.push(resultsUrl)
    } else {
      setExamStarted(false)
      setSessionInfo(null)
    }
  }

  return (
    <div className="relative flex h-screen w-full flex-col overflow-hidden bg-black text-white font-sans selection:bg-amber-500/20">
      {/* Background Gradient */}
      <div className="absolute inset-0 -z-10 bg-[radial-gradient(ellipse_at_top,var(--tw-gradient-stops))] from-amber-900/30 via-black to-black opacity-60"></div>

      {!examStarted ? (
        // Initial State UI
        <div className="flex-1 relative flex items-center justify-center p-4 md:p-8">
          <div className="flex flex-col items-center justify-center gap-6">
            <div className="text-center space-y-2">
              <h1 className="text-4xl font-bold tracking-tight" style={{ fontFamily: "'Clash Display', sans-serif" }}>VOXAM</h1>
              <p className="text-white/50">
                {examMode === "exam" ? "Strict Exam Mode" : "Interactive Learning Mode"}
              </p>
            </div>

            {error && (
              <div className="bg-red-500/10 text-red-400 px-4 py-2 rounded-md text-sm border border-red-500/20">
                {error}
              </div>
            )}

            <div className="flex flex-col gap-4 items-center">
              <div className="flex items-center gap-2 bg-white/5 p-1 rounded-full border border-white/10">
                <Button
                  variant="ghost"
                  onClick={() => setExamMode("exam")}
                  className={cn("rounded-full", examMode === "exam" ? "bg-amber-500 text-black hover:bg-amber-600" : "text-white/60 hover:text-white hover:bg-white/10")}
                  size="sm"
                >
                  Exam Mode
                </Button>
                <Button
                  variant="ghost"
                  onClick={() => setExamMode("learn")}
                  className={cn("rounded-full", examMode === "learn" ? "bg-amber-500 text-black hover:bg-amber-600" : "text-white/60 hover:text-white hover:bg-white/10")}
                  size="sm"
                >
                  Learn Mode
                </Button>
              </div>

              <Button
                onClick={startExam}
                size="lg"
                disabled={isLoading}
                className="rounded-full px-8 shadow-lg shadow-amber-500/20 h-14 text-lg bg-amber-500 hover:bg-amber-600 text-black font-semibold"
              >
                {isLoading ? (
                  <>
                    <Loader2 className="mr-2 h-5 w-5 animate-spin" />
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
              onDisconnected={endExam}
              className="flex-1 flex flex-col h-full"
            >
              <ExamRoomContent
                examMode={examMode}
                onEndExam={endExam}
                timeRemaining={timeRemaining}
                examDuration={examDuration}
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
  timeRemaining,
  examDuration,
}: {
  examMode: "exam" | "learn"
  onEndExam: () => void
  timeRemaining: number | null
  examDuration: number
}) {
  // Format time as MM:SS
  const formatTime = (seconds: number | null): string => {
    if (seconds === null) return `${examDuration}:00`
    const mins = Math.floor(seconds / 60)
    const secs = seconds % 60
    return `${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`
  }
  const { state } = useVoiceAssistant()
  const { localParticipant } = useLocalParticipant()
  const [isMuted, setIsMuted] = useState(false)
  const remoteParticipants = useRemoteParticipants()
  const [agentConnected, setAgentConnected] = useState(false)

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
  } | null>(null)
  const [currentPassage, setCurrentPassage] = useState<{
    passageText?: string | null
    passageChapter?: string | null
    passageSection?: string | null
  } | null>(null)
  const [questionProgress, setQuestionProgress] = useState<{
    current: number
    total: number
  }>({ current: 0, total: 10 })
  // Listen to data channel messages from agent
  useDataChannel((msg) => {
    try {
      const payload = JSON.parse(new TextDecoder().decode(msg.payload))
      console.log("📩 Data channel message received:", payload)

      switch (payload.type) {
        case "passage":
          // Passage-only data sent during greeting - show reading pane without question
          setCurrentPassage({
            passageText: payload.passage_text,
            passageChapter: payload.passage_chapter,
            passageSection: payload.passage_section,
          })
          if (payload.question_number && payload.total_questions) {
            setQuestionProgress({
              current: payload.question_number,
              total: payload.total_questions,
            })
          }
          break

        case "question":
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
          toast.success("All questions answered!", {
            description: "Your exam is being submitted.",
            duration: 5000,
          })
          setQuestionProgress(prev => ({
            current: prev.total,
            total: prev.total,
          }))
          break

        case "instruction":
          // Greeting / reconnection — spoken via TTS, no toast needed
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

  // Handle manual exam end with toast
  const handleEndExam = () => {
    toast.success(examMode === "exam" ? "Exam submitted!" : "Session ended!", {
      description: examMode === "exam" ? "Your answers have been recorded." : "Your learning session has ended."
    })
    onEndExam()
  }

  // Determine passage to show (from passage-only message OR from current question)
  const activePassage = currentQuestion?.passageText
    ? { passageText: currentQuestion.passageText, passageChapter: currentQuestion.passageChapter, passageSection: currentQuestion.passageSection }
    : currentPassage

  return (
    <>
      {/* Top Bar */}
      <header className="sticky top-0 z-50 flex items-center justify-between px-6 py-3 bg-black/80 backdrop-blur-md border-b border-white/10">
        <div className="flex items-center gap-2">
          <span className="text-lg font-bold tracking-tight text-white" style={{ fontFamily: "'Clash Display', sans-serif" }}>VOXAM</span>
        </div>

        <div className="flex items-center gap-3">
          {/* Mode Badge */}
          <div className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full backdrop-blur-sm border ${
            examMode === "exam"
              ? "bg-amber-500/10 border-amber-500/30 text-amber-400"
              : "bg-emerald-500/10 border-emerald-500/30 text-emerald-400"
          }`}>
            {examMode === "exam" ? (
              <Shield className="h-3.5 w-3.5" />
            ) : (
              <BookOpen className="h-3.5 w-3.5" />
            )}
            <span className="text-sm font-semibold">
              {examMode === "exam" ? "Exam Mode" : "Learn Mode"}
            </span>
          </div>

          {/* Question Progress Indicator */}
          <div className="flex items-center gap-2 px-3 py-1.5 rounded-full bg-white/5 backdrop-blur-sm border border-white/10">
            <span className="text-sm font-medium text-white/40">Question</span>
            <span className="text-sm font-bold text-white">
              {questionProgress.current} / {questionProgress.total}
            </span>
          </div>

          {/* Timer Badge (EXAM) or No Time Limit Badge (LEARN) */}
          {examMode === "learn" && (
            <div className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-emerald-500/10 border border-emerald-500/30 text-emerald-400">
              <Infinity className="h-3.5 w-3.5" />
              <span className="text-sm font-medium">No time limit</span>
            </div>
          )}
          {examMode === "exam" && timeRemaining !== null && (
            <div className={`flex items-center gap-1.5 px-3 py-1.5 rounded-full backdrop-blur-sm border ${
              timeRemaining < 60
                ? "bg-red-500/20 border-red-500/50 text-red-400"
                : timeRemaining < 300
                  ? "bg-amber-500/20 border-amber-500/50 text-amber-400"
                  : "bg-white/5 border-white/10 text-white"
            }`}>
              <Timer className="h-4 w-4" />
              <span className="text-sm font-mono font-bold">{formatTime(timeRemaining)}</span>
            </div>
          )}

          <div className={`px-2.5 py-1 rounded-full text-xs font-medium ${agentConnected ? "bg-emerald-500/20 text-emerald-400 border border-emerald-500/30" : "bg-white/5 text-white/40 border border-white/10"}`}>
            {agentConnected ? "Connected" : "Connecting..."}
          </div>

          {/* Listening indicator */}
          {state === "listening" && (
            <div className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-emerald-500/10 border border-emerald-500/30">
              <div className="h-2 w-2 rounded-full bg-emerald-500 animate-pulse" />
              <span className="text-xs font-medium text-emerald-400">Listening</span>
            </div>
          )}
          {state === "speaking" && (
            <div className="flex items-center gap-1.5 px-3 py-1.5 rounded-full bg-amber-500/10 border border-amber-500/30">
              <div className="h-2 w-2 rounded-full bg-amber-500 animate-pulse" />
              <span className="text-xs font-medium text-amber-400">Speaking</span>
            </div>
          )}

          <Sheet>
            <SheetTrigger asChild>
              <Button variant="ghost" size="icon" className="rounded-full">
                <Menu className="h-5 w-5" />
              </Button>
            </SheetTrigger>
            <SheetContent>
              <SheetHeader>
                <SheetTitle>Exam Controls</SheetTitle>
              </SheetHeader>
              <div className="mt-6 space-y-6">
                <div className="space-y-2">
                  <div className="flex justify-between text-sm">
                    <span className="text-muted-foreground">Progress</span>
                    <span className="font-medium">{questionProgress.current} / {questionProgress.total}</span>
                  </div>
                  <Progress value={(questionProgress.current / questionProgress.total) * 100} className="h-2" />
                </div>

                <div className="space-y-2">
                  <div className="flex justify-between text-sm">
                    <span className="text-muted-foreground">Time Remaining</span>
                    <span className={`font-medium font-mono ${timeRemaining !== null && timeRemaining < 300 ? 'text-red-500' : ''}`}>
                      {formatTime(timeRemaining)}
                    </span>
                  </div>
                  <div className="flex items-center gap-2 text-sm text-muted-foreground">
                    <Timer className="h-4 w-4" />
                    <span>{examDuration} min {examMode === "learn" ? "(No limit)" : "exam"}</span>
                  </div>
                </div>

                <div className="space-y-2">
                  <label className="text-sm font-medium">Mode</label>
                  <div className={`flex items-center gap-2 p-2 rounded-md border text-sm ${
                    examMode === "exam" ? "bg-muted/50" : "bg-emerald-500/10 border-emerald-500/30"
                  }`}>
                    {examMode === "exam" ? (
                      <><Shield className="h-4 w-4" /> Exam Mode - Timed, strict</>
                    ) : (
                      <><BookOpen className="h-4 w-4 text-emerald-600" /> Learn Mode - Interactive, no time limit</>
                    )}
                  </div>
                </div>
              </div>
            </SheetContent>
          </Sheet>
        </div>
      </header>

      {/* Main Content - Passage on top, Question below */}
      <main className="flex-1 overflow-y-auto p-4 md:p-6 pb-28">
        <div className="w-full max-w-4xl mx-auto space-y-4">
          {/* Passage Reading Pane */}
          {activePassage?.passageText ? (
            <div className="rounded-2xl border border-white/10 bg-white/5 backdrop-blur-sm shadow-lg">
              <div className="border-b border-white/10 bg-white/5 py-3 px-6 rounded-t-2xl">
                <h3 className="flex items-center gap-2 text-base font-semibold text-white">
                  <BookOpen className="h-4 w-4 text-amber-400" />
                  {activePassage.passageChapter || "Reading Passage"}
                  {activePassage.passageSection ? ` - ${activePassage.passageSection}` : ""}
                </h3>
              </div>
              <div className="p-6">
                <div className="text-sm leading-relaxed text-white/80 whitespace-pre-wrap">
                  {activePassage.passageText}
                </div>
              </div>
            </div>
          ) : (
            !currentQuestion && (
              <div className="rounded-2xl border border-white/10 bg-white/5 backdrop-blur-sm shadow-lg">
                <div className="flex flex-col items-center justify-center py-16 text-center text-white/40">
                  <MessageSquare className="h-12 w-12 mb-4 opacity-50" />
                  <p className="text-lg font-medium">Waiting for the examiner...</p>
                  <p className="text-sm mt-2">The AI examiner will read a passage and ask questions.</p>
                </div>
              </div>
            )
          )}

          {/* Question + Options Card */}
          {currentQuestion && (
            <div className="rounded-2xl border border-white/10 bg-white/5 backdrop-blur-sm shadow-lg">
              <div className="p-6 space-y-4">
                <div className="p-4 rounded-lg bg-amber-500/5 border border-amber-500/10">
                  <div className="flex items-center gap-2 mb-3">
                    <h3 className="font-semibold text-lg text-white">
                      Question {currentQuestion.questionNumber || ""}
                    </h3>
                    {currentQuestion.difficulty && (
                      <span className={cn(
                        "text-xs capitalize px-2 py-0.5 rounded-full border",
                        currentQuestion.difficulty === "advanced" ? "bg-red-500/20 text-red-400 border-red-500/30"
                          : currentQuestion.difficulty === "intermediate" ? "bg-amber-500/20 text-amber-400 border-amber-500/30"
                          : "bg-white/10 text-white/60 border-white/10"
                      )}>
                        {currentQuestion.difficulty}
                      </span>
                    )}
                  </div>
                  <p className="text-white/90 leading-relaxed whitespace-pre-wrap">
                    {currentQuestion.text}
                  </p>
                  {currentQuestion.imageUrl && (
                    <img
                      src={currentQuestion.imageUrl}
                      alt="Question image"
                      className="mt-3 rounded-lg max-h-64 object-contain border border-white/10"
                    />
                  )}
                </div>

                {/* MCQ Options */}
                {currentQuestion.options && currentQuestion.options.length > 0 && (
                  <div className="space-y-2">
                    <h4 className="text-sm font-medium text-white/40">Options (answer by speaking):</h4>
                    <div className="grid grid-cols-1 md:grid-cols-2 gap-2">
                      {currentQuestion.options.map((option, idx) => (
                        <div
                          key={idx}
                          className="p-3 rounded-lg border border-white/10 bg-white/5 text-white/80"
                        >
                          <span className="font-medium mr-2 text-amber-400">{String.fromCharCode(65 + idx)}.</span>
                          {option}
                        </div>
                      ))}
                    </div>
                  </div>
                )}
              </div>
            </div>
          )}
        </div>
      </main>

      {/* Floating Control Bar */}
      <div className="fixed bottom-6 left-1/2 -translate-x-1/2 z-50">
        <div className="flex items-center gap-4 p-2 rounded-full bg-black/80 backdrop-blur-md border border-white/10 shadow-2xl">
          <Button
            variant="ghost"
            size="icon"
            className={cn("h-12 w-12 rounded-full", isMuted ? "bg-red-500/20 text-red-400 hover:bg-red-500/30 hover:text-red-400" : "bg-white/10 text-white hover:bg-white/20 hover:text-white")}
            onClick={toggleMute}
          >
            {isMuted ? <MicOff className="h-5 w-5" /> : <Mic className="h-5 w-5" />}
          </Button>

          <Button
            className="h-14 rounded-full shadow-lg px-6 gap-2 bg-red-500/20 text-red-400 border border-red-500/30 hover:bg-red-500/30"
            onClick={handleEndExam}
          >
            <PhoneOff className="h-5 w-5" />
            <span className="text-sm font-semibold">{examMode === "exam" ? "End Exam" : "End Session"}</span>
          </Button>
        </div>
      </div>
    </>
  )
}

// Wrapper component with Suspense for useSearchParams
export default function ExamPageWrapper() {
  return (
    <Suspense fallback={
      <div className="min-h-screen flex items-center justify-center bg-black">
        <Loader2 className="h-8 w-8 animate-spin text-amber-500" />
      </div>
    }>
      <ExamPage />
    </Suspense>
  )
}
