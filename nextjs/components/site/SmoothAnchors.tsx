"use client"

// Smooth scrolling for in-page links (<a href="#gk">, "How it works", footer section links) on every page.
// CSS `scroll-behavior: smooth` alone is not reliable here: some browsers and embedded views ignore it and jump.
// This listens for clicks on same-page hash links and animates the scroll itself (ease-out, about 0.6s), leaving
// room for the sticky header. Reduced-motion users get the instant jump. Renders nothing.

import { useEffect } from "react"

const HEADER_OFFSET = 72 // the sticky headers are 56px tall; a little air below them

export function SmoothAnchors() {
  useEffect(() => {
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)")

    function onClick(e: MouseEvent) {
      if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return
      const link = (e.target as Element | null)?.closest?.("a[href*='#']") as HTMLAnchorElement | null
      if (!link) return
      const url = new URL(link.href, window.location.href)
      if (url.pathname !== window.location.pathname || url.origin !== window.location.origin || !url.hash) return
      const target = document.getElementById(decodeURIComponent(url.hash.slice(1)))
      if (!target) return

      e.preventDefault()
      const end = Math.max(0, target.getBoundingClientRect().top + window.scrollY - HEADER_OFFSET)
      history.pushState(null, "", url.hash)
      if (reduce.matches) {
        window.scrollTo({ top: end, behavior: "instant" })
        return
      }
      const start = window.scrollY
      const distance = end - start
      const duration = Math.min(900, Math.max(400, Math.abs(distance) * 0.35))
      const t0 = performance.now()
      const ease = (t: number) => 1 - Math.pow(1 - t, 3) // ease-out cubic

      function step(now: number) {
        const t = Math.min(1, (now - t0) / duration)
        window.scrollTo({ top: start + distance * ease(t), behavior: "instant" })
        if (t < 1) requestAnimationFrame(step)
      }
      requestAnimationFrame(step)
    }

    document.addEventListener("click", onClick)
    return () => document.removeEventListener("click", onClick)
  }, [])

  return null
}
