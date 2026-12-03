import { useState, useCallback, useRef } from 'react'
import type { Activity } from '@/lib/chatActivity'

export interface Message {
  id: string
  role: 'user' | 'assistant'
  content: string
  toolCalls?: ToolCall[]
  isFromHistory?: boolean
  quote?: Quote | null
}

/** Text the user highlighted in an earlier message and asked about (highlight-and-ask). */
export interface Quote {
  messageId: string
  role: 'user' | 'assistant'
  text: string
}

export interface ToolCall {
  id: string
  name: string
  args: Record<string, unknown>
}

interface StreamEvent {
  type: 'thread' | 'token' | 'tool_call' | 'status' | 'done' | 'error'
  id?: string                 // thread id (when type='thread') or tool call id
  content?: string
  name?: string
  args?: Record<string, unknown>
  message?: string
}

/**
 * Multi-thread chat stream.
 *
 * - `threadId` is the persisted ChatThread.id. Pass `null` for a new thread —
 *   the backend will create one and emit a `{type:'thread', id}` event before
 *   the first token; consumers receive it via `onThreadCreated`.
 * - `docId` is only used when starting a new thread (scopes it to a document).
 *   For an existing thread the doc scope is read from the row server-side.
 * - History is loaded from Postgres via `/api/chat/threads/{id}/messages`.
 *   Redis is just a 24h TTL cache; rehydration on cache miss happens server-side.
 */
export function useChatStream(threadId: string | null, docId?: string) {
  const [messages, setMessages] = useState<Message[]>([])
  const [isStreaming, setIsStreaming] = useState(false)
  const [error, setError] = useState<string | null>(null)
  // What the agent is doing until the first word arrives (see lib/chatActivity.ts); null = nothing announced yet.
  const [activity, setActivity] = useState<Activity | null>(null)
  // Thread this hook instance created on a first send. When the parent then puts that
  // id into the URL, loadHistory re-runs; it must not replace the messages we are
  // still streaming with the (still empty) copy in Postgres.
  const ownThreadRef = useRef<string | null>(null)

  const sendMessage = useCallback(
    async (
      content: string,
      onThreadCreated?: (newThreadId: string) => void,
      quote?: Quote | null
    ) => {
      if (!content.trim() || isStreaming) return

      setError(null)
      setActivity(null)

      const userMsg: Message = {
        id: crypto.randomUUID(),
        role: 'user',
        content: content.trim(),
        quote: quote || null,
      }
      setMessages((prev) => [...prev, userMsg])

      const assistantId = crypto.randomUUID()
      const assistantMsg: Message = {
        id: assistantId,
        role: 'assistant',
        content: '',
        toolCalls: [],
      }
      setMessages((prev) => [...prev, assistantMsg])

      setIsStreaming(true)

      try {
        const res = await fetch('/api/chat/stream', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({
            message: content.trim(),
            thread_id: threadId,
            doc_id: docId,
            ...(quote ? { quote } : {}),
          }),
        })

        if (!res.ok) {
          const errorData = await res.json().catch(() => ({}))
          throw new Error(errorData.error || `Stream failed: ${res.status}`)
        }
        if (!res.body) throw new Error('No response body')

        const reader = res.body.getReader()
        const decoder = new TextDecoder()
        let buffer = ''

        while (true) {
          const { done, value } = await reader.read()
          if (done) break

          buffer += decoder.decode(value, { stream: true })
          const lines = buffer.split('\n\n')
          buffer = lines.pop() || ''

          for (const line of lines) {
            if (!line.startsWith('data: ')) continue

            try {
              const data: StreamEvent = JSON.parse(line.slice(6))

              if (data.type === 'thread' && data.id) {
                // Server tells us which thread we're in (newly created or resumed).
                if (!threadId) ownThreadRef.current = data.id
                onThreadCreated?.(data.id)
              } else if (data.type === 'status' && data.name) {
                setActivity({ name: data.name })
              } else if (data.type === 'token' && data.content) {
                setActivity(null)
                setMessages((prev) =>
                  prev.map((m) =>
                    m.id === assistantId
                      ? { ...m, content: m.content + data.content }
                      : m
                  )
                )
              } else if (data.type === 'tool_call' && data.name) {
                const toolCall: ToolCall = {
                  id: data.id || crypto.randomUUID(),
                  name: data.name,
                  args:
                    typeof data.args === 'object'
                      ? (data.args as Record<string, unknown>)
                      : {},
                }
                setActivity({ name: toolCall.name, args: toolCall.args })
                setMessages((prev) =>
                  prev.map((m) => {
                    if (m.id !== assistantId) return m
                    const existingIds = new Set((m.toolCalls || []).map((tc) => tc.id))
                    if (existingIds.has(toolCall.id)) return m
                    return { ...m, toolCalls: [...(m.toolCalls || []), toolCall] }
                  })
                )
              } else if (data.type === 'error') {
                setError(data.message || 'An error occurred')
              }
            } catch (parseError) {
              console.warn('Failed to parse SSE data:', line, parseError)
            }
          }
        }
      } catch (err) {
        const errorMessage = err instanceof Error ? err.message : 'Failed to send message'
        setError(errorMessage)
        setMessages((prev) => prev.filter((m) => m.id !== assistantId))
      } finally {
        setIsStreaming(false)
        setActivity(null)
      }
    },
    [threadId, docId, isStreaming]
  )

  /** Load history for an existing thread from Postgres. */
  const loadHistory = useCallback(async (): Promise<boolean> => {
    if (!threadId) {
      setMessages([])
      return false
    }
    // This instance created the thread and already holds its messages locally.
    if (threadId === ownThreadRef.current) return true
    try {
      const res = await fetch(`/api/chat/threads/${encodeURIComponent(threadId)}/messages`)
      const data = await res.json()
      const list = data.messages as
        | { id: string; role: string; content: string; toolCalls?: ToolCall[]; quote?: Quote }[]
        | undefined

      if (list?.length) {
        setMessages(
          list.map((m) => ({
            id: m.id || crypto.randomUUID(),
            role: m.role as 'user' | 'assistant',
            content: m.content,
            toolCalls: m.toolCalls || [],
            quote: m.quote || null,
            isFromHistory: true,
          }))
        )
        return true
      }
      setMessages([])
      return false
    } catch (err) {
      console.error('Failed to load history:', err)
      return false
    }
  }, [threadId])

  return {
    messages,
    isStreaming,
    activity,
    error,
    sendMessage,
    loadHistory,
  }
}
