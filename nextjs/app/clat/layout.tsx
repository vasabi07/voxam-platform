import type { Metadata } from "next"

export const metadata: Metadata = {
  title: "CLAT Exam Preparation with AI Voice Examinations - VOXAM",
  description:
    "Prepare for CLAT with AI-powered voice exams. Practice legal reasoning, logical reasoning, English, GK, and quantitative aptitude with instant AI feedback.",
  alternates: {
    canonical: "/clat",
  },
  openGraph: {
    title: "CLAT Exam Preparation with AI Voice Examinations - VOXAM",
    description:
      "Prepare for CLAT with AI-powered voice exams. Practice legal reasoning, logical reasoning, English, GK, and quantitative aptitude with instant AI feedback.",
    url: "https://www.voxam.in/clat",
    siteName: "VOXAM",
    type: "website",
  },
}

export default function CLATLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return children
}
