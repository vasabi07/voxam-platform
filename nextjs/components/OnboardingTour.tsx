"use client"

import { useEffect, useState, useCallback } from "react"
import { driver, type DriveStep, type Config } from "driver.js"
import "driver.js/dist/driver.css"
import { useSession } from "@/lib/auth-client"

// Plain copy, no exclamation marks or "AI-powered" phrasing (same rules as the rest of the workspace, ADR 0035).
// Styled to the dark workspace theme by `.voxam-tour-popover` in app/globals.css.
const TOUR_STEPS: DriveStep[] = [
  {
    popover: {
      title: "Welcome to VOXAM",
      description: "A short look at the four parts of your workspace. It takes under a minute, and you can skip it.",
      side: "over",
      align: "center",
    },
  },
  {
    element: '[data-tour="documents"]',
    popover: {
      title: "Library",
      description: "Upload your notes or a textbook chapter as a PDF or image. Everything else works from what you put here.",
      side: "bottom",
      align: "center",
    },
  },
  {
    element: '[data-tour="chat"]',
    popover: {
      title: "Chat",
      description: "Ask about anything in your documents. Answers come with the page they are taken from.",
      side: "bottom",
      align: "center",
    },
  },
  {
    element: '[data-tour="exam"]',
    popover: {
      title: "Exams",
      description: "Pick a document and you are examined on it out loud, with follow-up questions. A written report follows each exam.",
      side: "bottom",
      align: "center",
    },
  },
  {
    element: '[data-tour="analytics"]',
    popover: {
      title: "Progress",
      description: "What you have got right over time, and the topics that need another look.",
      side: "bottom",
      align: "center",
    },
  },
  {
    element: '[data-tour="credits"]',
    popover: {
      title: "Minutes and pages",
      description: "How much exam time and upload space you have left.",
      side: "bottom",
      align: "center",
    },
  },
  {
    popover: {
      title: "Start with a document",
      description: "Upload one in the Library, then take a short exam on it.",
      side: "over",
      align: "center",
    },
  },
]

export function OnboardingTour() {
  const { data: session } = useSession()
  const [mounted, setMounted] = useState(false)

  const startTour = useCallback(() => {
    const driverObj = driver({
      showProgress: true,
      animate: true,
      allowClose: true,
      overlayColor: "rgba(0, 0, 0, 0.6)",
      stagePadding: 8,
      stageRadius: 8,
      popoverClass: "voxam-tour-popover",
      steps: TOUR_STEPS,
      nextBtnText: "Next",
      prevBtnText: "Back",
      doneBtnText: "Done",
      progressText: "{{current}} of {{total}}",
      onDestroyed: () => {
        if (session?.user?.id) {
          localStorage.setItem(`tour_completed_${session.user.id}`, "true")
        }
      },
    } as Config)

    driverObj.drive()
  }, [session?.user?.id])

  useEffect(() => {
    setMounted(true)
  }, [])

  useEffect(() => {
    if (!mounted || !session?.user?.id) return

    const hasCompletedTour = localStorage.getItem(`tour_completed_${session.user.id}`)
    if (!hasCompletedTour) {
      // Small delay to let the page render and navbar to mount
      const timer = setTimeout(startTour, 800)
      return () => clearTimeout(timer)
    }
  }, [session?.user?.id, mounted, startTour])

  return null
}

// Export function to restart tour (can be called from settings)
export function restartTour(userId: string) {
  localStorage.removeItem(`tour_completed_${userId}`)
  window.location.href = "/workspace/documents"
}
