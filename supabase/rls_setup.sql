-- ============================================================
-- Voxam RLS Setup (Enable RLS + Policies) — original tables
-- Run this in: Supabase Dashboard → SQL Editor
--
-- This file covers RLS for the tables that existed at project inception.
-- Newer tables get their own migration files under supabase/migrations/:
--   - 20260507_chat_threads_grants_rls.sql  (ChatThread, ChatMessage)
--   - 20260512_plan_entitlement_grants_rls.sql  (Plan, Entitlement)
--
-- IMPORTANT: The CREATE POLICY statements error if a policy already exists.
-- If re-running, drop the policy first. ALTER TABLE statements are idempotent.
-- ============================================================

-- ============================================================
-- Step 1: ENABLE RLS on all tables
-- (Without this, policies are ignored and tables are wide open)
-- ============================================================
ALTER TABLE "User" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "Document" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "ExamSession" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "CorrectionReport" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "QuestionPaper" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "Transaction" ENABLE ROW LEVEL SECURITY;
ALTER TABLE "LearnSession" ENABLE ROW LEVEL SECURITY;

-- ============================================================
-- Step 2: Policies (users can only access their own data)
--
-- Note: The Python backend uses SERVICE_ROLE_KEY which bypasses
-- RLS entirely. These policies only restrict access via the
-- public anon key (Supabase REST API / frontend).
-- ============================================================

-- USER policies
CREATE POLICY "user_select_own" ON "User"
  FOR SELECT USING ((select auth.uid())::text = id);

CREATE POLICY "user_update_own" ON "User"
  FOR UPDATE USING ((select auth.uid())::text = id);

-- DOCUMENT policies
CREATE POLICY "document_select_own" ON "Document"
  FOR SELECT USING ((select auth.uid())::text = "userId");

CREATE POLICY "document_insert_own" ON "Document"
  FOR INSERT WITH CHECK ((select auth.uid())::text = "userId");

CREATE POLICY "document_update_own" ON "Document"
  FOR UPDATE USING ((select auth.uid())::text = "userId");

CREATE POLICY "document_delete_own" ON "Document"
  FOR DELETE USING ((select auth.uid())::text = "userId");

-- QUESTION PAPER policies
CREATE POLICY "qp_select_own" ON "QuestionPaper"
  FOR SELECT USING ((select auth.uid())::text = "userId");

CREATE POLICY "qp_insert_own" ON "QuestionPaper"
  FOR INSERT WITH CHECK ((select auth.uid())::text = "userId");

-- EXAM SESSION policies
CREATE POLICY "session_select_own" ON "ExamSession"
  FOR SELECT USING ((select auth.uid())::text = "userId");

CREATE POLICY "session_insert_own" ON "ExamSession"
  FOR INSERT WITH CHECK ((select auth.uid())::text = "userId");

CREATE POLICY "session_update_own" ON "ExamSession"
  FOR UPDATE USING ((select auth.uid())::text = "userId");

-- CORRECTION REPORT policies (joins through ExamSession for ownership)
CREATE POLICY "report_select_own" ON "CorrectionReport"
  FOR SELECT USING (
    EXISTS (
      SELECT 1 FROM "ExamSession"
      WHERE "ExamSession".id = "CorrectionReport"."examSessionId"
      AND "ExamSession"."userId" = (select auth.uid())::text
    )
  );

-- LEARN SESSION policies
CREATE POLICY "learn_select_own" ON "LearnSession"
  FOR SELECT USING ((select auth.uid())::text = "userId");

CREATE POLICY "learn_insert_own" ON "LearnSession"
  FOR INSERT WITH CHECK ((select auth.uid())::text = "userId");

-- TRANSACTION policies
CREATE POLICY "transaction_select_own" ON "Transaction"
  FOR SELECT USING ((select auth.uid())::text = "userId");
