"use client"

import Link from "next/link"
import { useEffect } from "react"
import { X, MessageSquare } from "lucide-react"
import type { PlanState } from "@/hooks/useCredits"

interface QuotaExhaustedModalProps {
    open: boolean
    onClose: () => void
    planState: PlanState | null
    quota: "chat" | "voice" | "pages"
}

const COPY: Record<
    "chat" | "voice" | "pages",
    { title: string; trial: string; paid: string; trialCta: string; paidCta: string }
> = {
    chat: {
        title: "You're out of chat messages",
        trial:
            "You've used all the chat messages in your free trial. Upgrade to a paid plan to keep going — plans start at ₹399 with 500 messages.",
        paid:
            "You've used all your chat messages. Workspace packs stack, so buying another pack adds more messages on top of what you have left.",
        trialCta: "Upgrade plan",
        paidCta: "Buy another pack",
    },
    voice: {
        title: "You're out of voice minutes",
        trial: "Your trial voice minutes are spent. Upgrade for more.",
        paid: "Your voice minutes are spent. Add more with a top-up or another pack.",
        trialCta: "Upgrade plan",
        paidCta: "Buy more minutes",
    },
    pages: {
        title: "You're out of pages",
        trial: "You've used all the document pages in your trial. Upgrade for more.",
        paid: "You've used all your pages. Buy another pack to ingest more documents.",
        trialCta: "Upgrade plan",
        paidCta: "Buy another pack",
    },
}

export function QuotaExhaustedModal({ open, onClose, planState, quota }: QuotaExhaustedModalProps) {
    useEffect(() => {
        if (!open) return
        const onKey = (e: KeyboardEvent) => {
            if (e.key === "Escape") onClose()
        }
        document.addEventListener("keydown", onKey)
        return () => document.removeEventListener("keydown", onKey)
    }, [open, onClose])

    if (!open) return null

    const c = COPY[quota]
    const isPaid = planState === "paid"
    const body = isPaid ? c.paid : c.trial
    const ctaLabel = isPaid ? c.paidCta : c.trialCta

    return (
        <div
            className="fixed inset-0 z-[100] flex items-center justify-center"
            style={{ background: "rgba(0,0,0,0.65)" }}
            onClick={onClose}
        >
            <div
                onClick={(e) => e.stopPropagation()}
                style={{
                    width: "min(420px, calc(100vw - 32px))",
                    background: "#0f1115",
                    border: "1px solid #22242a",
                    borderRadius: 8,
                    padding: 24,
                    boxShadow: "0 24px 64px rgba(0,0,0,0.5)",
                }}
            >
                <div className="flex items-start justify-between" style={{ marginBottom: 16 }}>
                    <div
                        className="flex items-center justify-center"
                        style={{
                            width: 36,
                            height: 36,
                            borderRadius: 6,
                            background: "rgba(239,68,68,0.12)",
                            color: "#ef4444",
                        }}
                    >
                        <MessageSquare className="h-4 w-4" />
                    </div>
                    <button
                        onClick={onClose}
                        aria-label="Close"
                        style={{ color: "#5a5a55", padding: 4 }}
                        className="rounded transition-colors hover:bg-white/5"
                    >
                        <X className="h-4 w-4" />
                    </button>
                </div>

                <h2
                    style={{
                        color: "#e8e6df",
                        fontSize: 17,
                        fontWeight: 600,
                        marginBottom: 8,
                        letterSpacing: "-0.01em",
                    }}
                >
                    {c.title}
                </h2>
                <p style={{ color: "#9b9a93", fontSize: 13, lineHeight: 1.55, marginBottom: 20 }}>
                    {body}
                </p>

                <div className="flex items-center justify-end gap-2">
                    <button
                        onClick={onClose}
                        className="rounded transition-colors"
                        style={{
                            padding: "8px 14px",
                            fontSize: 12,
                            color: "#9b9a93",
                            background: "transparent",
                            border: "1px solid #22242a",
                            fontFamily: "var(--font-workspace-mono), IBM Plex Mono, monospace",
                        }}
                    >
                        not now
                    </button>
                    <Link
                        href="/workspace/pricing"
                        onClick={onClose}
                        className="rounded transition-colors"
                        style={{
                            padding: "8px 14px",
                            fontSize: 12,
                            color: "#0b0c0e",
                            background: "#7dd3fc",
                            border: "1px solid #7dd3fc",
                            fontWeight: 600,
                            fontFamily: "var(--font-workspace-mono), IBM Plex Mono, monospace",
                        }}
                    >
                        {ctaLabel}
                    </Link>
                </div>
            </div>
        </div>
    )
}
