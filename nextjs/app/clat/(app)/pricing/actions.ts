"use server"

import { listPlans } from "@/lib/plans"
import { Product } from "@/app/generated/prisma"
import type { Plan } from "@/app/generated/prisma"

/**
 * Return active CLAT plans. CLAT is single-region ("universal") today, so
 * `region` is ignored — but the param stays for shape-symmetry with
 * `getWorkspacePlans` in case CLAT splits geographically later.
 */
export async function getCLATPlans(): Promise<Plan[]> {
  return listPlans(Product.CLAT, "universal")
}
