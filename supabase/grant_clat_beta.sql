-- Grant a CLAT beta entitlement to a single user (mirror of grant_workspace_beta.sql).
-- Run in the Supabase SQL editor (or psql with DATABASE_URL). Idempotent.
--
-- Normally a CLAT entitlement is created at OAuth sign-in through a /clat
-- redirect (nextjs/app/auth/callback/route.ts, Plan code 'free-trial': 15 voice
-- minutes, 50 chat). Password sign-in skips that callback, so use this to grant
-- one by hand. Numbers match the paid Plan 'clat-2027' (300 voice minutes,
-- unlimited chat -1, no workspace pages); validUntil NULL means no expiry
-- (python/credits.py treats NULL as not expired).
--
-- Usage: replace the single user-id placeholder in the VALUES row below with the
-- auth.users id (UUID) and run.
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
  'CLAT',
  300,
  0,
  -1,
  now(),
  now()
)
ON CONFLICT ("userId", "product") DO UPDATE
  SET "voiceMinutesGranted" = 300,
      "pagesGranted"        = 0,
      "chatMessagesGranted" = -1,
      "voiceMinutesUsed"    = 0,
      "pagesUsed"           = 0,
      "chatMessagesUsed"    = 0,
      "updatedAt"           = now();
