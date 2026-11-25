"use client"

import React, { useState, useEffect, Suspense, useCallback, useMemo } from "react"
import { useSearchParams, useRouter } from "next/navigation"
import Link from "next/link"
import { Chat } from "@/components/Chat"
import { QuickActions } from "@/components/copilot/QuickActions"
import { PdfViewer } from "@/components/copilot/PdfViewer"
import { getDocumentFileUrl } from "@/app/actions/document"
import { Plus, Loader2, PanelLeftClose, PanelLeft, Trash2 } from "lucide-react"

type ThreadSummary = {
  id: string
  title: string
  documentId: string | null
  lastMessageAt: string
  createdAt: string
}

function groupByDay(threads: ThreadSummary[]): { label: string; items: ThreadSummary[] }[] {
  const today = new Date()
  today.setHours(0, 0, 0, 0)
  const yesterday = new Date(today)
  yesterday.setDate(yesterday.getDate() - 1)

  const buckets: Record<string, ThreadSummary[]> = { today: [], yesterday: [], earlier: [] }
  for (const t of threads) {
    const d = new Date(t.lastMessageAt)
    if (d >= today) buckets.today.push(t)
    else if (d >= yesterday) buckets.yesterday.push(t)
    else buckets.earlier.push(t)
  }
  return [
    { label: "today", items: buckets.today },
    { label: "yesterday", items: buckets.yesterday },
    { label: "earlier", items: buckets.earlier },
  ].filter((g) => g.items.length > 0)
}

