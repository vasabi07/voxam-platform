import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { renderHook, act, waitFor } from '@testing-library/react'
import { useChatStream } from '@/hooks/useChatStream'

// Build a fetch Response whose body streams the given SSE events.
function sseResponse(events: object[]): Response {
  const encoder = new TextEncoder()
  const body = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const e of events) controller.enqueue(encoder.encode(`data: ${JSON.stringify(e)}\n\n`))
      controller.close()
    },
  })
  return { ok: true, body, json: async () => ({}) } as unknown as Response
}

describe('useChatStream', () => {
  let originalFetch: typeof global.fetch

  beforeEach(() => {
    originalFetch = global.fetch
  })

  afterEach(() => {
    global.fetch = originalFetch
    vi.restoreAllMocks()
  })

  it('streams tokens into the assistant message', async () => {
    global.fetch = vi.fn().mockResolvedValue(
      sseResponse([
        { type: 'thread', id: 't1' },
        { type: 'token', content: 'Hello' },
        { type: 'token', content: '!' },
        { type: 'done' },
      ])
    ) as unknown as typeof fetch

    const { result } = renderHook(() => useChatStream('t1'))
    await act(async () => {
      await result.current.sendMessage('hi')
    })

    expect(result.current.messages.map((m) => [m.role, m.content])).toEqual([
      ['user', 'hi'],
      ['assistant', 'Hello!'],
    ])
  })

  it('does not replace the messages it is streaming when the new thread id comes back through props', async () => {
    const fetchMock = vi.fn().mockResolvedValue(
      sseResponse([
        { type: 'thread', id: 'new-thread' },
        { type: 'token', content: 'Hello! How can I assist you today?' },
        { type: 'done' },
      ])
    )
    global.fetch = fetchMock as unknown as typeof fetch

    // Starts as a brand-new chat (no thread id), like /workspace/chat before the first send.
    const { result, rerender } = renderHook(({ threadId }) => useChatStream(threadId), {
      initialProps: { threadId: null as string | null },
    })

    await act(async () => {
      await result.current.sendMessage('hi')
    })
    expect(result.current.messages).toHaveLength(2)

    // The page puts the new thread id into the URL, so the hook now receives it as a prop.
    rerender({ threadId: 'new-thread' })
    fetchMock.mockClear()

    let hasMessages: boolean | undefined
    await act(async () => {
      hasMessages = await result.current.loadHistory()
    })

    // The history fetch is skipped and the local messages are untouched.
    expect(fetchMock).not.toHaveBeenCalled()
    expect(hasMessages).toBe(true)
    expect(result.current.messages.map((m) => m.content)).toEqual(['hi', 'Hello! How can I assist you today?'])
  })

  it('still loads history for a thread it did not create', async () => {
    global.fetch = vi.fn().mockResolvedValue({
      ok: true,
      json: async () => ({
        messages: [
          { id: 'a', role: 'user', content: 'earlier question' },
          { id: 'b', role: 'assistant', content: 'earlier answer' },
        ],
      }),
    }) as unknown as typeof fetch

    const { result } = renderHook(() => useChatStream('existing-thread'))
    await act(async () => {
      await result.current.loadHistory()
    })

    await waitFor(() => expect(result.current.messages).toHaveLength(2))
    expect(result.current.messages.every((m) => m.isFromHistory)).toBe(true)
    expect(global.fetch).toHaveBeenCalledWith('/api/chat/threads/existing-thread/messages')
  })
})
