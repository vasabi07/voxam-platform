"use client"

import { useState, useEffect } from "react"
import { createClient } from "@/lib/supabase/client"
import { GKStoryViewer, type GKNugget } from "@/components/clat/GKStoryViewer"
import { CalendarDays, ChevronDown, Loader2, Newspaper } from "lucide-react"

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"

interface DateInfo {
  date: string
  count: number
}

export default function GKDailyPage() {
  const [nuggets, setNuggets] = useState<GKNugget[]>([])
  const [currentDate, setCurrentDate] = useState<string | null>(null)
  const [dates, setDates] = useState<DateInfo[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState<string | null>(null)
  const [showDatePicker, setShowDatePicker] = useState(false)

  // Fetch available dates
  useEffect(() => {
    const fetchDates = async () => {
      try {
        const supabase = createClient()
        const {
          data: { session },
        } = await supabase.auth.getSession()
        if (!session?.access_token) return

        const res = await fetch(`${API_URL}/gk/dates?limit=30`, {
          headers: { Authorization: `Bearer ${session.access_token}` },
        })
        const data = await res.json()
        if (data.success && data.dates?.length) {
          setDates(data.dates)
        }
      } catch {
        // Non-critical — date picker just won't show
      }
    }
    fetchDates()
  }, [])

  // Fetch nuggets for the selected (or latest) date
  useEffect(() => {
    const fetchNuggets = async () => {
      setLoading(true)
      setError(null)

      try {
        const supabase = createClient()
        const {
          data: { session },
        } = await supabase.auth.getSession()
        if (!session?.access_token) {
          setError("Not authenticated")
          setLoading(false)
          return
        }

        const dateParam = currentDate ? `?date=${currentDate}` : ""
        const res = await fetch(`${API_URL}/gk/daily${dateParam}`, {
          headers: { Authorization: `Bearer ${session.access_token}` },
        })
        const data = await res.json()

        if (data.success) {
          setNuggets(data.nuggets || [])
          setCurrentDate(data.date)
        } else {
          setError(data.error || "Failed to load GK content")
        }
      } catch (e) {
        setError("Network error — could not reach the server")
      } finally {
        setLoading(false)
      }
    }

    fetchNuggets()
  }, [currentDate])

  // Loading state
  if (loading) {
    return (
      <div className="flex h-full items-center justify-center">
        <div className="flex flex-col items-center gap-4">
          <Loader2 className="h-8 w-8 animate-spin text-[#E8C547]" />
          <span
            className="text-sm tracking-[0.15em] text-[#BFBFBF]"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            LOADING DAILY GK
          </span>
        </div>
      </div>
    )
  }

  // Error state
  if (error) {
    return (
      <div className="flex h-full items-center justify-center px-6">
        <div className="text-center max-w-sm">
          <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-full bg-[#1a1a1a]">
            <Newspaper className="h-7 w-7 text-[#5a5a55]" />
          </div>
          <p className="text-sm text-[#BFBFBF] mb-1">{error}</p>
          <button
            onClick={() => setCurrentDate(null)}
            className="mt-3 text-xs text-[#E8C547] hover:underline"
          >
            Try again
          </button>
        </div>
      </div>
    )
  }

  // Empty state
  if (nuggets.length === 0) {
    return (
      <div className="flex h-full items-center justify-center px-6">
        <div className="text-center max-w-sm">
          <div className="mx-auto mb-4 flex h-14 w-14 items-center justify-center rounded-full bg-[#1a1a1a]">
            <CalendarDays className="h-7 w-7 text-[#E8C547]" />
          </div>
          <h2
            className="text-lg font-semibold text-white mb-1"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            You&apos;re all caught up!
          </h2>
          <p className="text-sm text-[#BFBFBF]">
            No GK content available{currentDate ? ` for ${formatDateShort(currentDate)}` : " yet"}.
            Check back tomorrow.
          </p>
          {dates.length > 0 && (
            <button
              onClick={() => setShowDatePicker(true)}
              className="mt-4 inline-flex items-center gap-1.5 text-xs text-[#E8C547] hover:underline"
            >
              <CalendarDays size={14} />
              Browse past dates
            </button>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="relative flex h-full flex-col">
      {/* Date selector bar */}
      <div className="flex items-center justify-between px-4 py-2 border-b border-[rgba(255,255,255,0.06)]">
        <button
          onClick={() => setShowDatePicker(!showDatePicker)}
          className="inline-flex items-center gap-1.5 text-xs text-[#BFBFBF] hover:text-white transition-colors"
          style={{ fontFamily: "'Inter', sans-serif" }}
        >
          <CalendarDays size={14} className="text-[#E8C547]" />
          <span className="tracking-[0.08em]">
            {currentDate ? formatDateShort(currentDate) : "Latest"}
          </span>
          <ChevronDown
            size={12}
            className={`transition-transform ${showDatePicker ? "rotate-180" : ""}`}
          />
        </button>
        <span className="text-xs text-[#5a5a55]" style={{ fontFamily: "'Inter', sans-serif" }}>
          {nuggets.length} stories
        </span>
      </div>

      {/* Date picker dropdown */}
      {showDatePicker && dates.length > 0 && (
        <div className="absolute top-[42px] left-0 right-0 z-30 bg-[#121317] border-b border-[rgba(255,255,255,0.06)] max-h-[200px] overflow-y-auto">
          {dates.map((d) => (
            <button
              key={d.date}
              onClick={() => {
                setCurrentDate(d.date)
                setShowDatePicker(false)
              }}
              className={`w-full flex items-center justify-between px-5 py-2.5 text-sm transition-colors ${
                d.date === currentDate
                  ? "bg-[rgba(232,197,71,0.08)] text-[#E8C547]"
                  : "text-[#BFBFBF] hover:bg-[rgba(255,255,255,0.04)]"
              }`}
              style={{ fontFamily: "'Inter', sans-serif" }}
            >
              <span>{formatDateShort(d.date)}</span>
              <span className="text-xs text-[#5a5a55]">{d.count} stories</span>
            </button>
          ))}
        </div>
      )}

      {/* Story viewer */}
      <div className="flex-1 min-h-0">
        <GKStoryViewer nuggets={nuggets} date={currentDate!} apiUrl={API_URL} />
      </div>
    </div>
  )
}

// ---- Helpers ----------------------------------------------------------------

function formatDateShort(dateStr: string): string {
  const d = new Date(dateStr + "T00:00:00")
  const months = [
    "Jan", "Feb", "Mar", "Apr", "May", "Jun",
    "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
  ]
  return `${d.getDate()} ${months[d.getMonth()]} ${d.getFullYear()}`
}
