import type { Metadata } from "next"

export const metadata: Metadata = {
  title: "NCERT Board Exam Prep with AI Voice Exams - VOXAM",
  description:
    "Ace your CBSE board exams with AI voice-based practice. Upload NCERT textbooks, get AI-generated question papers, and master concepts through voice exams.",
  alternates: {
    canonical: "/ncert",
  },
  openGraph: {
    title: "NCERT Board Exam Prep with AI Voice Exams - VOXAM",
    description:
      "Ace your CBSE board exams with AI voice-based practice. Upload NCERT textbooks, get AI-generated question papers, and master concepts through voice exams.",
    url: "https://www.voxam.in/ncert",
    siteName: "VOXAM",
    type: "website",
  },
}

export default function NCERTLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return children
}