function ChatPageContent() {
  const searchParams = useSearchParams()
  const router = useRouter()

  const threadId = searchParams.get("thread")             // active conversation
  const docId = searchParams.get("doc")                   // scope on creation OR PDF view
  const viewDocId = searchParams.get("view")              // PDF viewer override
  const initialPage = searchParams.get("page")

  const pdfDocId = viewDocId || docId

  const [pdfUrl, setPdfUrl] = useState<string | null>(null)
  const [documentTitle, setDocumentTitle] = useState<string>("")
  const [targetPage, setTargetPage] = useState<number | undefined>()
  const [currentPage, setCurrentPage] = useState<number>(1)
  const [showPdf, setShowPdf] = useState(true)
  const [loadingPdf, setLoadingPdf] = useState(false)

  const [threads, setThreads] = useState<ThreadSummary[]>([])
  const [pendingMessage, setPendingMessage] = useState<string | null>(null)
  const [creatingThread, setCreatingThread] = useState(false)

  // Re-mount Chat when the active thread changes (clears local message state),
  // EXCEPT for the thread this very Chat just created on its first send: remounting
  // then would throw away the message that is still streaming in and flash the
  // welcome block until the history fetch returns. The key is adjusted during render
  // (the documented "derive state from props" pattern) so the new key and the new
  // threadId reach Chat in the same render, as before.
  const [ownedThread, setOwnedThread] = useState<string | null>(null)
  const [prevThread, setPrevThread] = useState<string | null>(threadId)
  const [conversationKey, setConversationKey] = useState<string>(threadId || "new")
  if (prevThread !== threadId) {
    setPrevThread(threadId)
    if (!(threadId && threadId === ownedThread)) {
      setOwnedThread(null)
      setConversationKey(threadId || `new-${crypto.randomUUID()}`)
    }
  }

  const loadThreads = useCallback(async () => {
    try {
      const res = await fetch("/api/chat/threads")
      const data = await res.json()
      if (Array.isArray(data.threads)) setThreads(data.threads as ThreadSummary[])
    } catch (e) {
      console.error("Failed to load threads:", e)
    }
  }, [])

  useEffect(() => {
    loadThreads()
  }, [loadThreads])

  // When the stream creates a new thread on first send, server emits its id;
  // push it into the URL so the user can refresh / share the thread, and refresh sidebar.
  const handleThreadCreated = useCallback(
    (newThreadId: string) => {
      if (newThreadId === threadId) return
      setOwnedThread(newThreadId)
      const params = new URLSearchParams(searchParams.toString())
      params.set("thread", newThreadId)
      router.replace(`/workspace/chat?${params.toString()}`)
      loadThreads()
    },
    [threadId, searchParams, router, loadThreads]
  )

  const handleHistoryLoaded = useCallback((_hasMessages: boolean) => {
    // No-op for now. Kept for forward-compat in case we want to redirect on empty.
  }, [])

  const handleNewThread = useCallback(async () => {
    if (creatingThread) return
    setCreatingThread(true)
    try {
      const res = await fetch("/api/chat/threads", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ doc_id: docId || null }),
      })
      const data = await res.json()
      const newId = data?.thread?.id
      if (newId) {
        const params = new URLSearchParams()
        params.set("thread", newId)
        if (docId) params.set("doc", docId)
        router.push(`/workspace/chat?${params.toString()}`)
        await loadThreads()
      }
    } catch (e) {
      console.error("Failed to create thread:", e)
    } finally {
      setCreatingThread(false)
    }
  }, [creatingThread, docId, router, loadThreads])

  const handleDeleteThread = useCallback(
    async (id: string) => {
      if (!confirm("Delete this conversation? This cannot be undone.")) return
      try {
        const res = await fetch(`/api/chat/threads/${encodeURIComponent(id)}`, { method: "DELETE" })
        if (!res.ok) {
          console.error("Delete failed:", await res.text())
          return
        }
        if (id === threadId) {
          const params = new URLSearchParams(searchParams.toString())
          params.delete("thread")
          router.replace(`/workspace/chat${params.toString() ? `?${params.toString()}` : ""}`)
        }
        await loadThreads()
      } catch (e) {
        console.error("Failed to delete thread:", e)
      }
    },
    [threadId, searchParams, router, loadThreads]
  )

  // Load PDF URL when pdfDocId changes
  useEffect(() => {
    if (!pdfDocId) {
      setPdfUrl(null)
      setDocumentTitle("")
      return
    }
    const loadPdfUrl = async () => {
      setLoadingPdf(true)
      const result = await getDocumentFileUrl(pdfDocId)
      if (result.success && result.url) {
        setPdfUrl(result.url)
        setDocumentTitle(result.title || "Document")
      } else {
        console.error("[PDF] Failed to load PDF:", result.error)
      }
      setLoadingPdf(false)
    }
    loadPdfUrl()
  }, [pdfDocId])

  // Cross-doc citation deep links
  useEffect(() => {
    if (initialPage && pdfUrl) {
      const pageNum = parseInt(initialPage)
      if (!isNaN(pageNum) && pageNum > 0) {
        setTargetPage(pageNum)
        setShowPdf(true)
      }
    }
  }, [initialPage, pdfUrl])

  const handlePageClick = (page: number, targetDocId?: string) => {
    if (targetDocId && targetDocId !== pdfDocId) {
      const params = new URLSearchParams(searchParams.toString())
      params.set("view", targetDocId)
      if (page) params.set("page", String(page))
      router.push(`/workspace/chat?${params.toString()}`)
    } else if (page) {
      setTargetPage(page)
      setShowPdf(true)
    }
  }

  // "Chat on Document" — start a new thread scoped to this doc.
  const handleChatOnDocument = useCallback(async () => {
    if (!pdfDocId) return
    setCreatingThread(true)
    try {
      const res = await fetch("/api/chat/threads", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ doc_id: pdfDocId }),
      })
      const data = await res.json()
      const newId = data?.thread?.id
      if (newId) {
        const params = new URLSearchParams()
        params.set("thread", newId)
        params.set("doc", pdfDocId)
        router.push(`/workspace/chat?${params.toString()}`)
        await loadThreads()
      }
    } catch (e) {
      console.error("Failed to scope chat:", e)
    } finally {
      setCreatingThread(false)
    }
  }, [pdfDocId, router, loadThreads])

  const hasPdf = !!pdfDocId
  // Whether the current thread is scoped to the currently-viewed doc.
  const activeThread = threads.find((t) => t.id === threadId)
  const isChatScoped = !!activeThread?.documentId && activeThread.documentId === pdfDocId

  const pageSuggestions = useMemo(() => {
    if (!hasPdf) return undefined
    return {
      page: currentPage,
      chips: ["Explain this page", "Quiz me on this section", "Compare to earlier"],
    }
  }, [hasPdf, currentPage])

  const groupedThreads = useMemo(() => groupByDay(threads), [threads])

  return (
    <div
      className="theme-workspace flex flex-col w-full"
      style={{ height: "100%", background: "var(--ws-paper)" }}
    >
      {hasPdf ? (
        <StudyMode
          documentTitle={documentTitle}
          loadingPdf={loadingPdf}
          pdfUrl={pdfUrl}
          targetPage={targetPage}
          showPdf={showPdf}
          setShowPdf={setShowPdf}
          isChatScoped={isChatScoped}
          pdfDocId={pdfDocId}
          onChatOnDocument={handleChatOnDocument}
          onPageChange={setCurrentPage}
          conversationKey={conversationKey}
          threadId={threadId}
          docId={docId || undefined}
          handlePageClick={handlePageClick}
          pendingMessage={pendingMessage}
          setPendingMessage={setPendingMessage}
          handleHistoryLoaded={handleHistoryLoaded}
          handleNewThread={handleNewThread}
          creatingThread={creatingThread}
          onThreadCreated={handleThreadCreated}
          pageSuggestions={pageSuggestions}
        />
      ) : (
        <GeneralChat
          conversationKey={conversationKey}
          threadId={threadId}
          docId={docId || undefined}
          handlePageClick={handlePageClick}
          pendingMessage={pendingMessage}
          setPendingMessage={setPendingMessage}
          handleHistoryLoaded={handleHistoryLoaded}
          handleNewThread={handleNewThread}
          creatingThread={creatingThread}
          onThreadCreated={handleThreadCreated}
          groupedThreads={groupedThreads}
          activeThreadId={threadId}
          onDeleteThread={handleDeleteThread}
        />
      )}
    </div>
  )
}

