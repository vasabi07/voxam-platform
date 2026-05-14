-- Atomic usage-counter increments on the Entitlement table.
-- Called by python/credits.py via supabase.rpc(...).
--
-- Run this SQL in Supabase Dashboard → SQL Editor after each schema change.
-- Without these functions, deduct_* calls in python/credits.py will fail.
--
-- Schema reference: nextjs/prisma/schema.prisma `model Entitlement`
-- Canonical plan: docs/clat_workspace_architecture.md

-- Drop the legacy User-column variants in case they exist from a previous deploy.
DROP FUNCTION IF EXISTS increment_voice_minutes_used(text, int);
DROP FUNCTION IF EXISTS increment_chat_messages_used(text, int);
DROP FUNCTION IF EXISTS increment_pages_used(text, int);

-- ============================================================================
-- Entitlement increments. p_product MUST be 'CLAT' or 'WORKSPACE'.
-- If no Entitlement row exists for (user, product), these are no-ops by
-- design — entitlement creation happens at signup / on payment webhook.
-- ============================================================================

CREATE OR REPLACE FUNCTION increment_voice_minutes_used(
    p_user_id text,
    p_product text,
    p_amount int
)
RETURNS void AS $$
  UPDATE "Entitlement"
    SET "voiceMinutesUsed" = "voiceMinutesUsed" + p_amount,
        "updatedAt" = NOW()
    WHERE "userId" = p_user_id
      AND product = p_product::"Product";
$$ LANGUAGE sql;

CREATE OR REPLACE FUNCTION increment_chat_messages_used(
    p_user_id text,
    p_product text,
    p_amount int
)
RETURNS void AS $$
  UPDATE "Entitlement"
    SET "chatMessagesUsed" = "chatMessagesUsed" + p_amount,
        "updatedAt" = NOW()
    WHERE "userId" = p_user_id
      AND product = p_product::"Product";
$$ LANGUAGE sql;

CREATE OR REPLACE FUNCTION increment_pages_used(
    p_user_id text,
    p_product text,
    p_amount int
)
RETURNS void AS $$
  UPDATE "Entitlement"
    SET "pagesUsed" = "pagesUsed" + p_amount,
        "updatedAt" = NOW()
    WHERE "userId" = p_user_id
      AND product = p_product::"Product";
$$ LANGUAGE sql;
