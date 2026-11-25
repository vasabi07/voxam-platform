'use client'

import { useEffect, useRef, useState, FormEvent, useCallback } from 'react'
import { useChatStream, Message, ToolCall } from '@/hooks/useChatStream'
import { QPForm } from '@/components/copilot/QPForm'
import { IngestionUpload } from '@/components/copilot/IngestionUpload'
import { LearnPackForm } from '@/components/copilot/LearnPackForm'
import { cn } from '@/lib/utils'
import { Send, Loader2, AlertCircle, Paperclip, Mic } from 'lucide-react'
import { MarkdownContent, ParsedSource } from '@/components/MarkdownContent'
import { useCredits } from '@/hooks/useCredits'
import { QuotaExhaustedModal } from '@/components/QuotaExhaustedModal'

type ChatVariant = 'general' | 'study'

interface PageSuggestions {
  page: number
  chips: string[]
}

// ─────────────────────────────────────────────────────────
// Sources — citation chips (study mode keeps superscript-feel
// rendering inline; both modes use the same chip rail below).
// ─────────────────────────────────────────────────────────
interface SourcesDisplayProps {
  sources: ParsedSource[]
  docId?: string
  onPageClick?: (page: number, targetDocId?: string) => void
}

function SourcesDisplay({ sources, docId, onPageClick }: SourcesDisplayProps) {
  if (!sources || sources.length === 0) return null

  const uniqueDocIds = new Set(sources.map(s => s.doc_id).filter(Boolean))
  const isMultiDoc = uniqueDocIds.size > 1
  const isGeneralChat = !docId

  const formatPageLabel = (source: ParsedSource, index: number) => {
    if (!source.page) return `#${index + 1}`
    if (source.page_end && source.page_end !== source.page) {
      return `p.${source.page}-${source.page_end}`
    }
    return `p.${source.page}`
  }

  return (
    <div
      className="mt-3 pt-3"
      style={{ borderTop: '1px solid var(--ws-rule)' }}
    >
      <p
        className="ws-mono"
        style={{
          fontSize: 10,
          color: 'var(--ws-ink-faint)',
          letterSpacing: '0.1em',
          textTransform: 'uppercase',
          marginBottom: 6,
        }}
      >
        {sources.length} source{sources.length !== 1 ? 's' : ''}
        {isMultiDoc && ` · ${uniqueDocIds.size} docs`}
      </p>
      <div className="flex flex-wrap gap-1.5">
        {sources.map((source, index) => {
          const showDocTitle = (isGeneralChat || isMultiDoc) && source.doc_title
          return (
            <button
              key={index}
              onClick={() => {
                if (onPageClick && source.page) {
                  onPageClick(source.page, source.doc_id || undefined)
                }
              }}
              className="ws-mono inline-flex items-center gap-1 transition-colors"
              style={{
                padding: '3px 8px',
                borderRadius: 3,
                fontSize: 10.5,
                background: source.page ? 'var(--ws-accent-soft)' : 'var(--ws-paper-sunken)',
                color: source.page ? 'var(--ws-accent-ink)' : 'var(--ws-ink-faint)',
                border: '1px solid var(--ws-rule)',
                cursor: source.page ? 'pointer' : 'default',
              }}
              title={source.doc_title || 'Source'}
            >
              {showDocTitle && (
                <span
                  className="truncate"
                  style={{ maxWidth: 90, color: 'var(--ws-ink-soft)', fontWeight: 400 }}
                >
                  {source.doc_title}:
                </span>
              )}
              <span style={{ fontWeight: 500 }}>{formatPageLabel(source, index)}</span>
            </button>
          )
        })}
      </div>
    </div>
  )
}

// ─────────────────────────────────────────────────────────
// Tool renderers
// ─────────────────────────────────────────────────────────
interface ToolRendererProps {
  args: Record<string, unknown>
  docId?: string
  onPageClick?: (page: number, targetDocId?: string) => void
  isFromHistory?: boolean
}

