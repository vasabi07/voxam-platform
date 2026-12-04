"use server"

import { headers } from "next/headers"
import { createClient } from "@/lib/supabase/server"
import { ensureUserAndTrial, productForPath, regionFromCountry } from "@/lib/auth/account"
import { postLoginPath } from "@/lib/auth/post-login"

/**
 * Called by the login page right after a password sign-in (OAuth sign-ins do
 * the same work in app/auth/callback/route.ts). Creates the User row and the
 * trial Entitlement for the product the user signed in to, and returns the
 * safe page to open next.
 *
 * The user id comes from the verified session, never from the client.
 */
export async function finishPasswordSignIn(rawNext: string | null): Promise<{ next: string }> {
  const h = await headers()
  const next = postLoginPath(rawNext, h.get("host"))

  const supabase = await createClient()
  const { data: { user } } = await supabase.auth.getUser()
  if (!user) return { next: "/login" }

  try {
    await ensureUserAndTrial(user, productForPath(next), regionFromCountry(h.get("x-vercel-ip-country")))
  } catch (err) {
    console.error("[Auth] ensureUserAndTrial failed after password sign-in:", err)
  }
  return { next }
}
