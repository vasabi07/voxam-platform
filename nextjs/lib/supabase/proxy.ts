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

export async function updateSession(request: NextRequest) {
  let supabaseResponse = NextResponse.next({
    request,
  })

  // Detect region and set cookie
  const region = detectRegion(request)
  supabaseResponse.cookies.set('region', region, {
    httpOnly: false, // Allow JS to read it
    secure: process.env.NODE_ENV === 'production',
    sameSite: 'lax',
    maxAge: 60 * 60 * 24 * 30, // 30 days
  })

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
          supabaseResponse = NextResponse.next({
            request,
          })
          // Re-add region cookie after creating new response
          supabaseResponse.cookies.set('region', region, {
            httpOnly: false,
            secure: process.env.NODE_ENV === 'production',
            sameSite: 'lax',
            maxAge: 60 * 60 * 24 * 30,
          })
          cookiesToSet.forEach(({ name, value, options }) => supabaseResponse.cookies.set(name, value, options))
        },
      },
    }
  )

  // Do not run code between createServerClient and
  // supabase.auth.getClaims(). A simple mistake could make it very hard to debug
  // issues with users being randomly logged out.

  // IMPORTANT: If you remove getClaims() and you use server-side rendering
  // with the Supabase client, your users may be randomly logged out.
  const { data } = await supabase.auth.getClaims()

  const user = data?.claims

  const hostname = request.headers.get('host') || ''
  const isClatSubdomain = hostname.startsWith('clat.voxam.in')
  const pathname = request.nextUrl.pathname

  // Marketing surfaces stay public; everything else under product trees needs auth.
  const isPublicMarketing =
    pathname === '/clat' ||
    pathname.startsWith('/clat/lawyer-review')
  const requiresAuth =
    pathname.startsWith('/workspace/') ||
    pathname.startsWith('/exam/') ||
    pathname === '/exam' ||
    (pathname.startsWith('/clat/') && !isPublicMarketing)

  // Workspace launch gate. CLAT is live; the general workspace product hides
  // behind /coming-soon until NEXT_PUBLIC_WORKSPACE_LIVE=true.
  const workspaceLive = process.env.NEXT_PUBLIC_WORKSPACE_LIVE === 'true'
  const isLiveProduct =
    pathname.startsWith('/clat/') ||
    pathname.startsWith('/exam/') ||
    pathname === '/exam' ||
    (pathname.startsWith('/workspace/') && workspaceLive)

  // Not logged in + auth-required path → kick to landing
  if (!user && requiresAuth) {
    const url = request.nextUrl.clone()
    url.pathname = '/'
    return NextResponse.redirect(url)
  }

  // Logged in but landing on a not-yet-live product → coming-soon
  if (user && pathname.startsWith('/workspace/') && !isLiveProduct) {
    const url = request.nextUrl.clone()
    url.pathname = '/coming-soon'
    const redirectResponse = NextResponse.redirect(url)
    supabaseResponse.cookies.getAll().forEach(cookie => {
      redirectResponse.cookies.set(cookie.name, cookie.value, cookie)
    })
    return redirectResponse
  }

  // CLAT subdomain: rewrite root to /clat
  if (isClatSubdomain && pathname === '/') {
    const url = request.nextUrl.clone()
    url.pathname = '/clat'
    return NextResponse.rewrite(url, {
      request,
      headers: supabaseResponse.headers,
    })
  }

  // IMPORTANT: You *must* return the supabaseResponse object as it is. If you're
  // creating a new response object with NextResponse.next() make sure to:
  // 1. Pass the request in it, like so:
  //    const myNewResponse = NextResponse.next({ request })
  // 2. Copy over the cookies, like so:
  //    myNewResponse.cookies.setAll(supabaseResponse.cookies.getAll())
  // 3. Change the myNewResponse object to fit your needs, but avoid changing
  //    the cookies!
  // 4. Finally:
  //    return myNewResponse
  // If this is not done, you may be causing the browser and server to go out
  // of sync and terminate the user's session prematurely!

  return supabaseResponse
}