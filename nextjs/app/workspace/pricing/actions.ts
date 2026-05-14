"use server"

import { listPlans } from "@/lib/plans"
import { Product } from "@/app/generated/prisma"
import type { Plan } from "@/app/generated/prisma"

/**
 * Return active Workspace plans for the user's region (plus universal plans).
 * Used by the pricing page to render cards from DB rows instead of hardcoded
 * constants. Description/icon/popular metadata still lives client-side.
 */
export async function getWorkspacePlans(region: string): Promise<Plan[]> {
  return listPlans(Product.WORKSPACE, region)
}
