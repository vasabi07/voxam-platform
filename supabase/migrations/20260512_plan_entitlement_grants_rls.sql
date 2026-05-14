-- ============================================================
-- Plan + Entitlement: grants + RLS
--
-- Tables themselves are created by `prisma db push` from
-- nextjs/prisma/schema.prisma. This file only handles Supabase-specific
-- concerns (role grants + RLS), which Prisma doesn't manage.
--
-- Without these grants, `python/credits.py` RPCs that touch Entitlement
-- fail with "permission denied for table Entitlement" (Postgres 42501)
-- even when using SERVICE_ROLE_KEY — because the SQL function executes
-- under the caller's role, not as the table owner.
--
-- Run in: Supabase Dashboard → SQL Editor (or via DATABASE_URL with psql).
-- Idempotent — safe to re-run.
-- ============================================================

-- 1. Grants — service_role bypasses RLS but still needs SELECT/INSERT/UPDATE/DELETE.
GRANT ALL ON TABLE "Plan"         TO service_role;
GRANT ALL ON TABLE "Entitlement"  TO service_role;
GRANT ALL ON TABLE "Plan"         TO authenticated;
GRANT ALL ON TABLE "Entitlement"  TO authenticated;

-- Plan is public catalog data — read-only for anonymous visitors (pricing page).
GRANT SELECT ON TABLE "Plan" TO anon;

-- Product enum: needed for the increment_*_used RPCs that cast text → "Product".
-- Public USAGE is the Postgres default, but make it explicit so this file is
-- self-contained.
GRANT USAGE ON TYPE "Product" TO service_role, authenticated, anon;

-- 2. RLS. service_role bypasses these; they constrain `anon` and `authenticated`
--    (i.e. the browser-side anon/authenticated Supabase client).
ALTER TABLE "Plan"        ENABLE ROW LEVEL SECURITY;
ALTER TABLE "Entitlement" ENABLE ROW LEVEL SECURITY;

-- Plan: public read of active plans (pricing page can query directly).
DROP POLICY IF EXISTS "plan_select_active"   ON "Plan";
CREATE POLICY "plan_select_active" ON "Plan"
  FOR SELECT USING (active = true);

-- Entitlement: a user can only see their own row. Writes happen server-side
-- via service_role only — no INSERT/UPDATE/DELETE policy means PostgREST
-- denies those for anon/authenticated.
DROP POLICY IF EXISTS "entitlement_select_own" ON "Entitlement";
CREATE POLICY "entitlement_select_own" ON "Entitlement"
  FOR SELECT USING ((select auth.uid())::text = "userId");
