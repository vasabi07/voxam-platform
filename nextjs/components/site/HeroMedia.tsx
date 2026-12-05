"use client"

// Hero visual for the landing pages, with three versions to compare (5 Dec 2026):
//   ?hero=replay     Remotion replay of a real exam session (marketing/remotion/src/ExamReplay), public/hero/<p>-replay.mp4
//   ?hero=recording  screen recording of a real exam (marketing/scripts/hero_from_recording.sh), public/hero/<p>-recording.mp4
//   (default)        the coded demo passed as `fallback`
// Once one is chosen, change DEFAULT_VARIANT and the query switch can go. If a video is missing or fails to load,
// the fallback shows instead. Videos are muted, looped and inline (required for autoplay); the poster shows
// while the file loads.

import { useEffect, useState } from "react"

type Variant = "demo" | "replay" | "recording"
const DEFAULT_VARIANT: Variant = "demo"

const CAPTION: Record<Exclude<Variant, "demo">, string> = {
  replay: "Replay of a real exam session. Sound off; captions show what was said.",
  recording: "Recording of a real exam session. Sound off; captions show what was said.",
}

export function HeroMedia({ product, fallback }: { product: "workspace" | "clat"; fallback: React.ReactNode }) {
  const [variant, setVariant] = useState<Variant>(DEFAULT_VARIANT)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const v = new URLSearchParams(window.location.search).get("hero")
    if (v === "replay" || v === "recording" || v === "demo") setVariant(v)
  }, [])

  if (variant === "demo" || failed) return <>{fallback}</>

  const base = `/hero/${product}-${variant}`
  return (
    <figure className="m-0">
      <div className="rounded-xl overflow-hidden border border-white/[0.12] bg-[#09090B]" style={{ aspectRatio: "1200 / 820" }}>
        <video
          key={base}
          className="block w-full h-full object-cover"
          src={`${base}.mp4`}
          poster={`${base}-poster.jpg`}
          autoPlay
          muted
          loop
          playsInline
          preload="metadata"
          onError={() => setFailed(true)}
          aria-label={CAPTION[variant]}
        />
      </div>
      <figcaption className="text-[12px] mt-2.5 text-white/45">{CAPTION[variant]}</figcaption>
    </figure>
  )
}
