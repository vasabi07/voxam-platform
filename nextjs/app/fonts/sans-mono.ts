/**
 * Inter, Geist, Geist Mono, JetBrains Mono and IBM Plex Mono, self-hosted (Source Serif 4 is in source-serif.ts).
 *
 * Why not next/font/google: Google Fonts has started returning some font files at URLs of the form
 * https://fonts.gstatic.com/l/font?kit=...&skey=...&v=v20 (no file extension), apparently for a share of requests.
 * Next 15.5.9's Google font loader assumes every URL ends in .woff2/.woff/..., so it crashes with
 * "Cannot read properties of null (reading '1')" and the build fails. On 4 December 2026 that broke 3 of 4 Vercel
 * production builds and about a third of local builds, on whichever font got the new URLs (Source Serif 4, JetBrains
 * Mono, Inter were all caught). With the files in the repo, the build never contacts Google.
 *
 * Files: Google Fonts' latin subset, downloaded once. Variable fonts cover every weight in one file; IBM Plex Mono is
 * static, one file per weight. All SIL Open Font License 1.1, which allows bundling and self-hosting.
 *
 * Every page kept its own CSS variable name. Font loader calls must be literal and at module scope, so there is one
 * call per name; calls that share files share the emitted font files.
 */
import localFont from "next/font/local"

// JetBrains Mono (variable 100-800): CLAT pages and exam results.
export const monoClat = localFont({
  src: [{ path: "./JetBrainsMono-100-800-latin.woff2", weight: "100 800", style: "normal" }],
  variable: "--font-mono-clat",
  display: "swap",
  adjustFontFallback: false,
})

export const monoPre = localFont({
  src: [{ path: "./JetBrainsMono-100-800-latin.woff2", weight: "100 800", style: "normal" }],
  variable: "--font-mono-pre",
  display: "swap",
  adjustFontFallback: false,
})

export const monoReview = localFont({
  src: [{ path: "./JetBrainsMono-100-800-latin.woff2", weight: "100 800", style: "normal" }],
  variable: "--font-mono-review",
  display: "swap",
  adjustFontFallback: false,
})

export const monoResults = localFont({
  src: [{ path: "./JetBrainsMono-100-800-latin.woff2", weight: "100 800", style: "normal" }],
  variable: "--font-mono-results",
  display: "swap",
  adjustFontFallback: false,
})

// Geist and Geist Mono (variable 100-900): root layout.
export const geistSans = localFont({
  src: [{ path: "./Geist-100-900-latin.woff2", weight: "100 900", style: "normal" }],
  variable: "--font-geist-sans",
  display: "swap",
  adjustFontFallback: "Arial",
})

export const geistMono = localFont({
  src: [{ path: "./GeistMono-100-900-latin.woff2", weight: "100 900", style: "normal" }],
  variable: "--font-geist-mono",
  display: "swap",
  adjustFontFallback: false,
})

// Inter (variable 100-900): workspace and the landing page.
export const workspaceSans = localFont({
  src: [{ path: "./Inter-100-900-latin.woff2", weight: "100 900", style: "normal" }],
  variable: "--font-workspace-sans",
  display: "swap",
  adjustFontFallback: "Arial",
})

export const interLanding = localFont({
  src: [{ path: "./Inter-100-900-latin.woff2", weight: "100 900", style: "normal" }],
  variable: "--font-inter-q",
  display: "swap",
  adjustFontFallback: "Arial",
})

// IBM Plex Mono (static 400/500/600): workspace and the landing page.
export const workspaceMono = localFont({
  src: [
    { path: "./IBMPlexMono-400-latin.woff2", weight: "400", style: "normal" },
    { path: "./IBMPlexMono-500-latin.woff2", weight: "500", style: "normal" },
    { path: "./IBMPlexMono-600-latin.woff2", weight: "600", style: "normal" },
  ],
  variable: "--font-workspace-mono",
  display: "swap",
  adjustFontFallback: false,
})

export const monoLanding = localFont({
  src: [
    { path: "./IBMPlexMono-400-latin.woff2", weight: "400", style: "normal" },
    { path: "./IBMPlexMono-500-latin.woff2", weight: "500", style: "normal" },
    { path: "./IBMPlexMono-600-latin.woff2", weight: "600", style: "normal" },
  ],
  variable: "--font-mono-q",
  display: "swap",
  adjustFontFallback: false,
})
