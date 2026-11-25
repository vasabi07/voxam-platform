"use client"

import { useState, useEffect, useRef, useCallback } from "react"
import { ChevronLeft, ChevronRight, ZoomIn, ZoomOut, X, FileText, Loader2, MessageSquare } from "lucide-react"
import { cn } from "@/lib/utils"
import * as pdfjsLib from "pdfjs-dist"

pdfjsLib.GlobalWorkerOptions.workerSrc = "/pdf.worker.min.mjs"

interface PdfViewerProps {
  url: string | null
  documentTitle?: string
  targetPage?: number
  onClose?: () => void
  className?: string
  documentId?: string
  onChatOnDocument?: () => void
  isChatScoped?: boolean
  onPageChange?: (page: number) => void
}

export function PdfViewer({
  url,
  documentTitle,
  targetPage,
  onClose,
  className,
  documentId,
  onChatOnDocument,
  isChatScoped,
  onPageChange,
}: PdfViewerProps) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const containerRef = useRef<HTMLDivElement>(null)
  const [pdf, setPdf] = useState<pdfjsLib.PDFDocumentProxy | null>(null)
  const [currentPage, setCurrentPage] = useState(1)
  const [totalPages, setTotalPages] = useState(0)
  const [scale, setScale] = useState(1.0)
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)

  useEffect(() => {
    if (!url) {
      setLoading(false)
      return
    }

    setLoading(true)
    setError(null)

    const loadPdf = async () => {
      try {
        const loadingTask = pdfjsLib.getDocument(url)
        const pdfDoc = await loadingTask.promise
        setPdf(pdfDoc)
        setTotalPages(pdfDoc.numPages)
        setCurrentPage(targetPage || 1)
        setLoading(false)
      } catch (err: unknown) {
        const errorMessage = err instanceof Error ? err.message : String(err)
        console.error("[PdfViewer] Failed to load PDF:", errorMessage, err)
        setError(`Failed to load PDF: ${errorMessage}`)
        setLoading(false)
      }
    }

    loadPdf()
  }, [url, targetPage])

  useEffect(() => {
    if (targetPage && targetPage >= 1 && targetPage <= totalPages) {
      setCurrentPage(targetPage)
    }
  }, [targetPage, totalPages])

  // Notify parent when current page changes (for page-aware composer suggestions)
  useEffect(() => {
    onPageChange?.(currentPage)
  }, [currentPage, onPageChange])

  // pdf.js allows only ONE render() per canvas at a time. renderPage re-runs whenever the
  // pdf, page or zoom changes (and twice on mount in React strict mode), so a newer call
  // must cancel the render still in flight, and an older call that is still awaiting
  // getPage() must give up. Without this, pdf.js throws "Cannot use the same canvas
  // during multiple render() operations".
  const renderTaskRef = useRef<pdfjsLib.RenderTask | null>(null)
  const renderGenRef = useRef(0)

  const renderPage = useCallback(async () => {
    if (!pdf || !canvasRef.current) return
    const gen = ++renderGenRef.current

    try {
      const previous = renderTaskRef.current
      if (previous) {
        previous.cancel()
        try {
          await previous.promise
        } catch {
          // RenderingCancelledException is expected here
        }
      }
      if (gen !== renderGenRef.current) return

      const page = await pdf.getPage(currentPage)
      if (gen !== renderGenRef.current) return
      const canvas = canvasRef.current
      if (!canvas) return
      const context = canvas.getContext("2d")
      if (!context) return

      const containerWidth = containerRef.current?.clientWidth || 600
      const viewport = page.getViewport({ scale: 1 })
      const fitScale = (containerWidth - 48) / viewport.width
      const actualScale = scale * fitScale

      const scaledViewport = page.getViewport({ scale: actualScale })
      canvas.height = scaledViewport.height
      canvas.width = scaledViewport.width

      const task = page.render({
        canvasContext: context,
        viewport: scaledViewport,
      })
      renderTaskRef.current = task
      try {
        await task.promise
      } finally {
        if (renderTaskRef.current === task) renderTaskRef.current = null
      }
    } catch (err) {
      // A superseded render is cancelled on purpose; anything else is a real failure.
      if ((err as { name?: string } | null)?.name === "RenderingCancelledException") return
      console.error("Failed to render page:", err)
    }
  }, [pdf, currentPage, scale])

  // Invalidate any in-flight call and stop drawing (unmount, or the inputs changed).
  const stopRendering = useCallback(() => {
    renderGenRef.current++
    renderTaskRef.current?.cancel()
  }, [])

  useEffect(() => {
    renderPage()
    return stopRendering
  }, [renderPage, stopRendering])

  const goToPrevPage = () => {
    if (currentPage > 1) setCurrentPage(currentPage - 1)
  }

  const goToNextPage = () => {
    if (currentPage < totalPages) setCurrentPage(currentPage + 1)
  }

  const zoomIn = () => setScale((s) => Math.min(s + 0.25, 3))
  const zoomOut = () => setScale((s) => Math.max(s - 0.25, 0.5))

  if (!url) {
    return (
      <div
        className={cn("flex flex-col items-center justify-center h-full", className)}
        style={{ background: "var(--ws-paper-sunken)" }}
      >
        <FileText className="w-10 h-10 mb-3" style={{ color: "var(--ws-ink-ghost)" }} />
        <p style={{ fontSize: 13, color: "var(--ws-ink-soft)" }}>No document selected</p>
        <p className="ws-mono mt-1" style={{ fontSize: 11, color: "var(--ws-ink-faint)" }}>
          select a document to view it here
        </p>
      </div>
    )
  }

  return (
    <div
      className={cn("flex flex-col h-full overflow-hidden", className)}
      style={{ background: "var(--ws-paper-sunken)" }}
    >
      {/* Toolbar */}
      <div
        className="flex items-center justify-between"
        style={{
          height: 38,
          padding: "0 14px",
          borderBottom: "1px solid var(--ws-rule)",
          background: "var(--ws-paper-raised)",
        }}
      >
        <div className="flex items-center gap-2 ws-mono" style={{ fontSize: 11, color: "var(--ws-ink-soft)" }}>
          <button
            onClick={goToPrevPage}
            disabled={currentPage <= 1 || loading}
            className="disabled:opacity-30"
            aria-label="Previous page"
          >
            <ChevronLeft className="w-3.5 h-3.5" />
          </button>
          <span style={{ color: "var(--ws-ink)", padding: "0 4px" }}>
            p.{currentPage} / {totalPages || "—"}
          </span>
          <button
            onClick={goToNextPage}
            disabled={currentPage >= totalPages || loading}
            className="disabled:opacity-30"
            aria-label="Next page"
          >
            <ChevronRight className="w-3.5 h-3.5" />
          </button>
          <span style={{ width: 1, height: 12, background: "var(--ws-rule)", margin: "0 6px" }} />
          <button
            onClick={zoomOut}
            disabled={scale <= 0.5}
            className="disabled:opacity-30"
            aria-label="Zoom out"
          >
            <ZoomOut className="w-3.5 h-3.5" />
          </button>
          <span style={{ minWidth: 38, textAlign: "center" }}>{Math.round(scale * 100)}%</span>
          <button
            onClick={zoomIn}
            disabled={scale >= 3}
            className="disabled:opacity-30"
            aria-label="Zoom in"
          >
            <ZoomIn className="w-3.5 h-3.5" />
          </button>
        </div>
        <div className="flex items-center gap-2 ws-mono" style={{ fontSize: 11, color: "var(--ws-ink-faint)" }}>
          {!isChatScoped && documentId && onChatOnDocument && (
            <button
              onClick={onChatOnDocument}
              className="flex items-center gap-1 px-2 py-1 rounded transition-colors"
              style={{
                fontSize: 11,
                color: "var(--ws-accent-ink)",
                background: "var(--ws-accent-soft)",
              }}
              title="Start a document-scoped chat"
            >
              <MessageSquare className="w-3 h-3" />
              <span className="hidden sm:inline">scope chat</span>
            </button>
          )}
          {onClose && (
            <button
              onClick={onClose}
              className="p-1 rounded transition-colors"
              style={{ color: "var(--ws-ink-faint)" }}
              aria-label="Close PDF"
            >
              <X className="w-3.5 h-3.5" />
            </button>
          )}
        </div>
      </div>

      {/* Page surface */}
      <div ref={containerRef} className="flex-1 overflow-auto" style={{ padding: "20px 24px" }}>
        {loading ? (
          <div className="flex items-center justify-center h-full">
            <Loader2 className="w-6 h-6 animate-spin" style={{ color: "var(--ws-accent-ink)" }} />
          </div>
        ) : error ? (
          <div className="flex flex-col items-center justify-center h-full" style={{ color: "#b91c1c" }}>
            <p style={{ fontSize: 13 }}>{error}</p>
          </div>
        ) : (
          <div className="flex justify-center">
            <canvas
              ref={canvasRef}
              style={{
                background: "#fff",
                boxShadow: "0 1px 2px rgba(0,0,0,0.05), 0 4px 16px rgba(0,0,0,0.04)",
                borderRadius: 2,
                maxWidth: "100%",
              }}
            />
          </div>
        )}
      </div>

      {/* Footer — title strip */}
      {documentTitle && (
        <div
          className="ws-mono"
          style={{
            padding: "8px 14px",
            borderTop: "1px solid var(--ws-rule)",
            background: "var(--ws-paper-raised)",
            fontSize: 10,
            color: "var(--ws-ink-faint)",
            letterSpacing: "0.04em",
            textAlign: "center",
            textTransform: "uppercase",
          }}
        >
          <span className="truncate inline-block" style={{ maxWidth: "100%" }}>
            {documentTitle}
          </span>
        </div>
      )}
    </div>
  )
}
