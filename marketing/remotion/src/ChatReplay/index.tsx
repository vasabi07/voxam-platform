// Chat replay for the voxam.in home page: the workspace chat screen (nextjs/app/workspace/chat, components/Chat.tsx),
// rebuilt and driven by a real conversation (./transcript.ts, verbatim). The student types a question about the
// open textbook, the answer streams in with its formulas, the page chip appears, a click turns the PDF beside the chat
// to the cited page. The PDF pages are renders of the real uploaded file. Silent video: a caption strip says what is
// happening. Drawn 1.6x the app's CSS size so it stays readable at section width.

import React from "react"
import katex from "katex"
import "katex/dist/katex.min.css"
import { AbsoluteFill, Easing, Img, interpolate, staticFile, useCurrentFrame, useVideoConfig } from "remotion"
import { ANSWER, QUESTION, SOURCE } from "./transcript"

export const CHAT_FPS = 30
export const CHAT_WIDTH = 1600
export const CHAT_HEIGHT = 1000
export const CHAT_DURATION_SEC = 24

const S = 1.6
const BLUE = "#5B8DEF"
const FONT = "'InterReplay', Inter, system-ui, sans-serif"
const fontFace = `@font-face { font-family: 'InterReplay'; src: url('${staticFile("fonts/Inter-100-900-latin.woff2")}') format('woff2'); font-weight: 100 900; }`

// Timeline (seconds)
const T = { typeStart: 0.8, typeEnd: 3.6, send: 3.9, answerStart: 6.2, answerEnd: 14.2, chip: 14.6, click: 16.4, pageTurn: 16.6 }

// ---- tiny markdown: paragraphs, **bold**, $inline$ and $$display$$ math (all the answer uses) ----
type Block = { kind: "p"; text: string } | { kind: "math"; tex: string }
const blocks: Block[] = ANSWER.split(/\n\s*\n/).map((b) => {
  const t = b.trim()
  return t.startsWith("$$") ? { kind: "math", tex: t.replace(/^\$\$|\$\$$/g, "").trim() } : { kind: "p", text: t }
})
// Streaming is counted in words; a display equation counts as 6 words and appears whole.
const weight = (b: Block) => (b.kind === "math" ? 6 : b.text.split(/\s+/).length)
const TOTAL = blocks.reduce((n, b) => n + weight(b), 0)

function inline(text: string, keyBase: string) {
  // split on **bold** and $math$, keep order
  const parts = text.split(/(\*\*[^*]+\*\*|\$[^$]+\$)/g).filter(Boolean)
  return parts.map((p, i) => {
    if (p.startsWith("**")) return <b key={keyBase + i} style={{ color: "#fff", fontWeight: 600 }}>{p.slice(2, -2)}</b>
    if (p.startsWith("$")) return <span key={keyBase + i} dangerouslySetInnerHTML={{ __html: katex.renderToString(p.slice(1, -1), { throwOnError: false }) }} />
    return <React.Fragment key={keyBase + i}>{p}</React.Fragment>
  })
}

function Answer({ shownWords }: { shownWords: number }) {
  let left = shownWords
  const out: React.ReactNode[] = []
  blocks.forEach((b, i) => {
    if (left <= 0) return
    const w = weight(b)
    if (b.kind === "math") {
      if (left >= w) out.push(<div key={i} style={{ margin: `${8 * S}px 0`, textAlign: "center" }} dangerouslySetInnerHTML={{ __html: katex.renderToString(b.tex, { displayMode: true, throwOnError: false }) }} />)
      left -= w
      return
    }
    const words = b.text.split(/(\s+)/)
    let count = 0, cut = words.length
    for (let k = 0; k < words.length; k++) { if (!/^\s+$/.test(words[k])) { count++; if (count > left) { cut = k; break } } }
    const text = words.slice(0, cut).join("")
    // never cut inside **bold** or $math$: close an odd marker by dropping the open tail
    const safe = (text.split("**").length % 2 === 0 ? text.slice(0, text.lastIndexOf("**")) : text)
    const safe2 = (safe.split("$").length % 2 === 0 ? safe.slice(0, safe.lastIndexOf("$")) : safe)
    out.push(<p key={i} style={{ margin: `0 0 ${10 * S}px` }}>{inline(safe2, `b${i}-`)}</p>)
    left -= w
  })
  return <>{out}</>
}

