"use client"

import Link from 'next/link'
import { useEffect, useState } from 'react'
import { usePathname, useRouter } from 'next/navigation'
import { cn } from "@/lib/utils"
import { LogOut } from "lucide-react"
import { createClient } from '@/lib/supabase/client'
import { CreditWidget } from '@/components/CreditWidget'

// Dark navy "Track Q" chrome (matches voxam.in homepage + chat workspace design).
// Paths use mono labels (/chat, /study, /exams, /analytics) for the engineering
// aesthetic. Keep everything that was navigable before — Documents → /study,
// Pricing/Settings tucked into the right cluster.

type NavItem = { label: string; href: string; key: string; tourId?: string }

const PRIMARY_NAV: NavItem[] = [
    { label: '/chat', href: '/workspace/chat', key: 'chat', tourId: 'chat' },
    { label: '/study', href: '/workspace/documents', key: 'study', tourId: 'documents' },
    { label: '/exams', href: '/workspace/examlist', key: 'exams', tourId: 'exam' },
    { label: '/analytics', href: '/workspace/analytics', key: 'analytics', tourId: 'analytics' },
]

const SECONDARY_NAV: NavItem[] = [
    { label: 'settings', href: '/workspace/settings', key: 'settings', tourId: 'settings' },
]

const VERSION_LABEL = 'v0.4.2'

// Real API status for the "online" dot: one GET /health when the nav mounts (it used to be a fixed "online"
// next to a made-up "p50 = 312ms").
function useApiOnline(): boolean | null {
    const [online, setOnline] = useState<boolean | null>(null)
    useEffect(() => {
        const apiUrl = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
        const ctrl = new AbortController()
        const timer = setTimeout(() => ctrl.abort(), 5000)
        fetch(`${apiUrl}/health`, { signal: ctrl.signal })
            .then((r) => setOnline(r.ok))
            .catch(() => setOnline(false))
            .finally(() => clearTimeout(timer))
        return () => { clearTimeout(timer); ctrl.abort() }
    }, [])
    return online
}

export function WorkspaceNavbar() {
    const apiOnline = useApiOnline()
    const pathname = usePathname()
    const router = useRouter()

    const handleSignOut = async () => {
        const supabase = createClient()
        await supabase.auth.signOut()
        router.refresh()
        router.push('/')
    }

    const isActive = (href: string) => pathname === href || pathname?.startsWith(href + '/')

    return (
        <header
            className="sticky top-0 z-50 w-full"
            style={{ background: '#0b0c0e', borderBottom: '1px solid #22242a' }}
        >
            <div className="flex h-13 items-center justify-between px-3 md:px-5" style={{ height: 52 }}>
                {/* Left: brand + primary nav */}
                <div className="flex items-center gap-2 sm:gap-4 md:gap-5 min-w-0">
                    <Link href="/workspace/documents" className="flex items-center gap-2.5">
                        <span
                            className="font-bold tracking-tight"
                            style={{ color: '#e8e6df', fontSize: 16, letterSpacing: '-0.01em' }}
                        >
                            voxam
                        </span>
                        <span
                            className="font-[var(--font-workspace-mono)] hidden md:inline"
                            style={{ color: '#5a5a55', fontSize: 10, fontFamily: 'var(--font-workspace-mono), IBM Plex Mono, monospace' }}
                        >
                            {VERSION_LABEL}
                        </span>
                    </Link>

                    <span className="hidden md:block" style={{ width: 1, height: 14, background: '#22242a' }} />

                    <nav
                        className="flex items-center gap-0.5 sm:gap-1 overflow-x-auto"
                        style={{ fontFamily: 'var(--font-workspace-mono), IBM Plex Mono, monospace', maxWidth: '60vw' }}
                    >
                        {PRIMARY_NAV.map((item) => {
                            const active = isActive(item.href)
                            return (
                                <Link
                                    key={item.key}
                                    href={item.href}
                                    data-tour={item.tourId}
                                    className={cn(
                                        "rounded transition-colors whitespace-nowrap",
                                        "text-[11px] sm:text-[12px] px-2 py-1 sm:px-2.5 sm:py-1.5"
                                    )}
                                    style={{
                                        color: active ? '#7dd3fc' : '#9b9a93',
                                        background: active ? 'rgba(125,211,252,0.08)' : 'transparent',
                                    }}
                                >
                                    {item.label}
                                </Link>
                            )
                        })}
                    </nav>
                </div>

                {/* Right: status + user + secondary */}
                <div
                    className="flex items-center gap-2 md:gap-3.5"
                    style={{ fontFamily: 'var(--font-workspace-mono), IBM Plex Mono, monospace', fontSize: 10.5, color: '#9b9a93' }}
                >
                    {apiOnline !== null && (
                        <span className="hidden lg:flex items-center gap-1.5">
                            <span style={{ width: 5, height: 5, borderRadius: '50%', background: apiOnline ? '#34d399' : '#f97316', boxShadow: `0 0 6px ${apiOnline ? '#34d399' : '#f97316'}` }} />
                            <span>{apiOnline ? 'online' : 'api unreachable'}</span>
                        </span>
                    )}

                    <span className="hidden md:block" style={{ width: 1, height: 14, background: '#22242a' }} />

                    <div data-tour="credits" className="hidden md:block">
                        <CreditWidget />
                    </div>

                    <nav className="hidden md:flex items-center gap-1">
                        {SECONDARY_NAV.map((item) => {
                            const active = isActive(item.href)
                            return (
                                <Link
                                    key={item.key}
                                    href={item.href}
                                    data-tour={item.tourId}
                                    className="px-2 py-1 rounded transition-colors text-[11px]"
                                    style={{
                                        color: active ? '#7dd3fc' : '#9b9a93',
                                        background: active ? 'rgba(125,211,252,0.08)' : 'transparent',
                                    }}
                                >
                                    {item.label}
                                </Link>
                            )
                        })}
                    </nav>

                    <button
                        onClick={handleSignOut}
                        className="flex items-center gap-1 px-2 py-1 rounded transition-colors text-[11px]"
                        style={{ color: '#9b9a93' }}
                        aria-label="Sign out"
                    >
                        <LogOut className="h-3 w-3" />
                        <span className="hidden sm:inline">sign out</span>
                    </button>
                </div>
            </div>
        </header>
    )
}
