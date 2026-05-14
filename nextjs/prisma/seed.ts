/**
 * Seed `Plan` rows for VOXAM products.
 *
 * Idempotent: uses upsert keyed on the @@unique([product, code, region]) tuple.
 * Run via:
 *   cd nextjs && npx tsx prisma/seed.ts
 * Or as part of:
 *   npx prisma db seed
 *
 * Canonical plan source: docs/clat_workspace_architecture.md
 *
 * Pricing mirrors:
 *   - Workspace: nextjs/lib/plans.ts (legacy table — to be removed once
 *     callers fully migrate to DB lookups).
 *   - CLAT: /clat landing page (₹4,999 one-time term-pass).
 */
import { PrismaPg } from '@prisma/adapter-pg'
import { Pool } from 'pg'
import { PrismaClient, Product } from '../app/generated/prisma'
import * as dotenv from 'dotenv'

dotenv.config()

const pool = new Pool({ connectionString: process.env.DATABASE_URL })
const adapter = new PrismaPg(pool)
const db = new PrismaClient({ adapter })

type PlanSeed = {
  id: string
  product: Product
  code: string
  displayName: string
  region: string
  priceMinor: number
  currency: string
  voiceMinutes: number
  pages: number
  chatMessages: number
  termDays: number | null
  validUntilDate: Date | null
}

// CLAT exam date for the 2027 cohort. Term-pass entitlement expires on this date.
const CLAT_2027_VALID_UNTIL = new Date('2027-05-01T00:00:00.000Z')

const plans: PlanSeed[] = [
  // ─── CLAT ─────────────────────────────────────────────────────────────────
  {
    id: 'clat-trial',
    product: Product.CLAT,
    code: 'free-trial',
    displayName: 'CLAT Free Trial',
    region: "universal",
    priceMinor: 0,
    currency: 'INR',
    voiceMinutes: 15,
    pages: 0,
    chatMessages: 50,
    termDays: null,
    validUntilDate: null,
  },
  {
    id: 'clat-2027',
    product: Product.CLAT,
    code: 'clat-2027',
    displayName: 'CLAT 2027 Full Access',
    region: "universal",
    priceMinor: 499900, // ₹4,999
    currency: 'INR',
    voiceMinutes: 300,
    pages: 0,
    chatMessages: -1, // unlimited
    termDays: null,
    validUntilDate: CLAT_2027_VALID_UNTIL,
  },

  // ─── Workspace (India) ────────────────────────────────────────────────────
  {
    id: 'workspace-free-trial',
    product: Product.WORKSPACE,
    code: 'free-trial',
    displayName: 'Workspace Free Trial',
    region: "universal",
    priceMinor: 0,
    currency: 'INR',
    voiceMinutes: 15,
    pages: 3,
    chatMessages: 100,
    termDays: null,
    validUntilDate: null,
  },
  {
    id: 'workspace-starter-in',
    product: Product.WORKSPACE,
    code: 'starter',
    displayName: 'Starter',
    region: 'india',
    priceMinor: 39900, // ₹399
    currency: 'INR',
    voiceMinutes: 100,
    pages: 100,
    chatMessages: 500,
    termDays: null,
    validUntilDate: null,
  },
  {
    id: 'workspace-standard-in',
    product: Product.WORKSPACE,
    code: 'standard',
    displayName: 'Standard',
    region: 'india',
    priceMinor: 69900,
    currency: 'INR',
    voiceMinutes: 200,
    pages: 250,
    chatMessages: 1000,
    termDays: null,
    validUntilDate: null,
  },
  {
    id: 'workspace-achiever-in',
    product: Product.WORKSPACE,
    code: 'achiever',
    displayName: 'Achiever',
    region: 'india',
    priceMinor: 129900,
    currency: 'INR',
    voiceMinutes: 350,
    pages: 500,
    chatMessages: 1500,
    termDays: null,
    validUntilDate: null,
  },
  {
    id: 'workspace-topup-in',
    product: Product.WORKSPACE,
    code: 'topup',
    displayName: 'Top-Up',
    region: 'india',
    priceMinor: 19900,
    currency: 'INR',
    voiceMinutes: 60,
    pages: 0,
    chatMessages: 0,
    termDays: null,
    validUntilDate: null,
  },

  // ─── Workspace (Global / USD) ─────────────────────────────────────────────
  {
    id: 'workspace-starter-global',
    product: Product.WORKSPACE,
    code: 'starter',
    displayName: 'Starter',
    region: 'global',
    priceMinor: 999, // $9.99
    currency: 'USD',
    voiceMinutes: 120,
    pages: 150,
    chatMessages: 500,
    termDays: null,
    validUntilDate: null,
  },
  {
    id: 'workspace-standard-global',
    product: Product.WORKSPACE,
    code: 'standard',
    displayName: 'Standard',
    region: 'global',
    priceMinor: 1999,
    currency: 'USD',
    voiceMinutes: 250,
    pages: 350,
    chatMessages: 1000,
    termDays: null,
    validUntilDate: null,
  },
  {
    id: 'workspace-achiever-global',
    product: Product.WORKSPACE,
    code: 'achiever',
    displayName: 'Achiever',
    region: 'global',
    priceMinor: 2999,
    currency: 'USD',
    voiceMinutes: 400,
    pages: 700,
    chatMessages: 1500,
    termDays: null,
    validUntilDate: null,
  },
  {
    id: 'workspace-topup-global',
    product: Product.WORKSPACE,
    code: 'topup',
    displayName: 'Top-Up',
    region: 'global',
    priceMinor: 599,
    currency: 'USD',
    voiceMinutes: 60,
    pages: 0,
    chatMessages: 0,
    termDays: null,
    validUntilDate: null,
  },
]

async function main() {
  console.log(`Seeding ${plans.length} Plan rows…`)
  for (const p of plans) {
    await db.plan.upsert({
      where: {
        product_code_region: {
          product: p.product,
          code: p.code,
          region: p.region,
        },
      },
      create: { ...p, active: true },
      update: {
        displayName: p.displayName,
        priceMinor: p.priceMinor,
        currency: p.currency,
        voiceMinutes: p.voiceMinutes,
        pages: p.pages,
        chatMessages: p.chatMessages,
        termDays: p.termDays,
        validUntilDate: p.validUntilDate,
        active: true,
      },
    })
    console.log(`  ✓ ${p.id}  (${p.product}/${p.code}/${p.region ?? 'universal'})  ${p.currency} ${p.priceMinor / 100}`)
  }
  console.log('Done.')
}

main()
  .catch((e) => {
    console.error(e)
    process.exit(1)
  })
  .finally(async () => {
    await db.$disconnect()
  })
