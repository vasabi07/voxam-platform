-- Grant WORKSPACE beta entitlement to a single user.
-- Run in Supabase SQL editor (or psql with DATABASE_URL) BEFORE the tester
-- signs in, or right after if they already have. Idempotent.
--
-- chatMessagesGranted = -1 is the "unlimited" sentinel
-- (see python/services/credits.py:94,192). pages/voiceMinutes use a
-- generous integer cap because the unlimited sentinel only applies to chat.
--
-- Usage: replace <user_id> with the auth.users id (UUID) and run.
-- Find a user id by email:
--   SELECT id, email FROM auth.users WHERE email = 'tester@example.com';

INSERT INTO "Entitlement" (
  "id",
  "userId",
  "product",
  "voiceMinutesGranted",
  "pagesGranted",
  "chatMessagesGranted",
  "createdAt",
  "updatedAt"
)
VALUES (
  gen_random_uuid(),
  '<user_id>',
  'WORKSPACE',
  500,
  500,
  -1,
  now(),
  now()
)
ON CONFLICT ("userId", "product") DO UPDATE
  SET "chatMessagesGranted" = -1,
      "pagesGranted"        = 500,
      "voiceMinutesGranted" = 500,
      "chatMessagesUsed"    = 0,
      "pagesUsed"           = 0,
      "voiceMinutesUsed"    = 0,
      "updatedAt"           = now();

-- Sanity check:
-- SELECT * FROM "Entitlement" WHERE "userId" = '<user_id>';
