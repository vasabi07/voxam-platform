-- TODO: Run this SQL in Supabase Dashboard → SQL Editor before deploying.
-- These functions are called by credits.py via supabase.rpc().
-- Without them, all deduct_voice_minutes / deduct_chat_message / deduct_pages calls will fail.

CREATE OR REPLACE FUNCTION increment_voice_minutes_used(p_user_id uuid, p_amount int)
RETURNS void AS $$
  UPDATE "User" SET "voiceMinutesUsed" = "voiceMinutesUsed" + p_amount WHERE id = p_user_id;
$$ LANGUAGE sql;

CREATE OR REPLACE FUNCTION increment_chat_messages_used(p_user_id uuid, p_amount int)
RETURNS void AS $$
  UPDATE "User" SET "chatMessagesUsed" = "chatMessagesUsed" + p_amount WHERE id = p_user_id;
$$ LANGUAGE sql;

CREATE OR REPLACE FUNCTION increment_pages_used(p_user_id uuid, p_amount int)
RETURNS void AS $$
  UPDATE "User" SET "pagesUsed" = "pagesUsed" + p_amount WHERE id = p_user_id;
$$ LANGUAGE sql;
