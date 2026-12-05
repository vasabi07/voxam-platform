"use client"

import { useState, useEffect, useTransition, useMemo, useCallback, useRef } from "react"
import Link from "next/link"
import {
  CloudUpload,
  Trash2,
  CheckCircle2,
  Clock,
  AlertCircle,
  RefreshCw,
  RotateCcw,
  Search,
  X,
  Archive,
  ArchiveRestore,
  Loader2,
  Plus,
} from "lucide-react"
import { cn } from "@/lib/utils"
import {
  getDocuments,
  deleteDocument,
  retryDocument,
  archiveDocument,
  restoreDocument,
  getArchivedDocuments,
  createDocumentRecord,
  updateDocumentStatus,
} from "@/app/actions/document"
import { getPageCount } from "@/lib/pdf"
import { toast } from "sonner"
import { createClient } from "@/lib/supabase/client"

type DocumentStatus = "PENDING" | "PROCESSING" | "READY" | "FAILED"

type Document = {
  id: string
  title: string
  fileName: string | null
  fileSize: number | null
  mimeType: string | null
  status: DocumentStatus
  createdAt: Date
  pageCount: number | null
  archivedAt?: Date | null
}

type ViewMode = "active" | "archived"
type StatusFilter = "ALL" | DocumentStatus

const STATUS_LABELS: Record<StatusFilter, string> = {
  ALL: "all",
  READY: "ready",
  PROCESSING: "processing",
  PENDING: "pending",
  FAILED: "failed",
}

function formatRelative(date: Date): string {
  const now = Date.now()
  const then = new Date(date).getTime()
  const diff = Math.max(0, now - then)
  const min = Math.floor(diff / 60_000)
  const hr = Math.floor(diff / 3_600_000)
  const day = Math.floor(diff / 86_400_000)
  if (min < 1) return "just now"
  if (min < 60) return `${min}m ago`
  if (hr < 24) return `${hr}h ago`
  if (day < 7) return `${day}d ago`
  if (day < 30) return `${Math.floor(day / 7)}w ago`
  return `${Math.floor(day / 30)}mo ago`
}