// ─────────────────────────────────────────────────────────
// Conversations rail (shared)
// ─────────────────────────────────────────────────────────
function ConversationsRail(props: {
  groupedThreads: { label: string; items: ThreadSummary[] }[]
  activeThreadId: string | null
  onNewThread: () => void
  creatingThread: boolean
  onDeleteThread: (id: string) => void
}) {
  return (
    <aside
      className="hidden md:flex flex-col flex-shrink-0"
      style={{
        width: 240,
        background: "var(--ws-paper-raised)",
        borderRight: "1px solid var(--ws-rule)",
      }}
    >
      <div style={{ padding: "14px 16px", borderBottom: "1px solid var(--ws-rule)" }}>
        <div
          className="ws-mono"
          style={{
            fontSize: 10,
            color: "var(--ws-ink-faint)",
            letterSpacing: "0.12em",
            textTransform: "uppercase",
            marginBottom: 8,
          }}
        >
          chats
        </div>
        <button
          onClick={props.onNewThread}
          disabled={props.creatingThread}
          className="flex items-center gap-2 w-full disabled:opacity-50"
          style={{
            padding: "8px 10px",
            background: "var(--ws-paper-sunken)",
            borderRadius: 6,
            fontSize: 12,
            color: "var(--ws-ink-soft)",
          }}
        >
          {props.creatingThread ? (
            <Loader2 className="w-3.5 h-3.5 animate-spin" />
          ) : (
            <Plus className="w-3.5 h-3.5" />
          )}
          <span>New chat</span>
          <span
            className="ws-mono ml-auto"
            style={{
              fontSize: 9,
              padding: "1px 5px",
              background: "var(--ws-paper-raised)",
              border: "1px solid var(--ws-rule)",
              borderRadius: 3,
              color: "var(--ws-ink-faint)",
            }}
          >
            ⌘N
          </span>
        </button>
      </div>

      <div className="flex-1 overflow-auto py-2">
        {props.groupedThreads.length === 0 && (
          <div
            className="ws-mono"
            style={{
              padding: "12px 16px",
              fontSize: 11,
              color: "var(--ws-ink-faint)",
              fontStyle: "italic",
            }}
          >
            no conversations yet
          </div>
        )}
        {props.groupedThreads.map((group) => (
          <div key={group.label}>
            <div
              className="ws-mono"
              style={{
                padding: "10px 16px 4px",
                fontSize: 9.5,
                color: "var(--ws-ink-faint)",
                letterSpacing: "0.12em",
                textTransform: "uppercase",
              }}
            >
              {group.label}
            </div>
            {group.items.map((t) => {
              const active = t.id === props.activeThreadId
              return (
                <div key={t.id} className="group relative flex items-stretch">
                  <Link
                    href={`/workspace/chat?thread=${encodeURIComponent(t.id)}${
                      t.documentId ? `&doc=${encodeURIComponent(t.documentId)}` : ""
                    }`}
                    className="flex-1 truncate"
                    style={{
                      padding: "8px 28px 8px 16px",
                      fontSize: 13,
                      color: active ? "var(--ws-ink)" : "var(--ws-ink-soft)",
                      background: active ? "var(--ws-paper-sunken)" : "transparent",
                      borderLeft: active ? "2px solid var(--ws-accent)" : "2px solid transparent",
                      fontWeight: active ? 500 : 400,
                      lineHeight: 1.3,
                      textDecoration: "none",
                    }}
                  >
                    {t.title || "Untitled"}
                  </Link>
                  <button
                    onClick={(e) => {
                      e.preventDefault()
                      e.stopPropagation()
                      props.onDeleteThread(t.id)
                    }}
                    className="absolute right-2 top-1/2 -translate-y-1/2 opacity-0 group-hover:opacity-100 transition-opacity p-1 rounded"
                    style={{ color: "var(--ws-ink-faint)" }}
                    aria-label="Delete thread"
                  >
                    <Trash2 className="w-3 h-3" />
                  </button>
                </div>
              )
            })}
          </div>
        ))}
      </div>
    </aside>
  )
}

