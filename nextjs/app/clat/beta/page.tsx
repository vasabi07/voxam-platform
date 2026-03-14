"use client"

import { useState } from "react"
import Link from "next/link"
import { motion } from "motion/react"
import { ArrowRight, CheckCircle, Loader2 } from "lucide-react"
import { Button } from "@/components/ui/button"
import { MeshGradientBg } from "@/components/ui/mesh-gradient-bg"

export default function BetaWaitlistPage() {
  const [email, setEmail] = useState("")
  const [status, setStatus] = useState<"idle" | "loading" | "success" | "error">("idle")
  const [errorMessage, setErrorMessage] = useState("")

  async function handleSubmit(e: React.FormEvent) {
    e.preventDefault()
    setStatus("loading")
    setErrorMessage("")

    try {
      const res = await fetch("/api/beta-waitlist", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ email, source: "clat" }),
      })

      const data = await res.json()

      if (!res.ok) {
        setErrorMessage(data.error || "Something went wrong. Please try again.")
        setStatus("error")
        return
      }

      setStatus("success")
    } catch {
      setErrorMessage("Something went wrong. Please try again.")
      setStatus("error")
    }
  }

  return (
    <div className="min-h-screen bg-black text-white overflow-x-hidden">
      <MeshGradientBg
        colors={["#000000", "#1a0f00", "#3d2200", "#f59e0b"]}
        speed={0.3}
        distortion={0.6}
        swirl={0.5}
        veilClassName="bg-black/30"
      />

      {/* Header */}
      <header className="fixed top-0 z-50 w-full">
        <div className="absolute inset-0 bg-black/60 backdrop-blur-xl border-b border-white/10" />
        <div className="relative container mx-auto flex h-20 items-center justify-between px-6">
          <Link href="/" className="flex items-center gap-2 group">
            <span className="text-2xl font-bold tracking-tight text-white" style={{ fontFamily: "'Clash Display', sans-serif" }}>VOXAM</span>
          </Link>
        </div>
      </header>

      <main className="relative min-h-screen flex items-center justify-center pt-20">
        <div className="container mx-auto px-6 py-20">
          <motion.div
            className="max-w-lg mx-auto text-center"
            initial={{ opacity: 0, y: 30 }}
            animate={{ opacity: 1, y: 0 }}
            transition={{ duration: 0.8 }}
          >
            <span className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-amber-500/15 border border-amber-500/30 text-sm font-medium text-amber-400 mb-8">
              Beta Access
            </span>

            <h1
              className="text-4xl md:text-5xl font-bold tracking-tight mb-6"
              style={{ fontFamily: "'Clash Display', sans-serif" }}
            >
              We&apos;re almost{" "}
              <span className="text-amber-400">ready.</span>
            </h1>

            <p className="text-lg text-white/50 leading-relaxed mb-10">
              We&apos;re looking for beta testers to try VOXAM&apos;s AI-powered CLAT examination before public launch. Sign up and we&apos;ll reach out with early access.
            </p>

            {status === "success" ? (
              <motion.div
                initial={{ opacity: 0, scale: 0.95 }}
                animate={{ opacity: 1, scale: 1 }}
                className="flex flex-col items-center gap-4"
              >
                <div className="w-16 h-16 rounded-full bg-emerald-500/20 flex items-center justify-center">
                  <CheckCircle className="h-8 w-8 text-emerald-400" />
                </div>
                <p className="text-lg font-medium text-white">You&apos;re on the list.</p>
                <p className="text-white/40">We&apos;ll reach out when it&apos;s your turn.</p>
              </motion.div>
            ) : (
              <form onSubmit={handleSubmit} className="flex flex-col sm:flex-row gap-3 max-w-md mx-auto">
                <input
                  type="email"
                  required
                  placeholder="your@email.com"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="flex-1 h-12 px-5 rounded-full bg-white/10 border border-white/20 text-white placeholder:text-white/30 focus:outline-none focus:border-amber-500/50 focus:ring-1 focus:ring-amber-500/30 transition-colors"
                />
                <Button
                  type="submit"
                  disabled={status === "loading"}
                  className="h-12 rounded-full px-8 font-semibold bg-amber-500 hover:bg-amber-600 text-black disabled:opacity-50"
                >
                  {status === "loading" ? (
                    <Loader2 className="h-5 w-5 animate-spin" />
                  ) : (
                    <>
                      Join Beta
                      <ArrowRight className="ml-2 h-4 w-4" />
                    </>
                  )}
                </Button>
              </form>
            )}

            {status === "error" && (
              <p className="text-red-400 text-sm mt-4">{errorMessage}</p>
            )}
          </motion.div>
        </div>
      </main>
    </div>
  )
}