export default function DocumentsPage() {
  const [documents, setDocuments] = useState<Document[]>([])
  const [loading, setLoading] = useState(true)
  const [isPending, startTransition] = useTransition()
  const [searchQuery, setSearchQuery] = useState("")
  const [statusFilter, setStatusFilter] = useState<StatusFilter>("ALL")
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set())
  const [viewMode, setViewMode] = useState<ViewMode>("active")

  const [uploadState, setUploadState] = useState<{
    status: "idle" | "uploading" | "processing"
    progress: number
    fileName: string | null
  }>({ status: "idle", progress: 0, fileName: null })
  const fileInputRef = useRef<HTMLInputElement>(null)

  const handleFileUpload = useCallback(async (file: File) => {
    if (!file) return

    const allowedTypes = [
      "application/pdf",
      "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ]
    if (!allowedTypes.includes(file.type)) {
      toast.error("Invalid file type", { description: "Only PDF and DOCX files are accepted" })
      return
    }

    if (file.size > 50 * 1024 * 1024) {
      toast.error("File too large", { description: "Maximum file size is 50MB" })
      return
    }

    setUploadState({ status: "uploading", progress: 0, fileName: file.name })

    try {
      const supabase = createClient()
      const { data: { user } } = await supabase.auth.getUser()
      if (!user) {
        toast.error("Login required")
        setUploadState({ status: "idle", progress: 0, fileName: null })
        return
      }

      const { data: { session } } = await supabase.auth.getSession()
      if (!session?.access_token) throw new Error("Not authenticated")

      const apiUrl = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"

      setUploadState((prev) => ({ ...prev, progress: 10 }))
      const presignRes = await fetch(`${apiUrl}/upload/presign`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${session.access_token}`,
        },
        body: JSON.stringify({ filename: file.name, content_type: file.type }),
      })

      const presignData = await presignRes.json()
      if (!presignData.success) throw new Error(presignData.error || "Failed to get upload URL")

      const { upload_url, file_key: fileKey } = presignData

      setUploadState((prev) => ({ ...prev, progress: 15 }))
      await new Promise<void>((resolve, reject) => {
        const xhr = new XMLHttpRequest()

        xhr.upload.addEventListener("progress", (event) => {
          if (event.lengthComputable) {
            const uploadPercent = 15 + Math.round((event.loaded / event.total) * 65)
            setUploadState((prev) => ({ ...prev, progress: uploadPercent }))
          }
        })

        xhr.addEventListener("load", () => {
          if (xhr.status >= 200 && xhr.status < 300) {
            resolve()
          } else {
            reject(new Error(`Upload failed: ${xhr.status}`))
          }
        })

        xhr.addEventListener("error", () => reject(new Error("Upload failed")))
        xhr.addEventListener("abort", () => reject(new Error("Upload aborted")))

        xhr.open("PUT", upload_url)
        xhr.setRequestHeader("Content-Type", file.type)
        xhr.send(file)
      })

      setUploadState((prev) => ({ ...prev, progress: 85 }))
      toast.success("File uploaded")

      const pageCount = await getPageCount(file)

      const res = await createDocumentRecord({
        title: file.name,
        fileKey: fileKey,
        fileName: file.name,
        fileSize: file.size,
        mimeType: file.type,
      })

      if (!res.success || !res.docId) throw new Error(res.error)

      setUploadState((prev) => ({ ...prev, progress: 90, status: "processing" }))

      const ingestRes = await fetch(`${apiUrl}/ingest`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Authorization: `Bearer ${session.access_token}`,
        },
        body: JSON.stringify({ file_key: fileKey, document_id: res.docId, page_count: pageCount }),
      })

      const ingestData = await ingestRes.json()
      if (ingestData.error) {
        toast.error(ingestData.error)
        await updateDocumentStatus(res.docId, "FAILED")
        setUploadState({ status: "idle", progress: 0, fileName: null })
        return
      }

      setUploadState((prev) => ({ ...prev, progress: 100 }))
      toast.success("Document processing started", {
        description: "You'll be notified when it's ready.",
      })

      setTimeout(() => {
        setUploadState({ status: "idle", progress: 0, fileName: null })
        fetchDocuments()
      }, 1500)
    } catch (e) {
      console.error(e)
      toast.error("Upload failed", {
        description: e instanceof Error ? e.message : "Unknown error",
      })
      setUploadState({ status: "idle", progress: 0, fileName: null })
    }
  }, [])

  const handleDrop = useCallback(
    (e: React.DragEvent<HTMLDivElement>) => {
      e.preventDefault()
      e.stopPropagation()
      const file = e.dataTransfer.files[0]
      if (file) handleFileUpload(file)
    },
    [handleFileUpload]
  )

  const handleDragOver = useCallback((e: React.DragEvent<HTMLDivElement>) => {
    e.preventDefault()
    e.stopPropagation()
  }, [])

  const filteredDocuments = useMemo(() => {
    return documents.filter((doc) => {
      const searchLower = searchQuery.toLowerCase().trim()
      const matchesSearch =
        searchLower === "" ||
        doc.title?.toLowerCase().includes(searchLower) ||
        doc.fileName?.toLowerCase().includes(searchLower)
      const matchesStatus = statusFilter === "ALL" || doc.status === statusFilter
      return matchesSearch && matchesStatus
    })
  }, [documents, searchQuery, statusFilter])

  const statusCounts = useMemo(() => {
    return {
      ALL: documents.length,
      READY: documents.filter((d) => d.status === "READY").length,
      PROCESSING: documents.filter((d) => d.status === "PROCESSING").length,
      PENDING: documents.filter((d) => d.status === "PENDING").length,
      FAILED: documents.filter((d) => d.status === "FAILED").length,
    }
  }, [documents])

  const lastOpened = useMemo(() => {
    if (documents.length === 0) return null
    const sorted = [...documents].sort(
      (a, b) => new Date(b.createdAt).getTime() - new Date(a.createdAt).getTime()
    )
    return sorted[0]
  }, [documents])

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev)
      if (next.has(id)) next.delete(id)
      else next.add(id)
      return next
    })
  }

  const clearSelection = () => setSelectedIds(new Set())

  const hasSelection = selectedIds.size > 0

  const handleBatchDelete = async () => {
    const count = selectedIds.size
    if (
      !confirm(`Are you sure you want to delete ${count} document${count !== 1 ? "s" : ""}? This cannot be undone.`)
    )
      return

    startTransition(async () => {
      let successCount = 0
      let failCount = 0
      for (const id of selectedIds) {
        const result = await deleteDocument(id)
        if (result.success) successCount++
        else failCount++
      }
      setDocuments((docs) => docs.filter((doc) => !selectedIds.has(doc.id)))
      setSelectedIds(new Set())
      if (failCount === 0) {
        toast.success(`Deleted ${successCount} document${successCount !== 1 ? "s" : ""}`)
      } else {
        toast.error(`Deleted ${successCount}, failed ${failCount}`)
      }
    })
  }

  useEffect(() => {
    fetchDocuments()
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [viewMode])

  useEffect(() => {
    const supabase = createClient()
    const channel = supabase
      .channel("document-updates")
      .on("postgres_changes", { event: "UPDATE", schema: "public", table: "Document" }, (payload) => {
        const newDoc = payload.new as { id: string; title: string; status: string }
        const oldDoc = payload.old as { status?: string }
        if (newDoc.status === "READY" && oldDoc?.status === "PROCESSING") {
          toast.success(`"${newDoc.title || "Document"}" is ready`, {
            action: {
              label: "Open",
              onClick: () => (window.location.href = `/workspace/documents/${newDoc.id}`),
            },
          })
        } else if (newDoc.status === "FAILED" && oldDoc?.status === "PROCESSING") {
          toast.error(`"${newDoc.title || "Document"}" failed to process`)
        }
        fetchDocuments()
      })
      .on("postgres_changes", { event: "INSERT", schema: "public", table: "Document" }, () => {
        fetchDocuments()
      })
      .on("postgres_changes", { event: "DELETE", schema: "public", table: "Document" }, () => {
        fetchDocuments()
      })
      .subscribe()

    return () => {
      supabase.removeChannel(channel)
    }
  }, [])

  async function fetchDocuments() {
    setLoading(true)
    setSelectedIds(new Set())
    const result = viewMode === "active" ? await getDocuments() : await getArchivedDocuments()
    if (result.success) setDocuments(result.documents as Document[])
    else toast.error(result.error || "Failed to load documents")
    setLoading(false)
  }

  const handleDelete = async (id: string, name: string) => {
    if (!confirm(`Delete "${name}"? This cannot be undone.`)) return
    startTransition(async () => {
      const result = await deleteDocument(id)
      if (result.success) {
        setDocuments(documents.filter((doc) => doc.id !== id))
        toast.success("Document deleted")
      } else {
        toast.error(result.error || "Failed to delete document")
      }
    })
  }

  const handleRetry = async (id: string, name: string) => {
    startTransition(async () => {
      const result = await retryDocument(id)
      if (result.success) {
        toast.success(`Retrying "${name}"`)
        setDocuments((docs) =>
          docs.map((doc) => (doc.id === id ? { ...doc, status: "PROCESSING" as DocumentStatus } : doc))
        )
      } else {
        toast.error(result.error || "Failed to retry document")
      }
    })
  }

  const handleArchive = async (id: string, name: string) => {
    startTransition(async () => {
      const result = await archiveDocument(id)
      if (result.success) {
        setDocuments((docs) => docs.filter((doc) => doc.id !== id))
        toast.success(`"${name}" moved to archive`)
      } else {
        toast.error(result.error || "Failed to archive document")
      }
    })
  }

  const handleRestore = async (id: string, name: string) => {
    startTransition(async () => {
      const result = await restoreDocument(id)
      if (result.success) {
        setDocuments((docs) => docs.filter((doc) => doc.id !== id))
        toast.success(`"${name}" restored`)
      } else {
        toast.error(result.error || "Failed to restore document")
      }
    })
  }

  return (
    <div className="theme-workspace min-h-full" style={{ background: "var(--ws-paper)" }}>
      {/* Page header */}
      <div
        className="flex flex-wrap items-start md:items-end justify-between gap-3"
        style={{
          padding: "20px 16px 16px",
          borderBottom: "1px solid var(--ws-rule)",
          background: "var(--ws-paper-raised)",
        }}
      >
        <div>
          <div
            className="ws-mono"
            style={{
              fontSize: 11,
              color: "var(--ws-accent)",
              fontWeight: 600,
              letterSpacing: "0.2em",
              textTransform: "uppercase",
              marginBottom: 8,
            }}
          >
            library
          </div>
          <h1
            className="ws-sans"
            style={{
              fontSize: 30,
              fontWeight: 300,
              color: "var(--ws-ink)",
              margin: 0,
              letterSpacing: "-0.02em",
            }}
          >
            Your documents
          </h1>
          <div className="mt-1.5" style={{ fontSize: 13, color: "var(--ws-ink-soft)" }}>
            {documents.length} {documents.length === 1 ? "document" : "documents"}
            {lastOpened && viewMode === "active" && (
              <>
                {" · last added "}
                <span style={{ color: "var(--ws-ink)" }}>“{lastOpened.title || lastOpened.fileName}”</span>
                {" "}
                {formatRelative(lastOpened.createdAt)}
              </>
            )}
          </div>
        </div>
        <div className="flex items-center gap-2">
          {/* View mode tabs (active / archived) */}
          <div
            className="flex"
            style={{
              padding: 3,
              background: "var(--ws-paper-sunken)",
              borderRadius: 8,
              border: "1px solid var(--ws-rule)",
            }}
          >
            {(["active", "archived"] as ViewMode[]).map((m) => (
              <button
                key={m}
                onClick={() => setViewMode(m)}
                className="ws-mono"
                style={{
                  padding: "6px 12px",
                  borderRadius: 5,
                  fontSize: 11,
                  textTransform: "uppercase",
                  letterSpacing: "0.08em",
                  fontWeight: viewMode === m ? 600 : 400,
                  background: viewMode === m ? "var(--ws-paper-raised)" : "transparent",
                  color: viewMode === m ? "var(--ws-ink)" : "var(--ws-ink-faint)",
                  border: viewMode === m ? "1px solid var(--ws-rule)" : "1px solid transparent",
                }}
              >
                {m}
              </button>
            ))}
          </div>

          <button
            onClick={() => fetchDocuments()}
            className="p-2 rounded transition-colors"
            style={{ color: "var(--ws-ink-faint)", border: "1px solid var(--ws-rule)", background: "var(--ws-paper-raised)" }}
            aria-label="Refresh"
          >
            <RefreshCw className={cn("w-4 h-4", loading && "animate-spin")} />
          </button>

          {viewMode === "active" && (
            <button
              onClick={() => uploadState.status === "idle" && fileInputRef.current?.click()}
              disabled={uploadState.status !== "idle"}
              className="ws-sans flex items-center gap-1.5 disabled:opacity-50"
              style={{
                padding: "8px 14px",
                fontSize: 13,
                fontWeight: 600,
                color: "var(--ws-cyan)",
                background: "var(--ws-navy)",
                borderRadius: 6,
              }}
            >
              <Plus className="w-3.5 h-3.5" />
              <span>Upload</span>
            </button>
          )}
        </div>
      </div>

      {/* Search + filter row */}
      <div
        className="flex flex-wrap items-center gap-3"
        style={{
          padding: "12px 16px",
          borderBottom: "1px solid var(--ws-rule)",
        }}
      >
        <div className="relative flex-1 min-w-[260px]">
          <Search
            className="absolute left-3 top-1/2 -translate-y-1/2 w-3.5 h-3.5"
            style={{ color: "var(--ws-ink-faint)" }}
          />
          <input
            type="text"
            value={searchQuery}
            onChange={(e) => setSearchQuery(e.target.value)}
            placeholder='Search documents, or ask "what did I study about photosynthesis?"'
            className="w-full focus:outline-none"
            style={{
              padding: "8px 36px 8px 32px",
              background: "var(--ws-paper-sunken)",
              borderRadius: 6,
              fontSize: 13,
              color: "var(--ws-ink)",
              border: "1px solid var(--ws-rule)",
            }}
          />
          {searchQuery && (
            <button
              onClick={() => setSearchQuery("")}
              className="absolute right-2 top-1/2 -translate-y-1/2 p-1 rounded"
              style={{ color: "var(--ws-ink-faint)" }}
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>

        <div className="flex gap-1 flex-wrap" style={{ fontFamily: "'Inter', system-ui, sans-serif" }}>
          {(["ALL", "READY", "PROCESSING", "FAILED"] as StatusFilter[]).map((s) => {
            const count = statusCounts[s]
            if (s !== "ALL" && count === 0) return null
            const active = statusFilter === s
            return (
              <button
                key={s}
                onClick={() => setStatusFilter(s)}
                style={{
                  padding: "6px 10px",
                  borderRadius: 4,
                  fontSize: 11,
                  color: active ? "var(--ws-accent-ink)" : "var(--ws-ink-soft)",
                  background: active ? "var(--ws-accent-soft)" : "transparent",
                  fontWeight: active ? 600 : 400,
                }}
              >
                {STATUS_LABELS[s]} {count}
              </button>
            )
          })}
        </div>
      </div>

      {/* Selection toolbar */}
      {hasSelection && (
        <div
          className="flex items-center justify-between"
          style={{
            padding: "10px 32px",
            background: "var(--ws-accent-soft)",
            borderBottom: "1px solid var(--ws-rule)",
          }}
        >
          <div className="flex items-center gap-3 ws-mono" style={{ fontSize: 12, color: "var(--ws-accent-ink)" }}>
            <span style={{ fontWeight: 600 }}>{selectedIds.size} selected</span>
            <button onClick={clearSelection} style={{ textDecoration: "underline" }}>
              clear
            </button>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handleBatchDelete}
              disabled={isPending}
              className="flex items-center gap-1.5 disabled:opacity-50"
              style={{
                padding: "6px 12px",
                fontSize: 12,
                fontWeight: 500,
                color: "#b91c1c",
                background: "#fef2f2",
                border: "1px solid #fecaca",
                borderRadius: 5,
              }}
            >
              <Trash2 className="w-3.5 h-3.5" />
              delete
            </button>
          </div>
        </div>
      )}

      {/* Hidden file input */}
      <input
        ref={fileInputRef}
        type="file"
        accept=".pdf,.docx,application/pdf,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
        onChange={(e) => {
          const file = e.target.files?.[0]
          if (file) handleFileUpload(file)
          e.target.value = ""
        }}
        className="hidden"
      />

      {/* Body */}
      <div className="px-4 py-4 md:px-8 md:py-5">
        {/* Upload progress card */}
        {uploadState.status !== "idle" && (
          <div
            style={{
              marginBottom: 16,
              padding: 16,
              background: "var(--ws-paper-raised)",
              border: "1px solid var(--ws-accent)",
              borderRadius: 10,
            }}
          >
            <div className="flex items-center gap-3">
              <Loader2 className="w-4 h-4 animate-spin" style={{ color: "var(--ws-accent-ink)" }} />
              <div className="flex-1 min-w-0">
                <div className="truncate" style={{ fontSize: 13, fontWeight: 500, color: "var(--ws-ink)" }}>
                  {uploadState.fileName}
                </div>
                <div
                  className="ws-mono"
                  style={{ fontSize: 10.5, color: "var(--ws-ink-faint)", marginTop: 2 }}
                >
                  {uploadState.status === "uploading" ? "uploading" : "processing"} · {uploadState.progress}%
                </div>
              </div>
            </div>
            <div
              className="mt-3"
              style={{ height: 4, background: "var(--ws-paper-sunken)", borderRadius: 2, overflow: "hidden" }}
            >
              <div
                style={{
                  width: `${uploadState.progress}%`,
                  height: "100%",
                  background: "var(--ws-accent)",
                  transition: "width 0.3s ease",
                }}
              />
            </div>
          </div>
        )}

        {loading ? (
          <div className="flex items-center justify-center" style={{ padding: "80px 0" }}>
            <Loader2 className="w-6 h-6 animate-spin" style={{ color: "var(--ws-accent-ink)" }} />
          </div>
        ) : documents.length === 0 ? (
          // Empty state — also doubles as drop zone
          <div
            onClick={() => uploadState.status === "idle" && fileInputRef.current?.click()}
            onDrop={handleDrop}
            onDragOver={handleDragOver}
            className="flex flex-col items-center justify-center text-center cursor-pointer"
            style={{
              padding: "80px 32px",
              background: "var(--ws-paper-raised)",
              border: "2px dashed var(--ws-rule-strong)",
              borderRadius: 12,
            }}
          >
            <CloudUpload className="w-10 h-10 mb-3" style={{ color: "var(--ws-ink-ghost)" }} />
            <div style={{ fontSize: 16, fontWeight: 600, color: "var(--ws-ink)" }}>
              {viewMode === "active" ? "Your library is empty" : "No archived documents"}
            </div>
            <div className="ws-mono mt-1" style={{ fontSize: 11, color: "var(--ws-ink-faint)" }}>
              {viewMode === "active"
                ? "drop a PDF or DOCX here, or click to browse · max 50MB"
                : "documents you archive will appear here"}
            </div>
          </div>
        ) : filteredDocuments.length === 0 ? (
          <div
            className="flex flex-col items-center justify-center text-center"
            style={{
              padding: "60px 32px",
              background: "var(--ws-paper-raised)",
              border: "1px solid var(--ws-rule)",
              borderRadius: 12,
            }}
          >
            <Search className="w-8 h-8 mb-3" style={{ color: "var(--ws-ink-ghost)" }} />
            <div style={{ fontSize: 15, fontWeight: 600, color: "var(--ws-ink)" }}>No documents found</div>
            <div className="mt-1" style={{ fontSize: 12, color: "var(--ws-ink-soft)" }}>
              Try adjusting your search or filter.
            </div>
            <button
              onClick={() => {
                setSearchQuery("")
                setStatusFilter("ALL")
              }}
              className="ws-sans mt-4"
              style={{
                padding: "6px 14px",
                fontSize: 12,
                fontWeight: 500,
                color: "var(--ws-cyan)",
                background: "var(--ws-navy)",
                borderRadius: 5,
              }}
            >
              Clear filters
            </button>
          </div>
        ) : (
          <div
            className="grid"
            style={{
              gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))",
              gap: 14,
            }}
          >
            {filteredDocuments.map((doc) => (
              <DocumentCard
                key={doc.id}
                doc={doc}
                viewMode={viewMode}
                isSelected={selectedIds.has(doc.id)}
                onToggleSelect={() => toggleSelect(doc.id)}
                onRetry={() => handleRetry(doc.id, doc.title || doc.fileName || "document")}
                onArchive={() => handleArchive(doc.id, doc.title || doc.fileName || "document")}
                onRestore={() => handleRestore(doc.id, doc.title || doc.fileName || "document")}
                onDelete={() => handleDelete(doc.id, doc.title || doc.fileName || "document")}
                disabled={isPending}
              />
            ))}
          </div>
        )}
      </div>
    </div>
  )
}

// ─────────────────────────────────────────────────────────
// Document card — paper, doc thumb, mono meta, action row
// ─────────────────────────────────────────────────────────
function DocumentCard({
  doc,
  viewMode,
  isSelected,
  onToggleSelect,
  onRetry,
  onArchive,
  onRestore,
  onDelete,
  disabled,
}: {
  doc: Document
  viewMode: ViewMode
  isSelected: boolean
  onToggleSelect: () => void
  onRetry: () => void
  onArchive: () => void
  onRestore: () => void
  onDelete: () => void
  disabled: boolean
}) {
  const fileType = doc.mimeType?.includes("pdf") ? "PDF" : doc.mimeType?.includes("word") ? "DOCX" : "DOC"

  const status = (() => {
    switch (doc.status) {
      case "READY":
        return { label: "ready", color: "var(--ws-ok)", icon: CheckCircle2 }
      case "PROCESSING":
        return { label: "processing", color: "var(--ws-warn)", icon: Clock }
      case "PENDING":
        return { label: "pending", color: "var(--ws-ink-faint)", icon: Clock }
      case "FAILED":
        return { label: "failed", color: "#dc2626", icon: AlertCircle }
    }
  })()

  return (
    <div
      className="group relative flex flex-col transition-colors"
      style={{
        background: "var(--ws-paper-raised)",
        border: isSelected ? "1px solid var(--ws-accent)" : "1px solid var(--ws-rule)",
        borderRadius: 10,
        padding: 14,
        boxShadow: isSelected ? "0 0 0 1px var(--ws-accent), 0 4px 14px rgba(14,165,233,0.08)" : "none",
      }}
    >
      {/* Checkbox (corner) */}
      <input
        type="checkbox"
        checked={isSelected}
        onChange={onToggleSelect}
        onClick={(e) => e.stopPropagation()}
        className="absolute top-3 left-3 z-10 cursor-pointer accent-current"
        style={{ accentColor: "var(--ws-accent)" }}
      />

      <Link
        href={`/workspace/documents/${doc.id}`}
        className="flex flex-col flex-1 min-w-0"
        style={{ textDecoration: "none", color: "inherit" }}
      >
        {/* Thumb */}
        <div
          className="relative overflow-hidden flex items-center justify-center mb-2.5"
          style={{
            aspectRatio: "4/3",
            background: "var(--ws-paper-sunken)",
            borderRadius: 6,
          }}
        >
          <div
            className="ws-serif"
            style={{
              width: "70%",
              height: "85%",
              background: "#fff",
              boxShadow: "0 1px 3px rgba(0,0,0,0.1)",
              padding: 8,
              fontSize: 5,
              color: "var(--ws-ink-soft)",
              lineHeight: 1.4,
            }}
          >
            <div style={{ height: 5, background: "var(--ws-ink)", width: "60%", marginBottom: 4 }} />
            <div style={{ fontSize: 4, marginBottom: 3 }}>
              {(doc.title || doc.fileName || "Document").slice(0, 60)}
            </div>
            <div style={{ height: 3, background: "var(--ws-rule)", width: "90%", marginBottom: 2 }} />
            <div style={{ height: 3, background: "var(--ws-rule)", width: "85%", marginBottom: 2 }} />
            <div style={{ height: 3, background: "var(--ws-rule)", width: "70%", marginBottom: 2 }} />
            <div style={{ height: 3, background: "var(--ws-rule)", width: "75%", marginBottom: 2 }} />
            <div style={{ height: 3, background: "var(--ws-rule)", width: "65%" }} />
          </div>
          {doc.status === "PROCESSING" && (
            <span
              className="ws-mono"
              style={{
                position: "absolute",
                top: 8,
                right: 8,
                fontSize: 9,
                color: "var(--ws-warn)",
                background: "var(--ws-paper-raised)",
                padding: "2px 6px",
                borderRadius: 3,
                border: "1px solid var(--ws-rule)",
              }}
            >
              <Loader2 className="w-2.5 h-2.5 inline animate-spin mr-1" />
              processing
            </span>
          )}
        </div>

        {/* Title */}
        <div
          className="ws-sans truncate"
          style={{ fontSize: 13, fontWeight: 600, color: "var(--ws-ink)", lineHeight: 1.3, marginBottom: 4 }}
        >
          {doc.title || doc.fileName || "Untitled Document"}
        </div>

        {/* Subtitle */}
        <div
          className="ws-mono truncate"
          style={{ fontSize: 10, color: "var(--ws-ink-faint)", marginBottom: 8 }}
        >
          {fileType} {doc.pageCount ? `· ${doc.pageCount} pages` : ""}
        </div>

        {/* Meta row */}
        <div
          className="ws-mono flex justify-between items-center"
          style={{ fontSize: 10, color: "var(--ws-ink-soft)" }}
        >
          <span
            className="flex items-center gap-1"
            style={{ color: status.color }}
          >
            <status.icon
              className={cn("w-2.5 h-2.5", doc.status === "PROCESSING" && "animate-pulse")}
            />
            {status.label}
          </span>
          <span>{formatRelative(doc.createdAt)}</span>
        </div>
      </Link>

      {/* Hover actions */}
      <div
        className="absolute top-2 right-2 flex items-center gap-1 opacity-0 group-hover:opacity-100 transition-opacity"
      >
        {viewMode === "active" && doc.status === "FAILED" && (
          <button
            onClick={onRetry}
            disabled={disabled}
            className="p-1 rounded disabled:opacity-50"
            style={{ color: "var(--ws-accent-ink)", background: "var(--ws-paper-raised)", border: "1px solid var(--ws-rule)" }}
            aria-label="Retry"
          >
            <RotateCcw className="w-3 h-3" />
          </button>
        )}
        {viewMode === "active" && (
          <button
            onClick={onArchive}
            disabled={disabled}
            className="p-1 rounded disabled:opacity-50"
            style={{ color: "var(--ws-ink-soft)", background: "var(--ws-paper-raised)", border: "1px solid var(--ws-rule)" }}
            aria-label="Archive"
          >
            <Archive className="w-3 h-3" />
          </button>
        )}
        {viewMode === "archived" && (
          <button
            onClick={onRestore}
            disabled={disabled}
            className="p-1 rounded disabled:opacity-50"
            style={{ color: "var(--ws-ok)", background: "var(--ws-paper-raised)", border: "1px solid var(--ws-rule)" }}
            aria-label="Restore"
          >
            <ArchiveRestore className="w-3 h-3" />
          </button>
        )}
        <button
          onClick={onDelete}
          disabled={disabled}
          className="p-1 rounded disabled:opacity-50"
          style={{ color: "#dc2626", background: "var(--ws-paper-raised)", border: "1px solid var(--ws-rule)" }}
          aria-label="Delete"
        >
          <Trash2 className="w-3 h-3" />
        </button>
      </div>
    </div>
  )
}
