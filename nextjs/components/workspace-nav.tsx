"use client"

import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { LogOut } from "lucide-react"
import { createClient } from '@/lib/supabase/client'
import { CreditWidget } from '@/components/CreditWidget'

// Workspace header. Same pattern as the CLAT header (components/clat/ClatHeader.tsx): VO(X)AM logo with the product
// name, spaced uppercase nav in Inter, one accent rule below. Workspace accent is blue (#5B8DEF), CLAT's is amber.
// No version number, API status or other developer labels: the people reading this are students.

const ACCENT = '#5B8DEF'
const DIM = '#BFBFBF'

type NavItem = { label: string; href: string; key: string; tourId?: string }

const PRIMARY_NAV: NavItem[] = [
    { label: 'CHAT', href: '/workspace/chat', key: 'chat', tourId: 'chat' },
    { label: 'LIBRARY', href: '/workspace/documents', key: 'study', tourId: 'documents' },
    { label: 'EXAMS', href: '/workspace/examlist', key: 'exams', tourId: 'exam' },
    { label: 'PROGRESS', href: '/workspace/analytics', key: 'analytics', tourId: 'analytics' },
]

const SECONDARY_NAV: NavItem[] = [
    { label: 'SETTINGS', href: '/workspace/settings', key: 'settings', tourId: 'settings' },
]

const linkClass = "text-[11px] sm:text-xs tracking-[0.12em] font-semibold whitespace-nowrap transition-colors hover:text-white"

export function WorkspaceNavbar() {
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
            style={{ background: '#0A0A0A', borderBottom: `1px solid ${ACCENT}`, fontFamily: "'Inter', system-ui, sans-serif" }}
        >
            <div className="flex items-center justify-between gap-4 px-4 md:px-5 py-3">
                <div className="flex items-center gap-5 md:gap-8 min-w-0">
                    <Link href="/workspace/documents" className="flex items-baseline gap-3 shrink-0" aria-label="VOXAM Workspace">
                        <span className="text-lg font-black tracking-[0.15em] text-white">
                            VO<span style={{ color: ACCENT }}>X</span>AM
                        </span>
                        <span className="hidden sm:inline text-xs tracking-[0.2em] font-medium" style={{ color: DIM }}>WORKSPACE</span>
                    </Link>

                    <nav className="flex items-center gap-4 md:gap-6 overflow-x-auto">
                        {PRIMARY_NAV.map((item) => (
                            <Link
                                key={item.key}
                                href={item.href}
                                data-tour={item.tourId}
                                className={linkClass}
                                style={{ color: isActive(item.href) ? ACCENT : DIM }}
                            >
                                {item.label}
                            </Link>
                        ))}
                    </nav>
                </div>

                <div className="flex items-center gap-4 md:gap-6">
                    <div data-tour="credits" className="hidden md:block">
                        <CreditWidget />
                    </div>
                    {SECONDARY_NAV.map((item) => (
                        <Link
                            key={item.key}
                            href={item.href}
                            data-tour={item.tourId}
                            className={`hidden md:inline ${linkClass}`}
                            style={{ color: isActive(item.href) ? ACCENT : DIM }}
                        >
                            {item.label}
                        </Link>
                    ))}
                    <button onClick={handleSignOut} className={`flex items-center gap-1.5 ${linkClass}`} style={{ color: DIM }} aria-label="Sign out">
                        <LogOut className="h-3.5 w-3.5" />
                        <span className="hidden sm:inline">SIGN OUT</span>
                    </button>
                </div>
            </div>
        </header>
    )
}
