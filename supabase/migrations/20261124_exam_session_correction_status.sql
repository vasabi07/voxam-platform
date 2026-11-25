-- Add the correction-pipeline state columns that nextjs/prisma/schema.prisma
-- declares on ExamSession but the cloud database never received.
--
-- Without them, Prisma queries on ExamSession that read all columns fail with
-- P2022 ("column does not exist"), and the results page cannot tell a failed
-- correction from a pending one. python/tasks/correction.py writes these.
--
-- Additive and safe to re-run. Existing rows get correctionStatus = PENDING.
-- Applied to the cloud project on 2026-11-24 (see SPRINT_LOG.md).
-- Do NOT use `prisma db push` for this: the database has legacy columns
-- (CorrectionReport, LearnSession, QuestionPaper) that Prisma does not know.

DO $$ BEGIN
  CREATE TYPE "CorrectionStatus" AS ENUM ('PENDING', 'RUNNING', 'DONE', 'FAILED');
EXCEPTION WHEN duplicate_object THEN NULL; END $$;

ALTER TABLE "ExamSession"
  ADD COLUMN IF NOT EXISTS "correctionStatus" "CorrectionStatus" NOT NULL DEFAULT 'PENDING',
  ADD COLUMN IF NOT EXISTS "correctionError" TEXT;
