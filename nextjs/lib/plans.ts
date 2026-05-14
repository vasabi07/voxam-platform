import { db } from "@/lib/prisma";
import type { Plan, Product } from "@/app/generated/prisma";

export type Region = "india" | "global";

/**
 * Look up a Plan row by (product, code, region).
 *
 * Region is checked first, then the universal (`region = "universal"`) fallback.
 * Returns null if no matching plan exists or the plan is inactive.
 *
 * Plans live in Postgres (seeded via `prisma/seed.ts`). See
 * `docs/clat_workspace_architecture.md` for the canonical model.
 */
export async function getPlan(
  product: Product,
  code: string,
  region?: string | null
): Promise<Plan | null> {
  if (region && region !== "universal") {
    const regional = await db.plan.findFirst({
      where: { product, code, region, active: true },
    });
    if (regional) return regional;
  }
  return db.plan.findFirst({
    where: { product, code, region: "universal", active: true },
  });
}

/**
 * List all active plans for a product+region (e.g. for a pricing page).
 * Includes universal plans.
 */
export async function listPlans(
  product: Product,
  region?: string | null
): Promise<Plan[]> {
  const regions = region && region !== "universal" ? [region, "universal"] : ["universal"];
  return db.plan.findMany({
    where: { product, active: true, region: { in: regions } },
    orderBy: { priceMinor: "asc" },
  });
}
