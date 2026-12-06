import type { Metadata, Viewport } from "next";
import { geistSans, geistMono, workspaceSans, workspaceMono } from "@/app/fonts/sans-mono"
import { serifWorkspace as workspaceSerif } from "@/app/fonts/source-serif"
import { ThemeProvider } from "@/components/theme-provider";
import { Toaster } from "@/components/ui/sonner";
import { SmoothAnchors } from "@/components/site/SmoothAnchors";
import { PausedProvider, PausedBar } from "@/components/site/Paused";
import "./globals.css";



// Workspace fonts — used by /workspace/chat + /workspace/documents (Track Q chrome + paper canvas).



export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  viewportFit: "cover",
};

export const metadata: Metadata = {
  metadataBase: new URL("https://www.voxam.in"),
  alternates: {
    canonical: "/",
  },
  title: "VOXAM - AI Voice Examination Platform for Students",
  description:
    "Upload your notes or a textbook chapter and VOXAM examines you on it out loud, with follow-up questions, then shows where your understanding breaks. For school, college and entrance exam students.",
  keywords: [
    "AI exam",
    "voice learning",
    "study platform",
    "AI tutor",
    "exam preparation",
  ],
  authors: [{ name: "Vasanthan Arutselvan" }],
  icons: {
    icon: "/logo-icon.png",
    apple: "/logo-icon.png",
  },
  verification: {
    google: "Fx9d82WAVdIJXteK16UsCtYdRkBMERBEyDoUc3Ada9U",
  },
  openGraph: {
    title: "VOXAM - Learn by Speaking",
    description:
      "Upload your notes and get examined on them out loud, with follow-up questions and a written report.",
    url: "https://www.voxam.in",
    siteName: "VOXAM",
    type: "website",
    images: ["/logo-full.png"],
  },
};

const jsonLd = {
  "@context": "https://schema.org",
  "@graph": [
    {
      "@type": "Organization",
      "@id": "https://www.voxam.in/#organization",
      name: "VOXAM",
      url: "https://www.voxam.in",
      logo: {
        "@type": "ImageObject",
        url: "https://www.voxam.in/logo-full.png",
      },
      founder: {
        "@type": "Person",
        name: "Vasanthan Arutselvan",
      },
      email: "vasanthan@voxam.in",
      sameAs: [
        "https://x.com/vaboram",
        "https://linkedin.com/in/vasanthan-arutselvan",
        "https://linkedin.com/company/112977244",
      ],
    },
    {
      "@type": "WebSite",
      "@id": "https://www.voxam.in/#website",
      name: "VOXAM",
      url: "https://www.voxam.in",
      publisher: { "@id": "https://www.voxam.in/#organization" },
    },
    {
      "@type": "SoftwareApplication",
      name: "VOXAM",
      applicationCategory: "EducationalApplication",
      operatingSystem: "Web",
      url: "https://www.voxam.in",
      offers: [
        {
          "@type": "Offer",
          name: "Free",
          price: "0",
          priceCurrency: "INR",
          description: "15 minutes of voice exam time",
        },
        {
          "@type": "Offer",
          name: "Starter",
          price: "399",
          priceCurrency: "INR",
          description: "5 hours of voice exam time per month",
        },
        {
          "@type": "Offer",
          name: "Pro",
          price: "699",
          priceCurrency: "INR",
          description: "15 hours of voice exam time per month",
        },
        {
          "@type": "Offer",
          name: "Ultimate",
          price: "1299",
          priceCurrency: "INR",
          description: "40 hours of voice exam time per month",
        },
      ],
    },
  ],
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en" suppressHydrationWarning>
      <body
        className={`${geistSans.variable} ${geistMono.variable} ${workspaceSans.variable} ${workspaceMono.variable} ${workspaceSerif.variable} antialiased`}
      >
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
        />
        <ThemeProvider
          attribute="class"
          defaultTheme="light"
          forcedTheme="light"
          disableTransitionOnChange
        >
          <PausedProvider paused={process.env.BACKEND_PAUSED === "true"}>
            <PausedBar />
            {children}
          </PausedProvider>
          <Toaster position="bottom-right" richColors />
          <SmoothAnchors />
        </ThemeProvider>
      </body>
    </html>
  );
}
