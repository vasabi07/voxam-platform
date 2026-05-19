"use client"

import { useEffect, useRef, useState } from "react"
import Link from "next/link"
import { useCredits, type CreditBalance } from "@/hooks/useCredits"
import { MessageSquare, Mic, FileText } from "lucide-react"

// Mono navbar chip + dropdown card showing all three workspace quotas.
// Lives in workspace-nav SECONDARY_NAV slot. Chip surface: "c:{chatRemaining}"
// when metered; "c:∞" when unlimited (CLAT users won't see this widget anyway
// since CLAT doesn't render workspace nav). Dropdown lists voice/chat/pages
// with per-row progress + a Manage CTA to /workspace/pricing.

function fmt(n: number): string {
    if (n === -1) return "∞"
    return n.toString()
}

function pct(b: CreditBalance): number {
    if (b.limit === -1) return 100
    if (b.limit <= 0) return 0
    return Math.max(0, Math.min(100, ((b.limit - b.used) / b.limit) * 100))
}

function barColor(remaining: number, limit: number): string {
    if (limit === -1) return "#34d399"
    if (remaining <= 0) return "#ef4444"
    const ratio = remaining / Math.max(limit, 1)
    if (ratio < 0.15) return "#f59e0b"
    return "#34d399"
}

interface QuotaRowProps {
    icon: React.ReactNode
    label: string
    balance: CreditBalance
}

function QuotaRow({ icon, label, balance }: QuotaRowProps) {
    const remaining = balance.limit === -1 ? -1 : balance.limit - balance.used
    return (
        <div style={{ marginBottom: 10 }}>
            <div className="flex items-center justify-between" style={{ marginBottom: 4 }}>
                <span className="flex items-center gap-1.5" style={{ fontSize: 11, color: "#9b9a93" }}>
                    {icon}
                    <span>{label}</span>
                </span>
                <span
                    style={{
                        fontFamily: "var(--font-workspace-mono), IBM Plex Mono, monospace",
                        fontSize: 11,
                        color: remaining === 0 ? "#ef4444" : "#e8e6df",
                    }}
                >
                    {fmt(remaining)}
                    {balance.limit !== -1 && (
                        <span style={{ color: "#5a5a55" }}> / {fmt(balance.limit)}</span>
                    )}
                </span>
            </div>
            <div style={{ height: 3, background: "#1a1c20", borderRadius: 2, overflow: "hidden" }}>
                <div
                    style={{
                        width: `${pct(balance)}%`,
                        height: "100%",
                        background: barColor(remaining, balance.limit),
                        transition: "width 0.3s ease",
                    }}
                />
            </div>
        </div>
    )
}

export function CreditWidget() {
    const { credits, planState, loading } = useCredits()
    const [open, setOpen] = useState(false)
    const wrapRef = useRef<HTMLDivElement>(null)

    useEffect(() => {
        if (!open) return
        const onClick = (e: MouseEvent) => {
            if (wrapRef.current && !wrapRef.current.contains(e.target as Node)) {
                setOpen(false)
            }
        }
        const onKey = (e: KeyboardEvent) => {
            if (e.key === "Escape") setOpen(false)
        }
        document.addEventListener("mousedown", onClick)
        document.addEventListener("keydown", onKey)
        return () => {
            document.removeEventListener("mousedown", onClick)
            document.removeEventListener("keydown", onKey)
        }
    }, [open])

    if (loading || !credits) {
        return (
            <span
                className="px-2 py-1 rounded text-[11px]"
                style={{ color: "#5a5a55", fontFamily: "var(--font-workspace-mono), IBM Plex Mono, monospace" }}
            >
                c:--
            </span>
        )
    }

    const chat = credits.chatMessages
    const chatRemaining = chat.limit === -1 ? -1 : chat.limit - chat.used
    const chipColor =
        chatRemaining === 0
            ? "#ef4444"
            : chat.limit !== -1 && chatRemaining / Math.max(chat.limit, 1) < 0.15
                ? "#f59e0b"
                : "#9b9a93"

    return (
        <div ref={wrapRef} className="relative">
            <button
                onClick={() => setOpen((v) => !v)}
                className="px-2 py-1 rounded transition-colors text-[11px]"
                style={{
                    color: open ? "#7dd3fc" : chipColor,
                    background: open ? "rgba(125,211,252,0.08)" : "transparent",
                    fontFamily: "var(--font-workspace-mono), IBM Plex Mono, monospace",
                }}
                aria-label="Credits"
                aria-expanded={open}
            >
                c:{fmt(chatRemaining)}
            </button>

            {open && (
                <div
                    className="absolute right-0 mt-2 rounded"
                    style={{
                        width: 260,
                        background: "#0f1115",
                        border: "1px solid #22242a",
                        padding: 14,
                        boxShadow: "0 8px 24px rgba(0,0,0,0.4)",
                        zIndex: 60,
                    }}
                >
                    <div
                        className="flex items-center justify-between"
                        style={{ marginBottom: 10, paddingBottom: 8, borderBottom: "1px solid #22242a" }}
                    >
                        <span
                            style={{
                                fontSize: 10,
                                color: "#5a5a55",
                                fontFamily: "var(--font-workspace-mono), IBM Plex Mono, monospace",
                                letterSpacing: "0.1em",
                                textTransform: "uppercase",
                            }}
                        >
                            credits
                        </span>
                        {planState && (
                            <span
                                style={{
                                    fontSize: 9.5,
                                    color: planState === "trial" ? "#f59e0b" : "#34d399",
                                    fontFamily: "var(--font-workspace-mono), IBM Plex Mono, monospace",
                                    letterSpacing: "0.08em",
                                    textTransform: "uppercase",
                                }}
                            >
                                {planState}
                            </span>
                        )}
                    </div>

                    <QuotaRow
                        icon={<MessageSquare className="h-3 w-3" />}
                        label="chat"
                        balance={credits.chatMessages}
                    />
                    <QuotaRow
                        icon={<Mic className="h-3 w-3" />}
                        label="voice (min)"
                        balance={credits.voiceMinutes}
                    />
                    <QuotaRow
                        icon={<FileText className="h-3 w-3" />}
                        label="pages"
                        balance={credits.pages}
                    />

                    <Link
                        href="/workspace/pricing"
                        onClick={() => setOpen(false)}
                        className="block text-center rounded transition-colors mt-2"
                        style={{
                            padding: "6px 10px",
                            fontSize: 11,
                            color: "#7dd3fc",
                            background: "rgba(125,211,252,0.08)",
                            border: "1px solid rgba(125,211,252,0.2)",
                            fontFamily: "var(--font-workspace-mono), IBM Plex Mono, monospace",
                        }}
                    >
                        {planState === "paid" ? "buy more credits" : "upgrade plan"}
                    </Link>
                </div>
            )}
        </div>
    )
}
