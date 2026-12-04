"use client"

/**
 * Start a voice exam (or Socratic learn session) from a ready question paper, then open the exam room.
 *
 * One function for every "start" button in the workspace: the create-exam wizard (exam list, document page),
 * a ready paper's Start button on the document page, a scheduled exam in the exam list, and the question paper
 * form in chat. Before this, each place had its own copy and two of them were broken (chat sent students to
 * /exam/<qpId>, a page that does not exist; the exam list called http://localhost:8000).
 *
 * Steps: create the ExamSession row (unless an existing scheduled one is passed), ask the API to start it
 * (credit check, LiveKit room, examiner agent), check the reply honestly (the API reports problems as
 * {"error": ...} with status 200), then go to /exam with the room details.
 */
import { createClient } from "@/lib/supabase/client"
import { createExamSession } from "@/app/workspace/examlist/actions"

export const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"

export type ExamMode = "exam" | "learn"

export async function getAccessToken(): Promise<string> {
  const supabase = createClient()
  const { data } = await supabase.auth.getSession()
  const token = data.session?.access_token
  if (!token) throw new Error("You are signed out. Please sign in again.")
  return token
}

export async function getUserRegion(): Promise<string> {
  try {
    const r = await fetch("/api/user/region")
    if (r.ok) return (await r.json()).region || "india"
  } catch {
    // region only picks the voice; the default is fine
  }
  return "india"
}

export async function startExam(opts: {
  documentId: string
  qpId: string
  mode: ExamMode
  durationMins: number
  existingSession?: { id: string; threadId: string }
  language?: string
}): Promise<void> {
  const language = opts.language || "en"
  const [accessToken, region] = await Promise.all([getAccessToken(), getUserRegion()])

  let sessionId: string
  let threadId: string
  if (opts.existingSession) {
    sessionId = opts.existingSession.id
    threadId = opts.existingSession.threadId
  } else {
    threadId = `thread_${Date.now()}_${Math.random().toString(36).slice(2)}`
    const created = await createExamSession({
      documentId: opts.documentId,
      questionPaperId: opts.qpId,
      threadId,
      mode: opts.mode === "learn" ? "LEARN" : "EXAM",
      language,
    })
    if (!created.success || !created.examSession) {
      throw new Error(created.error || "Could not create the exam session")
    }
    sessionId = created.examSession.id
  }

  const res = await fetch(`${API_URL}/start-exam-session`, {
    method: "POST",
    headers: { "Content-Type": "application/json", Authorization: `Bearer ${accessToken}` },
    body: JSON.stringify({
      qp_id: opts.qpId,
      thread_id: threadId,
      session_id: sessionId,
      mode: opts.mode,
      region,
      language,
    }),
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok || data.error || !data.room_name) {
    throw new Error(data.error || "Could not start the exam")
  }

  const params = new URLSearchParams({
    room: data.room_name,
    token: data.token,
    url: data.livekit_url,
    session_id: sessionId,
    qp_id: opts.qpId,
    thread_id: threadId,
    duration: String(opts.durationMins),
    mode: opts.mode,
    language,
  })
  window.location.href = `/exam?${params.toString()}`
}