const TOOL_RENDERERS: Record<string, React.FC<ToolRendererProps>> = {
  request_qp_form: ({ args, docId, isFromHistory }) => (
    <QPForm docId={(args.doc_id as string) || docId || 'MISSING_DOC_ID'} isFromHistory={isFromHistory} />
  ),
  request_upload_ui: ({ isFromHistory }) => <IngestionUpload isFromHistory={isFromHistory} />,
  request_learn_form: ({ args, docId, isFromHistory }) => (
    <LearnPackForm docId={(args.doc_id as string) || docId || ''} isFromHistory={isFromHistory} />
  ),
  show_sources: ({ args, onPageClick, docId }) => {
    const sources = args.sources as ParsedSource[]
    if (!sources || sources.length === 0) return null
    return <SourcesDisplay sources={sources} docId={docId} onPageClick={onPageClick} />
  },
  web_search: ({ args }) => {
    const query = args.query as string
    return (
      <div
        className="ws-mono flex items-center gap-2 py-2"
        style={{ color: 'var(--ws-warn)', fontSize: 12 }}
      >
        <span className="animate-spin">&#128269;</span>
        <span>searching the web for &quot;{query}&quot;…</span>
      </div>
    )
  },
}

interface ToolCallRendererProps {
  toolCall: ToolCall
  docId?: string
  onPageClick?: (page: number, targetDocId?: string) => void
  isFromHistory?: boolean
}

function ToolCallRenderer({ toolCall, docId, onPageClick, isFromHistory }: ToolCallRendererProps) {
  const Renderer = TOOL_RENDERERS[toolCall.name]
  if (!Renderer) return null
  return <Renderer args={toolCall.args} docId={docId} onPageClick={onPageClick} isFromHistory={isFromHistory} />
}

// ─────────────────────────────────────────────────────────
// Message — paper-style, voxam avatar block, mono role labels
// ─────────────────────────────────────────────────────────
interface MessageBubbleProps {
  message: Message
  docId?: string
  onPageClick?: (page: number, targetDocId?: string) => void
  variant: ChatVariant
}

function MessageBubble({ message, docId, onPageClick, variant }: MessageBubbleProps) {
  const isUser = message.role === 'user'
  const [parsedSources, setParsedSources] = useState<ParsedSource[] | null>(null)

  const handleSourcesParsed = useCallback((sources: ParsedSource[]) => {
    setParsedSources(sources)
  }, [])

  const sourceCount = parsedSources?.length || 0

  // An assistant message that has nothing yet is the streaming placeholder. The
  // "voxam · thinking" row below the list stands in for it, so render nothing here:
  // otherwise two voxam labels show until the first token arrives.
  // Tool calls like search_documents have no UI of their own, so only tool calls that
  // actually render something (upload form, sources, ...) keep the bubble alive.
  const hasVisibleToolCall = !!message.toolCalls?.some((tc) => tc.name in TOOL_RENDERERS)
  if (!isUser && !message.content && !hasVisibleToolCall) {
    return null
  }

  return (
    <div
      className="flex flex-col"
      style={{ gap: 6, alignItems: isUser ? 'flex-end' : 'flex-start', width: '100%' }}
    >
      {/* Role row */}
      <div
        className={cn('ws-mono flex items-center', isUser ? 'justify-end' : 'justify-between')}
        style={{
          fontSize: 10,
          letterSpacing: '0.1em',
          textTransform: 'uppercase',
          color: isUser ? 'var(--ws-ink-faint)' : 'var(--ws-accent-ink)',
          width: '100%',
        }}
      >
        <div className="flex items-center gap-2">
          {!isUser && (
            <span
              style={{
                width: 14,
                height: 14,
                borderRadius: 3,
                background: 'var(--ws-navy)',
                color: 'var(--ws-cyan)',
                fontSize: 9,
                fontWeight: 700,
                display: 'inline-flex',
                alignItems: 'center',
                justifyContent: 'center',
                fontFamily: 'var(--font-workspace-sans), Inter, sans-serif',
              }}
            >
              v
            </span>
          )}
          <span>{isUser ? 'you' : 'voxam'}</span>
        </div>
        {!isUser && sourceCount > 0 && (
          <span style={{ color: 'var(--ws-ink-faint)', textTransform: 'none' }}>
            {sourceCount} source{sourceCount !== 1 ? 's' : ''}
          </span>
        )}
      </div>

      {/* Body: the user's messages sit on the right in a bubble, voxam's on the left */}
      <div
        style={{
          fontSize: variant === 'study' ? 13.5 : 14,
          color: 'var(--ws-ink)',
          lineHeight: 1.6,
          ...(isUser
            ? {
                maxWidth: '85%',
                padding: '8px 12px',
                borderRadius: 12,
                background: 'var(--ws-paper-sunken)',
                border: '1px solid var(--ws-rule)',
                textAlign: 'left' as const,
              }
            : { width: '100%' }),
        }}
      >
        {message.content && (
          <MarkdownContent
            content={message.content}
            className="prose prose-sm max-w-none [&>p]:mb-2 [&>p:last-child]:mb-0 [&_strong]:text-[var(--ws-ink)]"
            onSourcesParsed={handleSourcesParsed}
          />
        )}
        {parsedSources && parsedSources.length > 0 && (
          <SourcesDisplay sources={parsedSources} docId={docId} onPageClick={onPageClick} />
        )}
        {message.toolCalls?.map((tc, i) => (
          <ToolCallRenderer
            key={`${tc.id}-${i}`}
            toolCall={tc}
            docId={docId}
            onPageClick={onPageClick}
            isFromHistory={message.isFromHistory}
          />
        ))}
      </div>
    </div>
  )
}

