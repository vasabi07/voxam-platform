"use client"

import { usePathname } from "next/navigation"
import { WorkspaceNavbar } from '@/components/workspace-nav'
import { FeedbackWidget } from "@/components/FeedbackWidget"
import { OnboardingTour } from "@/components/OnboardingTour"

export default function WorkspaceLayout({
  children,
}: {
  children: React.ReactNode
}) {
  const pathname = usePathname()
  // Hide nav for full-screen text-exam runs. Voice exams live at top-level
  // /exam/* which doesn't render this layout.
  const isExamPage =
    pathname?.startsWith("/workspace/text-exam/") &&
    pathname !== "/workspace/text-exam/setup"

  return (
    <div className="relative flex h-screen w-full flex-col bg-background text-foreground overflow-hidden">
      {!isExamPage && <WorkspaceNavbar />}
      <main className="flex-1 min-h-0 overflow-auto">
        {children}
      </main>
      {!isExamPage && <OnboardingTour />}
      {!isExamPage && <FeedbackWidget />}
    </div>
  )
}
