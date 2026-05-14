/**
 * Passage highlight rendering helpers.
 *
 * Extracted from page.tsx so the helpers can be unit-tested without
 * pulling in the full exam page (which depends on LiveKit, Supabase,
 * and other browser-only modules).
 */

/**
 * Locate `snippet` inside `passage`, tolerating case, whitespace, and
 * punctuation drift. Normalizes both sides (lowercase alphanumerics +
 * collapsed single-space) while keeping a map back to original passage
 * indices so the returned range wraps the original un-normalized text.
 *
 * Returns null on no match — caller renders the passage unhighlighted
 * (silent fail: audio still works, worst case is today's UX).
 */
export function findSnippetRange(
  passage: string,
  snippet: string,
): { start: number; end: number } | null {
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

export function PassageText({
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
