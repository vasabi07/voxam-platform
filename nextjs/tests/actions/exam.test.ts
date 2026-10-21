/**
 * Server Action Tests - Exam Actions
 *
 * Tests for app/exam/actions.ts
 *
 * Covers:
 * 1. getExamReport - auth + ownership-scoped report fetch
 */

import { describe, it, expect, vi, beforeEach } from 'vitest'

const { mockGetUser, mockGetSession, mockCorrectionReport, mockExamSession } = vi.hoisted(() => {
  return {
    mockGetUser: vi.fn(),
    mockGetSession: vi.fn(),
    mockCorrectionReport: {
      findFirst: vi.fn(),
    },
    mockExamSession: {
      findFirst: vi.fn(),
    },
  }
})

vi.mock('@/lib/supabase/server', () => ({
  createClient: vi.fn(() => ({
    auth: {
      getUser: mockGetUser,
      getSession: mockGetSession,
    },
  })),
}))

vi.mock('@/lib/prisma', () => ({
  db: {
    correctionReport: mockCorrectionReport,
    examSession: mockExamSession,
  },
}))

import { getExamReport } from '@/app/exam/actions'

describe('Exam Server Actions', () => {
  beforeEach(() => {
    vi.clearAllMocks()
    mockGetUser.mockResolvedValue({
      data: { user: { id: 'test-user-id', email: 'test@example.com' } },
      error: null,
    })
  })

  describe('getExamReport()', () => {
    it('returns error when not authenticated', async () => {
      mockGetUser.mockResolvedValue({ data: { user: null }, error: null })

      const result = await getExamReport('session-123')

      expect(result.success).toBe(false)
      expect(result.error).toBe('Not authenticated')
      expect(mockCorrectionReport.findFirst).not.toHaveBeenCalled()
    })

    it('scopes the query to the authenticated user (IDOR guard)', async () => {
      mockCorrectionReport.findFirst.mockResolvedValue(null)

      await getExamReport('session-123')

      expect(mockCorrectionReport.findFirst).toHaveBeenCalledWith(
        expect.objectContaining({
          where: expect.objectContaining({
            examSessionId: 'session-123',
            examSession: { userId: 'test-user-id' },
          }),
        })
      )
    })

    it('returns "Report not found" when session belongs to another user', async () => {
      // Prisma returns null because the userId scope eliminates the row
      mockCorrectionReport.findFirst.mockResolvedValue(null)

      const result = await getExamReport('someone-elses-session')

      expect(result.success).toBe(false)
      expect(result.error).toBe('Report not found')
    })

    it('reports failure when correction is marked FAILED', async () => {
      mockCorrectionReport.findFirst.mockResolvedValue(null)
      mockExamSession.findFirst.mockResolvedValue({ correctionStatus: 'FAILED' })

      const result = await getExamReport('session-123')

      expect(result.success).toBe(false)
      expect('failed' in result && result.failed).toBe(true)
      expect(mockExamSession.findFirst).toHaveBeenCalledWith(
        expect.objectContaining({ where: { id: 'session-123', userId: 'test-user-id' } }),
      )
    })

    it('returns the report when the session belongs to the user', async () => {
      const fakeReport = {
        id: 'report-1',
        examSessionId: 'session-123',
        examSession: {
          userId: 'test-user-id',
          document: { id: 'doc-1', title: 'CLAT Mock' },
          questionPaper: { id: 'qp-1' },
        },
      }
      mockCorrectionReport.findFirst.mockResolvedValue(fakeReport)

      const result = await getExamReport('session-123')

      expect(result.success).toBe(true)
      expect(result.report).toEqual(fakeReport)
    })

    it('returns failure on database error', async () => {
      mockCorrectionReport.findFirst.mockRejectedValue(new Error('db down'))

      const result = await getExamReport('session-123')

      expect(result.success).toBe(false)
      expect(result.error).toBe('Failed to fetch report')
    })
  })
})