// ─────────────────────────────────────────────────────────
// STATE 1 — General chat
// ─────────────────────────────────────────────────────────
function GeneralChat(props: {
  conversationKey: string
  threadId: string | null
  docId?: string
  handlePageClick: (page: number, targetDocId?: string) => void
  pendingMessage: string | null
  setPendingMessage: (m: string | null) => void
  handleHistoryLoaded: (hasMessages: boolean) => void
  handleNewThread: () => void
  creatingThread: boolean
  onThreadCreated: (id: string) => void
  groupedThreads: { label: string; items: ThreadSummary[] }[]
  activeThreadId: string | null
  onDeleteThread: (id: string) => void
}) {
  const activeTitle =
    props.groupedThreads
      .flatMap((g) => g.items)
      .find((t) => t.id === props.activeThreadId)?.title || "New conversation"

  return (
    <div className="flex-1 min-h-0 flex">
      <ConversationsRail
        groupedThreads={props.groupedThreads}
        activeThreadId={props.activeThreadId}
        onNewThread={props.handleNewThread}
        creatingThread={props.creatingThread}
        onDeleteThread={props.onDeleteThread}
      />

      <div className="flex-1 min-w-0 flex flex-col" style={{ background: "var(--ws-paper)" }}>
        <div
          className="flex items-center justify-between"
          style={{
            height: 44,
            padding: "0 24px",
            borderBottom: "1px solid var(--ws-rule)",
            background: "var(--ws-paper-raised)",
          }}
        >
          <span style={{ fontSize: 13, fontWeight: 500, color: "var(--ws-ink)" }}>
            {activeTitle}
          </span>
          <div className="flex items-center gap-3">
            <QuickActions
              onSendMessage={(msg) => props.setPendingMessage(msg)}
              disabled={!!props.pendingMessage}
            />
          </div>
        </div>

        <div className="flex-1 min-h-0">
          <Chat
            key={props.conversationKey}
            threadId={props.threadId}
            docId={props.docId}
            onPageClick={props.handlePageClick}
            pendingMessage={props.pendingMessage}
            onMessageSent={() => props.setPendingMessage(null)}
            onHistoryLoaded={props.handleHistoryLoaded}
            onThreadCreated={props.onThreadCreated}
            variant="general"
          />
        </div>
      </div>
    </div>
  )
}

