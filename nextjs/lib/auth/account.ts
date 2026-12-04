/**
 * Server-only account helpers.
 *
 * One Supabase account per person, one `User` row, and one `Entitlement` row
 * per product the person has signed up for (CLAT, WORKSPACE). The product is
 * picked from where they signed in: a `next` under /clat means CLAT, anything
 * else means WORKSPACE.
 *
 * `ensureUserAndTrial` runs after every successful sign-in (OAuth callback and
 * password sign-in) so the rows exist before any page or exam needs them.
 * `hasEntitlement` is what the product gates check.
 */
import type { User as AuthUser } from "@supabase/supabase-js"
import { db } from "@/lib/prisma"
import { Product } from "@/app/generated/prisma"

export function productForPath(path: string): Product {
  return path === "/clat" || path.startsWith("/clat/") ? Product.CLAT : Product.WORKSPACE
}

/**
 * Region from the edge's country header only. The `region` cookie can be set
 * by anyone with `?region=`, and User.region drives pricing, so it is never
 * read here. No header (local dev) keeps the old default, "india".
 */
export function regionFromCountry(country: string | null | undefined): "india" | "global" {
  if (!country) return "india"
  return country.toUpperCase() === "IN" ? "india" : "global"
}

/** Create the trial Entitlement for user x product if it does not exist yet. */
async function ensureTrialEntitlement(userId: string, product: Product) {
  const existing = await db.entitlement.findUnique({
    where: { userId_product: { userId, product } },
  })
  if (existing) return

  const trial = await db.plan.findFirst({
    where: { product, code: "free-trial", active: true },
  })
  if (!trial) {
    console.warn(`[Auth] No free-trial Plan seeded for ${product}; creating empty Entitlement`)
  }

  const validUntil =
    trial?.validUntilDate ??
    (trial?.termDays ? new Date(Date.now() + trial.termDays * 86_400_000) : null)

  // upsert, not create: two sign-ins racing must not hit the unique index.
  await db.entitlement.upsert({
    where: { userId_product: { userId, product } },
    update: {},
    create: {
      userId,
      product,
      voiceMinutesGranted: trial?.voiceMinutes ?? 0,
      pagesGranted: trial?.pages ?? 0,
      chatMessagesGranted: trial?.chatMessages ?? 0,
      validUntil,
    },
  })
}

/**
 * Make sure the User row and the trial Entitlement for `product` exist.
 * Returns true when the User row was created by this call (a new account).
 */
export async function ensureUserAndTrial(
  authUser: AuthUser,
  product: Product,
  region: "india" | "global",
): Promise<{ created: boolean; name: string }> {
  const name =
    authUser.user_metadata?.full_name ||
    authUser.user_metadata?.name ||
    authUser.email?.split("@")[0] ||
    "User"

  const existing = await db.user.findUnique({
    where: { id: authUser.id },
    select: { id: true },
  })

  await db.user.upsert({
    where: { id: authUser.id },
    update: {},
    create: { id: authUser.id, email: authUser.email || "", name, region },
  })
  await ensureTrialEntitlement(authUser.id, product)

  return { created: !existing, name }
}

/** True when the user has an Entitlement row for `product` (any balance). */
export async function hasEntitlement(userId: string, product: Product): Promise<boolean> {
  const row = await db.entitlement.findUnique({
    where: { userId_product: { userId, product } },
    select: { id: true },
  })
  return !!row
}
