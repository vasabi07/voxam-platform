import type { Metadata } from "next"

export const metadata: Metadata = {
  title: "VOXAM CLAT, AI Voice Examination Platform",
  description:
    "The first AI that examines your CLAT legal reasoning, not your memory. Explain your answer out loud. Get challenged with follow-ups. Know exactly where you stand.",
  alternates: {
    canonical: "/clat",
  },
  openGraph: {
    title: "VOXAM CLAT, AI Voice Examination Platform",
    description:
      "The first AI that examines your CLAT legal reasoning, not your memory. Explain your answer out loud. Get challenged with follow-ups. Know exactly where you stand.",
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