// ─────────────────────────────────────────────────────────
// STATE 3 — Study mode (PDF + chat)
// ─────────────────────────────────────────────────────────
function StudyMode(props: {
  documentTitle: string
  loadingPdf: boolean
  pdfUrl: string | null
  targetPage: number | undefined
  showPdf: boolean
  setShowPdf: (v: boolean) => void
  isChatScoped: boolean
  pdfDocId: string | null
  onChatOnDocument: () => void
  onPageChange: (n: number) => void
  conversationKey: string
  threadId: string | null
  docId?: string
  handlePageClick: (page: number, targetDocId?: string) => void
  pendingMessage: string | null
  setPendingMessage: (m: string | null) => void
  handleHistoryLoaded: (hasMessages: boolean) => void
  handleNewThread: () => void
  creatingThread: boolean
  onThreadCreated: (id: string) => void
  pageSuggestions: { page: number; chips: string[] } | undefined
}) {
  return (
    <div className="flex-1 min-h-0 flex flex-col">
      <div
        className="flex items-center justify-between flex-wrap gap-x-3 gap-y-1.5"
        style={{
          minHeight: 44,
          padding: "8px 16px",
          borderBottom: "1px solid var(--ws-rule)",
          background: "var(--ws-paper-raised)",
        }}
      >
        <div className="flex items-center gap-2.5 min-w-0" style={{ fontSize: 13 }}>
          <Link href="/workspace/documents" style={{ color: "var(--ws-ink-faint)" }}>
            Library
          </Link>
          <span style={{ color: "var(--ws-ink-ghost)" }}>/</span>
          <span
            className="truncate"
            style={{ color: "var(--ws-ink)", fontWeight: 500, maxWidth: 360 }}
          >
            {props.documentTitle || "Document"}
          </span>
          {props.isChatScoped && (
            <span
              className="ws-mono"
              style={{
                marginLeft: 4,
                padding: "2px 7px",
                borderRadius: 3,
                background: "var(--ws-accent-soft)",
                color: "var(--ws-accent-ink)",
                fontSize: 9.5,
                fontWeight: 500,
              }}
            >
              scoped chat
            </span>
          )}
        </div>
        <div
          className="flex items-center gap-3 ws-mono"
          style={{ fontSize: 11, color: "var(--ws-ink-soft)" }}
        >
          <button
            onClick={props.handleNewThread}
            disabled={props.creatingThread}
            className="flex items-center gap-1 disabled:opacity-50"
            style={{ color: "var(--ws-ink-soft)" }}
            title="Start a new conversation"
          >
            {props.creatingThread ? (
              <Loader2 className="w-3 h-3 animate-spin" />
            ) : (
              <Plus className="w-3 h-3" />
            )}
            <span>new chat</span>
          </button>
          <span style={{ color: "var(--ws-ink-ghost)" }}>·</span>
          <button
            onClick={() => props.setShowPdf(!props.showPdf)}
            className="flex items-center gap-1"
            style={{ color: "var(--ws-accent-ink)" }}
          >
            {props.showPdf ? (
              <PanelLeftClose className="w-3 h-3" />
            ) : (
              <PanelLeft className="w-3 h-3" />
            )}
            <span>{props.showPdf ? "Hide PDF" : "Show PDF"}</span>
          </button>
        </div>
      </div>

      <div className="flex-1 min-h-0 flex flex-col md:flex-row overflow-hidden">
        {props.showPdf && (
          <div
            className="flex-shrink-0 flex flex-col h-[42vh] md:h-auto md:w-1/2 border-b md:border-b-0 md:border-r"
            style={{ borderColor: "var(--ws-rule)", background: "var(--ws-paper-sunken)" }}
          >
            {props.loadingPdf ? (
              <div className="flex items-center justify-center h-full">
                <Loader2 className="w-6 h-6 animate-spin" style={{ color: "var(--ws-accent-ink)" }} />
              </div>
            ) : (
              <PdfViewer
                url={props.pdfUrl}
                documentTitle={props.documentTitle}
                targetPage={props.targetPage}
                onClose={() => props.setShowPdf(false)}
                onPageChange={props.onPageChange}
                className="h-full"
                documentId={props.pdfDocId || undefined}
                onChatOnDocument={props.onChatOnDocument}
                isChatScoped={props.isChatScoped}
              />
            )}
          </div>
        )}

        <div className="flex-1 min-w-0 min-h-0">
          <Chat
            key={props.conversationKey}
            threadId={props.threadId}
            docId={props.docId}
            documentTitle={props.docId ? props.documentTitle : ""}
            onPageClick={props.handlePageClick}
            pendingMessage={props.pendingMessage}
            onMessageSent={() => props.setPendingMessage(null)}
            onHistoryLoaded={props.handleHistoryLoaded}
            onThreadCreated={props.onThreadCreated}
            variant="study"
            pageSuggestions={props.pageSuggestions}
          />
        </div>
      </div>
    </div>
  )
}

export default function ChatPage() {
  return (
    <Suspense
      fallback={
        <div
          className="theme-workspace h-full w-full flex items-center justify-center"
          style={{ background: "var(--ws-paper)" }}
        >
          <div
            className="ws-mono animate-pulse"
            style={{ color: "var(--ws-ink-faint)", fontSize: 12 }}
          >
            loading…
          </div>
        </div>
      }
    >
      <ChatPageContent />
    </Suspense>
  )
}