export const ChatReplay: React.FC = () => {
  const frame = useCurrentFrame()
  const { fps, durationInFrames } = useVideoConfig()
  const t = frame / fps
  const fade = interpolate(frame, [0, 10, durationInFrames - 14, durationInFrames - 1], [0, 1, 1, 0], { extrapolateRight: "clamp" })

  const typed = QUESTION.slice(0, Math.round(interpolate(t, [T.typeStart, T.typeEnd], [0, QUESTION.length], { extrapolateLeft: "clamp", extrapolateRight: "clamp" })))
  const sent = t >= T.send
  const shown = Math.round(interpolate(t, [T.answerStart, T.answerEnd], [0, TOTAL], { extrapolateLeft: "clamp", extrapolateRight: "clamp" }))
  const chipOn = t >= T.chip
  const onPage5 = t >= T.pageTurn
  const turn = interpolate(t, [T.pageTurn, T.pageTurn + 0.45], [0, 1], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.out(Easing.cubic) })

  // Cursor glides to the chip, clicks
  const chipX = 762, chipY = 806
  const cx = interpolate(t, [T.chip + 0.3, T.click], [1380, chipX + 30], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.inOut(Easing.cubic) })
  const cy = interpolate(t, [T.chip + 0.3, T.click], [760, chipY + 18], { extrapolateLeft: "clamp", extrapolateRight: "clamp", easing: Easing.inOut(Easing.cubic) })
  const cursorOn = t >= T.chip + 0.3 && t < T.click + 1.6
  const press = t >= T.click && t < T.click + 0.18

  const caption =
    t < T.send ? "Ask about the chapter you uploaded" :
    t < T.answerStart ? "The agent searches the chapter first" :
    t < T.chip ? "The answer is written from the chapter's own sections" :
    t < T.click ? "Every answer says which pages it used" :
    "One click opens that page beside the chat"

  const zinc = { line: "rgba(255,255,255,0.08)", dim: "#8A8A8F", text: "#D4D4D8" }

  return (
    <AbsoluteFill style={{ background: "#0A0A0A", fontFamily: FONT, color: "#fff", opacity: fade }}>
      <style>{fontFace + ` .katex { font-size: 1.05em; color: #F2F2F2; } .katex-display { margin: 0; }`}</style>

      {/* Workspace header (components/workspace-nav.tsx) */}
      <div style={{ height: 46 * S, display: "flex", alignItems: "center", gap: 28 * S, padding: `0 ${18 * S}px`, borderBottom: `1px solid ${BLUE}` }}>
        <span style={{ fontWeight: 900, letterSpacing: "0.15em", fontSize: 17 * S }}>VO<span style={{ color: BLUE }}>X</span>AM</span>
        <span style={{ fontSize: 11 * S, letterSpacing: "0.2em", color: "#BFBFBF" }}>WORKSPACE</span>
        {["CHAT", "LIBRARY", "EXAMS", "PROGRESS"].map((l) => (
          <span key={l} style={{ fontSize: 11 * S, letterSpacing: "0.12em", fontWeight: 600, color: l === "CHAT" ? BLUE : "#BFBFBF" }}>{l}</span>
        ))}
      </div>
      {/* Breadcrumb bar */}
      <div style={{ height: 34 * S, display: "flex", alignItems: "center", gap: 10 * S, padding: `0 ${16 * S}px`, borderBottom: `1px solid ${zinc.line}`, fontSize: 12.5 * S }}>
        <span style={{ color: zinc.dim }}>Library</span><span style={{ color: "#555" }}>/</span>
        <span style={{ color: "#fff" }}>physics-chapter 3.pdf</span>
        <span style={{ fontSize: 9.5 * S, padding: `${2 * S}px ${6 * S}px`, borderRadius: 4 * S, background: "rgba(91,141,239,0.15)", color: BLUE }}>scoped chat</span>
      </div>

      <div style={{ position: "absolute", top: 80 * S, left: 0, right: 0, bottom: 0, display: "flex" }}>
        {/* PDF viewer */}
        <div style={{ width: "44%", borderRight: `1px solid ${zinc.line}`, background: "#111113", display: "flex", flexDirection: "column" }}>
          <div style={{ height: 30 * S, display: "flex", alignItems: "center", gap: 12 * S, padding: `0 ${12 * S}px`, borderBottom: `1px solid ${zinc.line}`, fontSize: 11.5 * S, color: zinc.dim }}>
            <span>‹</span><span style={{ color: onPage5 ? "#fff" : zinc.dim, fontVariantNumeric: "tabular-nums" }}>p.{onPage5 ? 5 : 1} / 26</span><span>›</span>
            <span style={{ marginLeft: 8 * S }}>100%</span>
          </div>
          <div style={{ flex: 1, position: "relative", overflow: "hidden", padding: 16 * S }}>
            <Img src={staticFile("chatdemo/page1.png")} style={{ position: "absolute", left: 16 * S, right: 16 * S, width: `calc(100% - ${32 * S}px)`, opacity: 1 - turn, borderRadius: 3 }} />
            <Img src={staticFile("chatdemo/page5.png")} style={{ position: "absolute", left: 16 * S, right: 16 * S, width: `calc(100% - ${32 * S}px)`, opacity: turn, transform: `translateY(${(1 - turn) * 24}px)`, borderRadius: 3, outline: turn > 0.5 ? `2px solid rgba(91,141,239,${0.6 * turn})` : "none" }} />
          </div>
        </div>

        {/* Chat column */}
        <div style={{ flex: 1, display: "flex", flexDirection: "column", minWidth: 0 }}>
          <div style={{ flex: 1, overflow: "hidden", display: "flex", flexDirection: "column", justifyContent: "flex-end", padding: `${16 * S}px ${22 * S}px ${8 * S}px` }}>
            {sent && (
              <div style={{ alignSelf: "flex-end", maxWidth: "80%", background: "#1C1C1F", border: `1px solid ${zinc.line}`, borderRadius: 12 * S, padding: `${10 * S}px ${14 * S}px`, fontSize: 14 * S, lineHeight: 1.45, color: "#F2F2F2", marginBottom: 14 * S }}>
                {QUESTION}
              </div>
            )}
            {sent && (
              <div style={{ fontSize: 14 * S, lineHeight: 1.6, color: zinc.text }}>
                <div style={{ display: "flex", alignItems: "center", gap: 8 * S, fontSize: 10 * S, letterSpacing: "0.16em", color: BLUE, fontWeight: 600, marginBottom: 6 * S }}>
                  VOXAM
                  {chipOn && <span style={{ marginLeft: "auto", color: zinc.dim, letterSpacing: "0.04em", fontWeight: 400 }}>1 source</span>}
                </div>
                <Answer shownWords={shown} />
                {chipOn && (
                  <div style={{ marginTop: 4 * S }}>
                    <div style={{ fontSize: 9.5 * S, letterSpacing: "0.16em", color: zinc.dim, marginBottom: 6 * S }}>1 SOURCE</div>
                    <span style={{ display: "inline-block", fontSize: 11.5 * S, padding: `${4 * S}px ${10 * S}px`, borderRadius: 6 * S, background: press ? "rgba(91,141,239,0.35)" : "rgba(91,141,239,0.16)", color: "#BFD0F7" }}>
                      p.{SOURCE.page}-{SOURCE.pageEnd}
                    </span>
                  </div>
                )}
              </div>
            )}
          </div>
          {/* Input */}
          <div style={{ padding: `${10 * S}px ${22 * S}px ${14 * S}px`, borderTop: `1px solid ${zinc.line}` }}>
            <div style={{ border: `1px solid ${t >= T.typeStart && !sent ? "rgba(91,141,239,0.6)" : zinc.line}`, borderRadius: 12 * S, padding: `${11 * S}px ${14 * S}px`, fontSize: 14 * S, color: sent || !typed ? zinc.dim : "#fff", background: "#111113" }}>
              {!sent && typed ? <>{typed}<span style={{ opacity: Math.floor(t * 2) % 2 ? 0 : 1 }}>|</span></> : `Ask about p.${onPage5 ? 5 : 1}, or paste a passage…`}
            </div>
            <div style={{ fontSize: 10.5 * S, color: "#6A6A6A", marginTop: 6 * S }}>Answers come from your documents, with page references</div>
          </div>
        </div>
      </div>

      {/* Cursor */}
      {cursorOn && (
        <svg style={{ position: "absolute", left: cx, top: cy, transform: `scale(${press ? 0.85 : 1})`, transformOrigin: "0 0" }} width={30} height={40} viewBox="0 0 24 32">
          <path d="M2 2 L2 26 L8 20 L12 30 L16 28 L12 18 L20 18 Z" fill="#fff" stroke="#000" strokeWidth={1.5} />
        </svg>
      )}

      {/* Caption strip (video overlay, not app UI) */}
      <div style={{ position: "absolute", left: 24 * S, bottom: 92 * S, padding: `${8 * S}px ${14 * S}px`, borderRadius: 8 * S, background: "rgba(9,9,11,0.92)", border: "1px solid rgba(255,255,255,0.14)", fontSize: 13 * S, color: "#fff", boxShadow: "0 8px 30px rgba(0,0,0,0.5)" }}>
        {caption}
      </div>
    </AbsoluteFill>
  )
}
