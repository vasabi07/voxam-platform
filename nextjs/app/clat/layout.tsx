import type { Metadata } from "next"

export const metadata: Metadata = {
  title: "CLAT Exam Prep with AI Voice Examination | VOXAM",
  description:
    "CLAT practice that examines your legal reasoning, not your memory. Explain your answer out loud. Get challenged with follow-ups. See exactly where you stand.",
  alternates: {
    canonical: "/clat",
  },
  openGraph: {
    title: "CLAT Exam Prep with AI Voice Examination | VOXAM",
    description:
      "CLAT practice that examines your legal reasoning, not your memory. Explain your answer out loud. Get challenged with follow-ups. See exactly where you stand.",
    url: "https://www.voxam.in/clat",
    siteName: "VOXAM",
    type: "website",
  },
  twitter: {
    card: "summary_large_image",
    title: "CLAT Exam Prep with AI Voice Examination | VOXAM",
    description:
      "CLAT practice that examines your legal reasoning, not your memory. Explain your answer out loud. Get challenged with follow-ups.",
  },
}

export default function CLATLayout({
  children,
}: {
  children: React.ReactNode
}) {
  return children
}
