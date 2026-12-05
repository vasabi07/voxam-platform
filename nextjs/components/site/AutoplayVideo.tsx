"use client"

// A muted, looping, inline video that really autoplays. React does not write the `muted` attribute into
// server-rendered HTML, so a video from the server looks unmuted to the browser and autoplay is blocked.
// This sets `muted` on the element and starts playback after hydration. Plays only while on screen.

import { useEffect, useRef } from "react"

type Props = { src: string; poster?: string; label: string; className?: string; onError?: () => void }

export function AutoplayVideo({ src, poster, label, className, onError }: Props) {
  const ref = useRef<HTMLVideoElement>(null)

  useEffect(() => {
    const v = ref.current
    if (!v) return
    v.muted = true
    v.defaultMuted = true
    const io = new IntersectionObserver(([entry]) => {
      if (entry.isIntersecting) v.play().catch(() => {})
      else v.pause()
    }, { threshold: 0.25 })
    io.observe(v)
    return () => io.disconnect()
  }, [src])

  return (
    <video
      ref={ref}
      className={className}
      src={src}
      poster={poster}
      muted
      loop
      playsInline
      preload="metadata"
      onError={onError}
      aria-label={label}
    />
  )
}