// ─────────────────────────────────────────────────────────
// Chat
// ─────────────────────────────────────────────────────────
interface ChatProps {
  threadId: string | null
  docId?: string
  documentTitle?: string
  onPageClick?: (page: number, targetDocId?: string) => void
  pendingMessage?: string | null
  onMessageSent?: () => void
  onHistoryLoaded?: (hasMessages: boolean) => void
  onThreadCreated?: (id: string) => void
  variant?: ChatVariant
  pageSuggestions?: PageSuggestions
}

export function Chat({
  threadId,
  docId,
  documentTitle,
  onPageClick,
  pendingMessage,
  onMessageSent,
  onHistoryLoaded,
  onThreadCreated,
  variant = 'general',
  pageSuggestions,
}: ChatProps) {
  const { messages, isStreaming, error, sendMessage, loadHistory } = useChatStream(threadId, docId)
  const { credits, planState, refetch: refetchCredits } = useCredits()
  const [input, setInput] = useState('')
  const [quotaModalOpen, setQuotaModalOpen] = useState(false)
  const scrollRef = useRef<HTMLDivElement>(null)
  const inputRef = useRef<HTMLTextAreaElement>(null)

  // Pre-flight: returns true if user has chat credit and the send should proceed.
  // Unlimited (-1) always passes; otherwise blocks at 0 remaining.
  const guardChatCredit = useCallback((): boolean => {
    if (!credits) return true // optimistic — backend will still gate
    const chat = credits.chatMessages
    if (chat.limit === -1) return true
    if (chat.limit - chat.used <= 0) {
      setQuotaModalOpen(true)
      return false
    }
    return true
  }, [credits])

  useEffect(() => {
    const load = async () => {
      const hasMessages = await loadHistory()
      onHistoryLoaded?.(hasMessages)
    }
    load()
  }, [loadHistory, onHistoryLoaded])

  useEffect(() => {
    if (scrollRef.current) {
      scrollRef.current.scrollTop = scrollRef.current.scrollHeight
    }
  }, [messages])

  useEffect(() => {
    inputRef.current?.focus()
  }, [])

  useEffect(() => {
    if (!isStreaming) {
      inputRef.current?.focus()
    }
  }, [isStreaming])

  useEffect(() => {
    if (pendingMessage && !isStreaming) {
      if (!guardChatCredit()) {
        onMessageSent?.()
        return
      }
      sendMessage(pendingMessage, onThreadCreated)
      onMessageSent?.()
    }
  }, [pendingMessage, isStreaming, sendMessage, onMessageSent, onThreadCreated, guardChatCredit])

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault()
    if (!input.trim() || isStreaming) return
    if (!guardChatCredit()) return
    sendMessage(input, onThreadCreated)
    setInput('')
    // Optimistic: refetch shortly after to update the navbar chip post-deduction.
    setTimeout(() => refetchCredits(), 1500)
  }

  const handleChip = (chip: string) => {
    if (isStreaming) return
    if (!guardChatCredit()) return
    sendMessage(chip, onThreadCreated)
    setTimeout(() => refetchCredits(), 1500)
  }

  const composerHint =
    variant === 'study' && pageSuggestions
      ? `Ask about p.${pageSuggestions.page}, or paste a passage…`
      : variant === 'study'
        ? 'Ask about this document, or paste a passage…'
        : 'Reply, or paste a passage…'

  const welcomeBlock = docId
    ? `Ready to dig into "${documentTitle || 'this document'}". Ask anything — definitions, comparisons, a quick quiz on a section.`
    : 'What are we studying? Paste a passage, ask a question, or open a document from /study.'

  return (
    <div className="flex flex-col h-full min-h-0" style={{ background: 'var(--ws-paper)' }}>
      {/* Messages */}
      <div ref={scrollRef} className="flex-1 min-h-0 overflow-y-auto" style={{ padding: '24px 0' }}>
        <div
          className="mx-auto flex flex-col"
          style={{
            maxWidth: variant === 'general' ? 720 : '100%',
            padding: variant === 'general' ? '0 24px' : '0 24px',
            gap: 24,
          }}
        >
          {messages.length === 0 ? (
            <div
              className="flex items-start gap-3"
              style={{ paddingTop: variant === 'general' ? 80 : 20 }}
            >
              <span
                style={{
                  width: 28,
                  height: 28,
                  borderRadius: 6,
                  background: 'var(--ws-navy)',
                  color: 'var(--ws-cyan)',
                  fontSize: 13,
                  fontWeight: 700,
                  display: 'inline-flex',
                  alignItems: 'center',
                  justifyContent: 'center',
                  flexShrink: 0,
                }}
              >
                v
              </span>
              <div>
                <div
                  className="ws-mono"
                  style={{
                    fontSize: 10,
                    color: 'var(--ws-accent-ink)',
                    letterSpacing: '0.1em',
                    textTransform: 'uppercase',
                    marginBottom: 6,
                  }}
                >
                  voxam
                </div>
                <div style={{ fontSize: 14, color: 'var(--ws-ink-soft)', lineHeight: 1.6, maxWidth: 520 }}>
                  {welcomeBlock}
                </div>
              </div>
            </div>
          ) : (
            messages.map(m => (
              <MessageBubble
                key={m.id}
                message={m}
                docId={docId}
                onPageClick={onPageClick}
                variant={variant}
              />
            ))
          )}

          {isStreaming && messages[messages.length - 1]?.content === '' && (
            <div
              className="ws-mono flex items-center gap-2"
              style={{
                fontSize: 10,
                color: 'var(--ws-accent-ink)',
                letterSpacing: '0.1em',
                textTransform: 'uppercase',
              }}
            >
              <span style={{ width: 14, height: 14, borderRadius: 3, background: 'var(--ws-navy)', color: 'var(--ws-cyan)', fontSize: 9, fontWeight: 700, display: 'inline-flex', alignItems: 'center', justifyContent: 'center', fontFamily: 'var(--font-workspace-sans), Inter, sans-serif' }}>v</span>
              <span>voxam</span>
              <span style={{ color: 'var(--ws-ink-faint)' }}>·</span>
              <span className="ws-pulse-dot" />
              <span style={{ color: 'var(--ws-ink-faint)', textTransform: 'none' }}>thinking</span>
            </div>
          )}

          {error && (
            <div
              className="flex items-center gap-2"
              style={{
                fontSize: 13,
                color: '#b91c1c',
                background: '#fef2f2',
                padding: 12,
                borderRadius: 8,
                border: '1px solid #fecaca',
              }}
            >
              <AlertCircle className="w-4 h-4" />
              {error}
            </div>
          )}
        </div>
      </div>

      {/* Composer */}
      <div
        style={{
          padding: '14px 24px 20px',
          borderTop: '1px solid var(--ws-rule)',
          background: 'var(--ws-paper-raised)',
        }}
      >
        <div className="mx-auto" style={{ maxWidth: variant === 'general' ? 720 : '100%' }}>
          {/* Page-aware suggestion chips (study mode only) */}
          {pageSuggestions && pageSuggestions.chips.length > 0 && (
            <div className="flex items-center gap-1.5 mb-2 flex-wrap">
              <span
                className="ws-mono"
                style={{ fontSize: 10, color: 'var(--ws-ink-faint)', alignSelf: 'center' }}
              >
                about p.{pageSuggestions.page} ›
              </span>
              {pageSuggestions.chips.map((chip, i) => (
                <button
                  key={i}
                  onClick={() => handleChip(chip)}
                  disabled={isStreaming}
                  style={{
                    padding: '4px 10px',
                    border: '1px solid var(--ws-rule)',
                    borderRadius: 14,
                    fontSize: 11,
                    color: 'var(--ws-ink-soft)',
                    background: 'var(--ws-paper-raised)',
                    cursor: isStreaming ? 'not-allowed' : 'pointer',
                    opacity: isStreaming ? 0.5 : 1,
                  }}
                >
                  {chip}
                </button>
              ))}
            </div>
          )}

          <form
            onSubmit={handleSubmit}
            className="flex items-end gap-2.5"
            style={{
              padding: '10px 12px',
              background: 'var(--ws-paper-sunken)',
              borderRadius: 12,
              border: '1px solid var(--ws-rule)',
            }}
          >
            <textarea
              ref={inputRef}
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault()
                  handleSubmit(e)
                }
              }}
              placeholder={composerHint}
              disabled={isStreaming}
              rows={1}
              className={cn(
                'flex-1 resize-none bg-transparent outline-none disabled:opacity-50',
              )}
              style={{
                fontSize: 14,
                color: 'var(--ws-ink)',
                fontFamily: 'inherit',
                paddingTop: 4,
                paddingBottom: 4,
                maxHeight: 200,
              }}
            />
            <button
              type="button"
              tabIndex={-1}
              className="ws-mono"
              style={{ fontSize: 11, color: 'var(--ws-ink-faint)', padding: 4 }}
              aria-label="Attach"
            >
              <Paperclip className="w-3.5 h-3.5" />
            </button>
            <button
              type="button"
              tabIndex={-1}
              className="ws-mono"
              style={{ fontSize: 11, color: 'var(--ws-ink-faint)', padding: 4 }}
              aria-label="Voice"
            >
              <Mic className="w-3.5 h-3.5" />
            </button>
            <button
              type="submit"
              disabled={isStreaming || !input.trim()}
              className="flex items-center justify-center disabled:opacity-50 disabled:cursor-not-allowed"
              style={{
                width: 30,
                height: 30,
                borderRadius: 7,
                background: 'var(--ws-navy)',
                color: 'var(--ws-cyan)',
              }}
              aria-label="Send"
            >
              {isStreaming ? <Loader2 className="w-4 h-4 animate-spin" /> : <Send className="w-3.5 h-3.5" />}
            </button>
          </form>

          <div
            className="ws-mono mt-2 flex items-center justify-between"
            style={{ fontSize: 10, color: 'var(--ws-ink-faint)' }}
          >
            <span>haiku-4.5 · grounded · low latency</span>
            {variant === 'general' && <span>open a doc to study →</span>}
            {variant === 'study' && pageSuggestions && (
              <span>scoped to p.{pageSuggestions.page}</span>
            )}
          </div>
        </div>
      </div>
      <QuotaExhaustedModal
        open={quotaModalOpen}
        onClose={() => setQuotaModalOpen(false)}
        planState={planState}
        quota="chat"
      />
    </div>
  )
}
