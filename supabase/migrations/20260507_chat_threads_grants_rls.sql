-- ============================================================
-- ChatThread + ChatMessage: grants + RLS
-- Tables themselves are created by `prisma db push` from
-- nextjs/prisma/schema.prisma. This file only handles Supabase-specific
-- concerns (role grants + RLS), which Prisma doesn't manage.
--
-- Run in: Supabase Dashboard → SQL Editor (or via DATABASE_URL with psql).
-- Idempotent — safe to re-run.
-- ============================================================

-- 1. Grants — service_role needs explicit access to Prisma-created tables.
--    The Python backend uses service_role and bypasses RLS, but still needs
--    SELECT/INSERT/UPDATE/DELETE grants like any Postgres role.
GRANT ALL ON TABLE "ChatThread"  TO service_role;
GRANT ALL ON TABLE "ChatMessage" TO service_role;
GRANT ALL ON TABLE "ChatThread"  TO authenticated;
GRANT ALL ON TABLE "ChatMessage" TO authenticated;

-- 2. Enable RLS so the public anon key can't read other users' threads.
ALTER TABLE "ChatThread"  ENABLE ROW LEVEL SECURITY;
ALTER TABLE "ChatMessage" ENABLE ROW LEVEL SECURITY;

-- 3. Policies — owner-only access for authenticated users.
--    Service role bypasses these (it's the Python backend, trusted).
DROP POLICY IF EXISTS "chat_thread_select_own"  ON "ChatThread";
DROP POLICY IF EXISTS "chat_thread_insert_own"  ON "ChatThread";
DROP POLICY IF EXISTS "chat_thread_update_own"  ON "ChatThread";
DROP POLICY IF EXISTS "chat_thread_delete_own"  ON "ChatThread";

CREATE POLICY "chat_thread_select_own" ON "ChatThread"
  FOR SELECT USING ((select auth.uid())::text = "userId");
CREATE POLICY "chat_thread_insert_own" ON "ChatThread"
  FOR INSERT WITH CHECK ((select auth.uid())::text = "userId");
CREATE POLICY "chat_thread_update_own" ON "ChatThread"
  FOR UPDATE USING ((select auth.uid())::text = "userId");
CREATE POLICY "chat_thread_delete_own" ON "ChatThread"
  FOR DELETE USING ((select auth.uid())::text = "userId");

-- ChatMessage policies are scoped via thread ownership
DROP POLICY IF EXISTS "chat_message_select_via_thread" ON "ChatMessage";
DROP POLICY IF EXISTS "chat_message_insert_via_thread" ON "ChatMessage";
DROP POLICY IF EXISTS "chat_message_update_via_thread" ON "ChatMessage";
DROP POLICY IF EXISTS "chat_message_delete_via_thread" ON "ChatMessage";

CREATE POLICY "chat_message_select_via_thread" ON "ChatMessage"
  FOR SELECT USING (EXISTS (
    SELECT 1 FROM "ChatThread"
    WHERE "ChatThread"."id" = "ChatMessage"."threadId"
      AND "ChatThread"."userId" = (select auth.uid())::text
  ));
CREATE POLICY "chat_message_insert_via_thread" ON "ChatMessage"
  FOR INSERT WITH CHECK (EXISTS (
    SELECT 1 FROM "ChatThread"
    WHERE "ChatThread"."id" = "ChatMessage"."threadId"
      AND "ChatThread"."userId" = (select auth.uid())::text
  ));
CREATE POLICY "chat_message_update_via_thread" ON "ChatMessage"
  FOR UPDATE USING (EXISTS (
    SELECT 1 FROM "ChatThread"
    WHERE "ChatThread"."id" = "ChatMessage"."threadId"
      AND "ChatThread"."userId" = (select auth.uid())::text
  ));
CREATE POLICY "chat_message_delete_via_thread" ON "ChatMessage"
  FOR DELETE USING (EXISTS (
    SELECT 1 FROM "ChatThread"
    WHERE "ChatThread"."id" = "ChatMessage"."threadId"
      AND "ChatThread"."userId" = (select auth.uid())::text
  ));
