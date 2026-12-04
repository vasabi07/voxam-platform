import { createServerClient } from '@supabase/ssr'
import { NextResponse, type NextRequest } from 'next/server'

/**
 * Detect user region for geo-based pricing
 * Priority: query param > existing cookie > Vercel geo > default
 */
function detectRegion(request: NextRequest): string {
  // 1. Check query param (for local testing: ?region=global or ?region=india)
  const queryRegion = request.nextUrl.searchParams.get('region')
  if (queryRegion === 'india' || queryRegion === 'global') {
    return queryRegion
  }

  // 2. Check existing cookie (already detected)
  const cookieRegion = request.cookies.get('region')?.value
  if (cookieRegion === 'india' || cookieRegion === 'global') {
    return cookieRegion
  }

  // 3. Use Vercel's geo detection (works on Vercel Edge)
  // request.geo is available on Vercel Edge runtime
  const country = request.headers.get('x-vercel-ip-country') ||
    (request as unknown as { geo?: { country?: string } }).geo?.country

  if (country === 'IN') {
    return 'india'
  }

  // 4. Default to 'india' for local development (no geo available)
  //    Switch to 'global' if you want to test global pricing locally
  return country ? 'global' : 'india'
}

const REGION_COOKIE_OPTS = {
  httpOnly: false, // Allow JS to read it
  sameSite: 'lax',
  maxAge: 60 * 60 * 24 * 30, // 30 days
} as const

// Vercel kills middleware at ~25s; cap Supabase auth checks well under that
// so a slow/unreachable auth server never 504s a gated page. On timeout we
// fail-closed: treat as unauthenticated and redirect to /login.
const CLAIMS_TIMEOUT_MS = 4000

export async function updateSession(request: NextRequest) {
  const region = detectRegion(request)
  const pathname = request.nextUrl.pathname
  const hostname = request.headers.get('host') || ''
  const isClatSubdomain = hostname.startsWith('clat.voxam.in')
  const isProd = process.env.NODE_ENV === 'production'

  const setRegionCookie = (res: NextResponse) => {
    res.cookies.set('region', region, { ...REGION_COOKIE_OPTS, secure: isProd })
  }

  // Marketing surfaces stay public; everything else under product trees needs auth.
  // /clat/lawyer-review* (internal content-review pages that shipped the full question banks with answers to any
  // visitor) were removed on 4 Dec 2026; only the CLAT landing page is public.
  const isPublicMarketing = pathname === '/clat'
  // `/workspace` itself used to slip through: only `/workspace/...` matched.
  const isWorkspace = pathname === '/workspace' || pathname.startsWith('/workspace/')
  const requiresAuth =
    isWorkspace ||
    pathname.startsWith('/exam/') ||
    pathname === '/exam' ||
    (pathname.startsWith('/clat/') && !isPublicMarketing)

  // Fast path: routes that don't authorize on the user object skip Supabase
  // entirely. No round-trip on the landing page, marketing pages, /login,
  // /api/*, etc. A logged-in user's access token is refreshed on the next
  // gated navigation instead of on every page view — fine for our shape of
  // app and means a Supabase outage can't 504 the public site.
  if (!requiresAuth) {
    if (isClatSubdomain && pathname === '/') {
      const url = request.nextUrl.clone()
      url.pathname = '/clat'
      const rewrite = NextResponse.rewrite(url, { request })
      setRegionCookie(rewrite)
      return rewrite
    }
    const res = NextResponse.next({ request })
    setRegionCookie(res)
    return res
  }

  // Gated routes need verified claims. From here we pay the Supabase call,
  // but with a hard timeout so an auth-server hiccup degrades to a /login
  // redirect rather than a middleware timeout.
  let supabaseResponse = NextResponse.next({ request })
  setRegionCookie(supabaseResponse)

  // With Fluid compute, don't put this client in a global environment
  // variable. Always create a new one on each request.
  const supabase = createServerClient(
    process.env.NEXT_PUBLIC_SUPABASE_URL!,
    process.env.NEXT_PUBLIC_SUPABASE_PUBLISHABLE_KEY!,
    {
      cookies: {
        getAll() {
          return request.cookies.getAll()
        },
        setAll(cookiesToSet) {
          cookiesToSet.forEach(({ name, value }) => request.cookies.set(name, value))
          supabaseResponse = NextResponse.next({ request })
          setRegionCookie(supabaseResponse)
          cookiesToSet.forEach(({ name, value, options }) => supabaseResponse.cookies.set(name, value, options))
        },
      },
    }
  )

  // Do not run code between createServerClient and supabase.auth.getClaims().
  type ClaimsResult = Awaited<ReturnType<typeof supabase.auth.getClaims>>
  let user: NonNullable<ClaimsResult['data']>['claims'] | null = null
  try {
    const result = await Promise.race<ClaimsResult>([
      supabase.auth.getClaims(),
      new Promise<ClaimsResult>((_, reject) =>
        setTimeout(() => reject(new Error('supabase.auth.getClaims timeout')), CLAIMS_TIMEOUT_MS),
      ),
    ])
    user = result.data?.claims ?? null
  } catch (err) {
    console.error('[middleware] getClaims failed, treating request as unauthenticated:', err)
    user = null
  }

  const workspaceLive = process.env.NEXT_PUBLIC_WORKSPACE_LIVE === 'true'
  const isLiveProduct =
    pathname.startsWith('/clat/') ||
    pathname.startsWith('/exam/') ||
    pathname === '/exam' ||
    (isWorkspace && workspaceLive)

  // Not logged in (or claims timed out) → /login, preserving the original
  // destination on the `next` param.
  if (!user) {
    const url = request.nextUrl.clone()
    url.pathname = '/login'
    url.searchParams.set('next', pathname)
    return NextResponse.redirect(url)
  }

  // Logged in but landing on a not-yet-live product → coming-soon
  if (isWorkspace && !isLiveProduct) {
    const url = request.nextUrl.clone()
    url.pathname = '/coming-soon'
    const redirectResponse = NextResponse.redirect(url)
    supabaseResponse.cookies.getAll().forEach(cookie => {
      redirectResponse.cookies.set(cookie.name, cookie.value, cookie)
    })
    return redirectResponse
  }

  return supabaseResponse
}