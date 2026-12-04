"use client"

import { WorkspaceNavbar } from '@/components/workspace-nav'
import { FeedbackWidget } from "@/components/FeedbackWidget"
import { OnboardingTour } from "@/components/OnboardingTour"

export default function WorkspaceLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return (
    // theme-workspace here, once, so every /workspace page shares the workspace look (it used to be applied page
    // by page, and only chat and the library had it).
    <div className="theme-workspace relative flex h-screen w-full flex-col bg-background text-foreground overflow-hidden">
      <WorkspaceNavbar />
      <main className="flex-1 min-h-0 overflow-auto">
        {children}
      </main>
      <OnboardingTour />
      <FeedbackWidget />
    </div>
  )
}
