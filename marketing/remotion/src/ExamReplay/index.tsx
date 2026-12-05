// Exam replay for the landing-page heroes: the real voice-exam screen (nextjs/app/exam/page.tsx), rebuilt
// element for element and driven by a real exam transcript (./scripts.ts). Drawn about 1.5x the app's size so
// it stays readable when the video is shown at hero width (~560 px). Captions are a video overlay, not app UI:
// the hero video is muted, so the spoken lines are shown as text.

import React from "react"
import { AbsoluteFill, interpolate, staticFile, useCurrentFrame, useVideoConfig, Easing } from "remotion"
import type { ReplayScript, Turn } from "./scripts"

export const REPLAY_FPS = 30
export const REPLAY_WIDTH = 1200
export const REPLAY_HEIGHT = 820

const S = 1.5 // scale against the app's CSS pixels
const AMBER = "#E8C547"
const FONT = "'InterReplay', Inter, system-ui, sans-serif"

const fontFace = `@font-face { font-family: 'InterReplay'; src: url('${staticFile("fonts/Inter-100-900-latin.woff2")}') format('woff2'); font-weight: 100 900; }`

function fmt(sec: number) {
  const s = Math.max(0, Math.floor(sec))
  return `${String(Math.floor(s / 60)).padStart(2, "0")}:${String(s % 60).padStart(2, "0")}`
}

// Words of a turn revealed evenly between its start and end.
function revealed(turn: Turn, t: number) {
  const words = turn.text.split(" ")
  const p = interpolate(t, [turn.start, turn.end - 0.4], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })
  return words.slice(0, Math.max(1, Math.ceil(p * words.length))).join(" ")
}

function Waveform({ t, color, active }: { t: number; color: string; active: boolean }) {
  return (
    <div style={{ display: "flex", alignItems: "center", gap: 3, height: 22 }}>
      {Array.from({ length: 14 }).map((_, i) => {
        const h = active ? 5 + 15 * Math.abs(Math.sin(t * 9 + i * 0.9) * Math.cos(t * 3.1 + i * 0.37)) : 4
        return <div key={i} style={{ width: 3, height: h, borderRadius: 2, background: color, opacity: active ? 0.9 : 0.35 }} />
      })}
    </div>
  )
}

