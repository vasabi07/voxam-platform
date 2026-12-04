/**
 * Source Serif 4, self-hosted.
 *
 * This font used to come from next/font/google, which downloads it from Google Fonts at build time. That download
 * failed intermittently with "Cannot read properties of null (reading '1')" in Next's Google font loader (it assumes
 * every font URL ends in .woff2/.woff/...), on Vercel and locally, and always on this font: 3 of 4 production builds
 * on 4 December 2026 failed on it. The files are now in the repo, so builds never depend on Google.
 *
 * Files: Google Fonts' latin subset of the variable font (weights 200-900), normal and italic, downloaded once.
 * License: SIL Open Font License 1.1 (Adobe), which allows bundling and self-hosting.
 *
 * Each page used its own CSS variable name, so each keeps it: font loader calls must be literal and at module scope,
 * hence one call per name. They share the same two files.
 */
import localFont from "next/font/local"

export const serifClat = localFont({
  src: [
    { path: "./SourceSerif4-latin.woff2", weight: "200 900", style: "normal" },
    { path: "./SourceSerif4-Italic-latin.woff2", weight: "200 900", style: "italic" },
  ],
  variable: "--font-serif-clat",
  display: "swap",
  adjustFontFallback: "Times New Roman",
})

export const serifPre = localFont({
  src: [
    { path: "./SourceSerif4-latin.woff2", weight: "200 900", style: "normal" },
    { path: "./SourceSerif4-Italic-latin.woff2", weight: "200 900", style: "italic" },
  ],
  variable: "--font-serif-pre",
  display: "swap",
  adjustFontFallback: "Times New Roman",
})

export const serifReview = localFont({
  src: [
    { path: "./SourceSerif4-latin.woff2", weight: "200 900", style: "normal" },
    { path: "./SourceSerif4-Italic-latin.woff2", weight: "200 900", style: "italic" },
  ],
  variable: "--font-serif-review",
  display: "swap",
  adjustFontFallback: "Times New Roman",
})

export const serifPassage = localFont({
  src: [
    { path: "./SourceSerif4-latin.woff2", weight: "200 900", style: "normal" },
    { path: "./SourceSerif4-Italic-latin.woff2", weight: "200 900", style: "italic" },
  ],
  variable: "--font-serif-passage",
  display: "swap",
  adjustFontFallback: "Times New Roman",
})

export const serifResults = localFont({
  src: [
    { path: "./SourceSerif4-latin.woff2", weight: "200 900", style: "normal" },
    { path: "./SourceSerif4-Italic-latin.woff2", weight: "200 900", style: "italic" },
  ],
  variable: "--font-serif-results",
  display: "swap",
  adjustFontFallback: "Times New Roman",
})

export const serifWorkspace = localFont({
  src: [
    { path: "./SourceSerif4-latin.woff2", weight: "200 900", style: "normal" },
    { path: "./SourceSerif4-Italic-latin.woff2", weight: "200 900", style: "italic" },
  ],
  variable: "--font-workspace-serif",
  display: "swap",
  adjustFontFallback: "Times New Roman",
})

export const serifLanding = localFont({
  src: [
    { path: "./SourceSerif4-latin.woff2", weight: "200 900", style: "normal" },
    { path: "./SourceSerif4-Italic-latin.woff2", weight: "200 900", style: "italic" },
  ],
  variable: "--font-serif-q",
  display: "swap",
  adjustFontFallback: "Times New Roman",
})
