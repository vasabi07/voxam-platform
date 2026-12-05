import { NextResponse, type NextRequest } from 'next/server'
import { updateSession } from '@/lib/supabase/proxy'

// Backend pause switch. With BACKEND_PAUSED=true (Vercel environment variable, then redeploy) every page that needs
// the API goes to /paused; the landing pages, blog, legal pages and replays stay up. Turn it off by removing the
// variable and redeploying, after the server is back (docs/topics/deployment_notes.html, "Pausing the backend").
const PAUSED_PREFIXES = [
    '/login', '/signup', '/forgot-password', '/auth', '/workspace', '/exam',
    '/clat/daily', '/clat/mock', '/clat/pre-exam', '/clat/pricing', '/clat/beta', '/coming-soon',
]

export async function middleware(request: NextRequest) {
    if (process.env.BACKEND_PAUSED === 'true') {
        const path = request.nextUrl.pathname
        if (PAUSED_PREFIXES.some((p) => path === p || path.startsWith(p + '/'))) {
            return NextResponse.redirect(new URL('/paused', request.url))
        }
    }
    return await updateSession(request)
}

export const config = {
    matcher: [
        /*
         * Match all request paths except for the ones starting with:
         * - _next/static (static files)
         * - _next/image (image optimization files)
         * - favicon.ico (favicon file)
         * Feel free to modify this pattern to include more paths.
         */
        '/((?!_next/static|_next/image|favicon.ico|.*\\.(?:svg|png|jpg|jpeg|gif|webp)$).*)',
    ],
}