export const ExamReplay: React.FC<{ script: ReplayScript }> = ({ script }) => {
  const frame = useCurrentFrame()
  const { fps, durationInFrames } = useVideoConfig()
  const t = frame / fps
  const isClat = script.product === "clat"

  const current = [...script.turns].reverse().find((x) => t >= x.start) ?? null
  const speaking = current && t <= current.end ? current.speaker : null
  // State chip: speaking while the examiner talks, listening otherwise once the exam has started.
  const state: "speaking" | "listening" = speaking === "examiner" ? "speaking" : "listening"

  const selectTurn = script.turns.find((x) => x.select)
  const questionTurn = script.turns.find((x) => x.question !== undefined)
  const showQ2 = questionTurn && t >= questionTurn.start + 0.8
  const q = showQ2 ? script.questions[questionTurn!.question!] : script.questions[0]
  const selected = selectTurn && !showQ2 && t >= selectTurn.start + 0.3 ? selectTurn.select : null
  const probeTurn = script.turns.find((x) => x.probe)
  const probeOn = probeTurn && t >= probeTurn.start + 0.2

  const elapsed = t
  const timer = script.countDown ? script.timerStartSec - elapsed : script.timerStartSec + elapsed

  // Loop-friendly: fade in at the start and out at the end.
  const fade = interpolate(frame, [0, 10, durationInFrames - 14, durationInFrames - 1], [0, 1, 1, 0], { extrapolateRight: "clamp" })
  const qFade = showQ2 ? interpolate(t, [questionTurn!.start + 0.8, questionTurn!.start + 1.2], [0, 1], { extrapolateRight: "clamp" }) : 1
  const probeIn = probeOn ? interpolate(t, [probeTurn!.start + 0.2, probeTurn!.start + 0.6], [0, 1], { extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) }) : 0

  const zinc = { 200: "#E4E4E7", 500: "#71717A", 600: "#52525B", 700: "#3F3F46", 800: "rgba(39,39,42,0.6)", 950: "#09090B" }

  const questionPane = (
    <div style={{ display: "flex", flexDirection: "column", minWidth: 0, flex: 1 }}>
      <div style={{ height: 40 * S, padding: `0 ${28 * S}px`, display: "flex", alignItems: "center", gap: 8 * S, borderBottom: `1px solid ${zinc[800]}`, flexShrink: 0 }}>
        <span style={{ fontSize: 13 * S, fontVariantNumeric: "tabular-nums" }}>
          <b style={{ color: "#fff", fontWeight: 500 }}>Question {q.number}</b>
          <span style={{ color: zinc[700], margin: `0 ${4 * S}px` }}>/</span>
          <span style={{ color: zinc[500] }}>{script.totalQuestions}</span>
        </span>
        {q.difficulty && (
          <>
            <span style={{ color: zinc[700] }}>·</span>
            <span style={{ fontSize: 9.5 * S, letterSpacing: "0.14em", textTransform: "uppercase", color: zinc[600], fontWeight: 500 }}>{q.difficulty}</span>
          </>
        )}
      </div>
      <div style={{ padding: `${20 * S}px ${28 * S}px`, opacity: qFade }}>
        <p style={{ fontSize: 15 * S, lineHeight: 1.6, color: zinc[200], margin: `0 0 ${20 * S}px` }}>{q.text}</p>
        {!selected && <p style={{ fontSize: 11 * S, color: "rgba(255,255,255,0.3)", margin: `0 0 ${4 * S}px` }}>Tap your answer</p>}
        <div style={{ display: "flex", flexDirection: "column", gap: 8 * S }}>
          {q.options.map((opt, i) => {
            const letter = String.fromCharCode(65 + i)
            const isSel = selected === letter
            const dim = !!selected && !isSel
            return (
              <div key={letter} style={{
                display: "grid", gridTemplateColumns: `${28 * S}px 1fr auto`, gap: 10 * S, alignItems: "center",
                padding: 11 * S, borderRadius: 12 * S,
                border: `1px solid ${isSel ? "rgba(245,158,11,0.5)" : dim ? "rgba(255,255,255,0.05)" : "rgba(255,255,255,0.08)"}`,
                background: isSel ? "rgba(245,158,11,0.07)" : dim ? "rgba(255,255,255,0.01)" : "rgba(255,255,255,0.025)",
                opacity: dim ? 0.5 : 1,
              }}>
                <span style={{
                  width: 26 * S, height: 26 * S, borderRadius: 6 * S, display: "flex", alignItems: "center", justifyContent: "center",
                  fontSize: 12 * S, fontWeight: 500, background: isSel ? "rgba(245,158,11,0.15)" : "rgba(255,255,255,0.05)",
                  color: isSel ? "#FBBF24" : "rgba(255,255,255,0.5)",
                }}>{letter}</span>
                <span style={{ fontSize: 13.5 * S, lineHeight: 1.5, color: isSel ? "rgba(255,255,255,0.95)" : "rgba(255,255,255,0.75)" }}>{opt}</span>
                <span style={{ display: isSel ? "inline-flex" : "none", alignItems: "center", gap: 6, color: "#FBBF24", fontSize: 10 * S, letterSpacing: "0.1em", textTransform: "uppercase" }}>
                  ✓ Your answer
                </span>
              </div>
            )
          })}
        </div>
      </div>
    </div>
  )

  return (
    <AbsoluteFill style={{ background: zinc[950], fontFamily: FONT, color: "#fff", opacity: fade }}>
      <style>{fontFace}</style>

      {/* Header */}
      <div style={{ height: 45 * S, padding: `0 ${20 * S}px`, display: "flex", alignItems: "center", justifyContent: "space-between", borderBottom: `1px solid ${zinc[800]}`, flexShrink: 0 }}>
        <span style={{ fontSize: 14 * S, fontWeight: 900, letterSpacing: "0.15em", color: "#D4D4D8" }}>
          VO<span style={{ color: isClat ? AMBER : undefined }}>X</span>AM
        </span>
        <div style={{ display: "flex", alignItems: "center", gap: 12 * S }}>
          <span style={{ fontSize: 12 * S, color: zinc[500], fontWeight: 500, fontVariantNumeric: "tabular-nums" }}>
            Q{q.number}<span style={{ color: zinc[700], margin: "0 2px" }}>/</span>{script.totalQuestions}
          </span>
          <span style={{ fontSize: 11.5 * S, color: "#A1A1AA", fontWeight: 500, fontVariantNumeric: "tabular-nums" }}>{fmt(timer)}</span>
          <span style={{ width: 6 * S, height: 6 * S, borderRadius: 99, background: "#34D399" }} />
        </div>
      </div>

      {/* Body */}
      <div style={{ flex: 1, display: "flex", minHeight: 0 }}>
        {script.passage && (
          <div style={{ width: "46%", borderRight: `1px solid rgba(39,39,42,0.4)`, display: "flex", flexDirection: "column", overflow: "hidden" }}>
            <div style={{ height: 40 * S, padding: `0 ${24 * S}px`, display: "flex", alignItems: "center", gap: 6 * S, borderBottom: `1px solid ${zinc[800]}`, flexShrink: 0, whiteSpace: "nowrap", overflow: "hidden" }}>
              <span style={{ fontSize: 10 * S, letterSpacing: "0.14em", textTransform: "uppercase", color: zinc[500], fontWeight: 500 }}>{script.passage.label}</span>
              <span style={{ color: zinc[700] }}>·</span>
              <span style={{ fontSize: 10.5 * S, color: zinc[500] }}>{script.passage.chapter}</span>
            </div>
            <div style={{ padding: `${16 * S}px ${24 * S}px`, fontSize: 13.5 * S, lineHeight: 1.85, color: "rgba(255,255,255,0.82)", whiteSpace: "pre-line" }}>
              {script.passage.text}
            </div>
          </div>
        )}
        {questionPane}
      </div>

      {/* Bottom: probe strip + controls (same as the app), captions above them */}
      <div style={{ position: "absolute", left: 0, right: 0, bottom: 0 }}>
        {/* A follow-up shows in the app's own "Examiner asked" strip, so it gets no caption. */}
        {speaking && current && !current.probe && (
          <div style={{ margin: `0 ${20 * S}px ${10 * S}px`, padding: `${10 * S}px ${14 * S}px`, borderRadius: 10 * S, background: "#111113", border: "1px solid rgba(255,255,255,0.12)", boxShadow: "0 8px 30px rgba(0,0,0,0.5)" }}>
            <div style={{ fontSize: 9.5 * S, letterSpacing: "0.14em", textTransform: "uppercase", color: current.speaker === "examiner" ? "rgba(232,197,71,0.85)" : "rgba(52,211,153,0.9)", marginBottom: 3 * S }}>
              {current.speaker === "examiner" ? "Examiner" : "Student"}
            </div>
            <div style={{ fontSize: 14 * S, lineHeight: 1.45, color: "rgba(255,255,255,0.92)" }}>{revealed(current, t)}</div>
          </div>
        )}

        {probeOn && (
          <div style={{ padding: `${10 * S}px ${20 * S}px`, background: "#100F0C", borderTop: "1px solid rgba(255,255,255,0.05)", opacity: probeIn, transform: `translateY(${(1 - probeIn) * 8}px)` }}>
            <div style={{ display: "flex", gap: 10 * S, alignItems: "flex-start" }}>
              <span style={{ width: 6 * S, height: 6 * S, borderRadius: 99, background: "#FBBF24", marginTop: 7 * S, flexShrink: 0 }} />
              <div>
                <div style={{ fontSize: 9.5 * S, letterSpacing: "0.14em", textTransform: "uppercase", color: "rgba(251,191,36,0.75)", marginBottom: 3 * S }}>Examiner asked</div>
                <p style={{ fontSize: 13.5 * S, color: "rgba(255,255,255,0.82)", fontStyle: "italic", lineHeight: 1.5, margin: 0 }}>{probeTurn!.text}</p>
              </div>
            </div>
          </div>
        )}

        <div style={{ display: "flex", alignItems: "center", gap: 12 * S, padding: `${9 * S}px ${20 * S}px`, background: "#0B0B0D", borderTop: "1px solid rgba(39,39,42,0.6)" }}>
          <div style={{ width: 34 * S, height: 34 * S, borderRadius: 8 * S, display: "flex", alignItems: "center", justifyContent: "center", background: speaking === "student" ? "rgba(52,211,153,0.12)" : "rgba(255,255,255,0.06)", border: `1px solid ${speaking === "student" ? "rgba(52,211,153,0.45)" : "rgba(255,255,255,0.08)"}` }}>
            <svg width={14 * S} height={14 * S} viewBox="0 0 24 24" fill="none" stroke={speaking === "student" ? "#34D399" : "rgba(255,255,255,0.85)"} strokeWidth={2} strokeLinecap="round" strokeLinejoin="round">
              <path d="M12 2a3 3 0 0 0-3 3v7a3 3 0 0 0 6 0V5a3 3 0 0 0-3-3Z" /><path d="M19 10v2a7 7 0 0 1-14 0v-2" /><line x1="12" x2="12" y1="19" y2="22" />
            </svg>
          </div>
          <span style={{
            display: "inline-flex", alignItems: "center", gap: 6 * S, fontSize: 10 * S, letterSpacing: "0.12em", textTransform: "uppercase",
            padding: `${4 * S}px ${8 * S}px`, borderRadius: 4 * S,
            color: state === "listening" ? "rgba(52,211,153,0.85)" : "rgba(251,191,36,0.85)",
            background: state === "listening" ? "rgba(52,211,153,0.10)" : "rgba(251,191,36,0.10)",
          }}>
            <span style={{ width: 4 * S, height: 4 * S, borderRadius: 99, background: state === "listening" ? "#34D399" : "#FBBF24" }} />
            {state === "listening" ? "Listening" : "Examiner speaking"}
          </span>
          <Waveform t={t} color={speaking === "student" ? "#34D399" : "#FBBF24"} active={!!speaking} />
          <div style={{ flex: 1 }} />
          <span style={{ padding: `${6 * S}px ${12 * S}px`, borderRadius: 8 * S, background: "rgba(239,68,68,0.08)", border: "1px solid rgba(239,68,68,0.15)", color: "rgba(248,113,113,0.7)", fontSize: 11 * S, fontWeight: 500 }}>
            End Exam
          </span>
        </div>
      </div>
    </AbsoluteFill>
  )
}
