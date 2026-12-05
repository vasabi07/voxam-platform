/**
 * The workspace page header (same pattern as the CLAT pages: spaced uppercase eyebrow, light Inter title): an eyebrow, a title and a one-line summary on the raised paper band, with
 * actions on the right. Same pattern as the library (/study) page, so every workspace page starts the same way.
 * Must sit inside `.theme-workspace` (the workspace layout provides it).
 */
import type { ReactNode } from "react"

export function PageHeader({
  eyebrow,
  title,
  subtitle,
  actions,
}: {
  eyebrow: string
  title: ReactNode
  subtitle?: ReactNode
  actions?: ReactNode
}) {
  return (
    <div
      className="flex flex-wrap items-start md:items-end justify-between gap-3"
      style={{ padding: "20px 16px 16px", borderBottom: "1px solid var(--ws-rule)", background: "var(--ws-paper-raised)" }}
    >
      <div className="min-w-0">
        <div
          className="ws-mono"
          style={{ fontSize: 10.5, fontWeight: 600, color: "var(--ws-accent)", letterSpacing: "0.2em", textTransform: "uppercase", marginBottom: 8 }}
        >
          {eyebrow}
        </div>
        <h1 className="ws-sans" style={{ fontSize: 30, fontWeight: 300, color: "var(--ws-ink)", margin: 0, letterSpacing: "-0.02em" }}>
          {title}
        </h1>
        {subtitle && <div className="mt-1.5" style={{ fontSize: 13, color: "var(--ws-ink-soft)" }}>{subtitle}</div>}
      </div>
      {actions && <div className="flex items-center gap-2">{actions}</div>}
    </div>
  )
}
