"use client"

/**
 * CLAT pricing / checkout.
 *
 * Single-SKU page (CLAT 2027 term-pass, ₹4,999). Renders the plan card,
 * loads the Razorpay Checkout script, hits `/api/payment/create-order`
 * with `product: "CLAT"`, opens the modal. The webhook
 * (`/api/webhooks/payment`) credits the Entitlement asynchronously; we
 * poll the user's entitlement via `/api/credits` after success so the
 * UI can show "Access unlocked" before redirecting to `/clat/pre-exam`.
 *
 * Lives in `/clat/(app)/` so auth + the CLAT shell layout are inherited.
 * The "Buy pass" CTA on the public `/clat` landing routes here (which
 * triggers the login redirect via middleware if the visitor isn't signed
 * in yet).
 */

import { useState, useEffect } from "react"
import { useRouter } from "next/navigation"
import Link from "next/link"
import { toast } from "sonner"
import { Loader2, Check, Mic, MessageSquare, Calendar, ShieldCheck } from "lucide-react"
import { createClient } from "@/lib/supabase/client"
import { getCLATPlans } from "./actions"
import type { Plan } from "@/app/generated/prisma"

declare global {
  interface Window {
    Razorpay: new (options: RazorpayOptions) => RazorpayInstance
  }
}

interface RazorpayOptions {
  key: string
  amount: number
  currency: string
  name: string
  description: string
  order_id: string
  handler: (response: RazorpayResponse) => void
  prefill?: { email?: string; name?: string }
  theme?: { color?: string }
  modal?: { ondismiss?: () => void }
}

interface RazorpayInstance {
  open: () => void
  close: () => void
}

interface RazorpayResponse {
  razorpay_payment_id: string
  razorpay_order_id: string
  razorpay_signature: string
}

export default function CLATPricingPage() {
  const router = useRouter()
  const [plans, setPlans] = useState<Plan[]>([])
  const [loading, setLoading] = useState(true)
  const [processing, setProcessing] = useState<string | null>(null)
  const [success, setSuccess] = useState(false)
  const [userEmail, setUserEmail] = useState<string>("")

  // Razorpay checkout script
  useEffect(() => {
    const script = document.createElement("script")
    script.src = "https://checkout.razorpay.com/v1/checkout.js"
    script.async = true
    document.body.appendChild(script)
    return () => {
      try { document.body.removeChild(script) } catch { /* ignore */ }
    }
  }, [])

  // Plans + user email
  useEffect(() => {
    let cancelled = false
    async function load() {
      const supabase = createClient()
      const { data: { user } } = await supabase.auth.getUser()
      if (!cancelled && user?.email) setUserEmail(user.email)

      try {
        const rows = await getCLATPlans()
        if (!cancelled) {
          setPlans(rows.filter(p => p.priceMinor > 0 && p.active))
          setLoading(false)
        }
      } catch (e) {
        console.error("Failed to load CLAT plans:", e)
        if (!cancelled) setLoading(false)
      }
    }
    load()
    return () => { cancelled = true }
  }, [])

  const handleBuy = async (plan: Plan) => {
    setProcessing(plan.code)
    try {
      const res = await fetch("/api/payment/create-order", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ product: "CLAT", planCode: plan.code }),
      })
      const data = await res.json()
      if (!res.ok || !data.success) {
        throw new Error(data.error || "Could not create order")
      }
      const options: RazorpayOptions = {
        key: data.keyId,
        amount: data.amount,
        currency: data.currency,
        name: "VOXAM CLAT",
        description: data.planName,
        order_id: data.orderId,
        handler: async (response) => {
          setProcessing(null)
          setSuccess(true)
          toast.success("Payment received — unlocking your access…", {
            description: `Order ID: ${response.razorpay_order_id}`,
          })
          // The webhook does the actual entitlement grant. Give it a
          // moment, then route the user into the product.
          setTimeout(() => router.push("/clat/pre-exam"), 3500)
        },
        prefill: { email: userEmail },
        theme: { color: "#E8C547" },
        modal: { ondismiss: () => setProcessing(null) },
      }
      new window.Razorpay(options).open()
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "Could not start checkout")
      setProcessing(null)
    }
  }

  if (loading) {
    return (
      <div className="min-h-full flex items-center justify-center" style={{ background: "#0A0A0A" }}>
        <Loader2 className="w-5 h-5 animate-spin" style={{ color: "#E8C547" }} />
      </div>
    )
  }

  if (success) {
    return (
      <div className="min-h-full flex items-center justify-center px-6" style={{ background: "#0A0A0A" }}>
        <div className="max-w-md text-center">
          <div
            className="mx-auto mb-5 flex items-center justify-center"
            style={{ width: 56, height: 56, borderRadius: 28, background: "#E8C54722", border: "1px solid #E8C547" }}
          >
            <Check className="w-6 h-6" style={{ color: "#E8C547" }} />
          </div>
          <h1 className="text-2xl font-light text-white mb-2" style={{ fontFamily: "'Inter', sans-serif" }}>
            Payment received
          </h1>
          <p className="text-sm text-[#BFBFBF]" style={{ fontFamily: "'Inter', sans-serif" }}>
            Unlocking your CLAT 2027 access. Redirecting to your dashboard…
          </p>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-full px-6 py-10" style={{ background: "#0A0A0A", color: "#fff" }}>
      <div className="max-w-2xl mx-auto">
        <div className="border-b border-[#E8C547]/30 pb-6 mb-8">
          <div
            className="text-[10px] tracking-[0.2em] text-[#E8C547] font-semibold mb-2"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            CLAT UG · TERM PASS
          </div>
          <h1
            className="text-3xl font-light tracking-tight text-white"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            One pass. Through CLAT 2027.
          </h1>
          <p className="mt-3 text-sm text-[#BFBFBF] leading-relaxed" style={{ fontFamily: "'Inter', sans-serif" }}>
            Unlimited mock papers, voice exam practice, and daily current-affairs.
            One payment, valid until the day of the CLAT 2027 exam.
          </p>
        </div>

        {plans.length === 0 ? (
          <div className="text-sm text-[#BFBFBF]" style={{ fontFamily: "'Inter', sans-serif" }}>
            No active plans found. <Link href="/clat" style={{ color: "#E8C547" }}>Back to landing</Link>.
          </div>
        ) : (
          plans.map((plan) => (
            <PlanCard
              key={plan.id}
              plan={plan}
              busy={processing === plan.code}
              onBuy={() => handleBuy(plan)}
            />
          ))
        )}

        <p
          className="mt-6 text-center text-[10px] tracking-[0.1em] text-[#7A7A7A]"
          style={{ fontFamily: "'Inter', sans-serif" }}
        >
          Payments secured by Razorpay · Refundable within 7 days · GST included
        </p>
      </div>
    </div>
  )
}

function PlanCard({ plan, busy, onBuy }: { plan: Plan; busy: boolean; onBuy: () => void }) {
  const symbol = plan.currency === "INR" ? "₹" : "$"
  const price = plan.currency === "INR"
    ? (plan.priceMinor / 100).toLocaleString("en-IN")
    : (plan.priceMinor / 100).toFixed(2)

  const validUntilStr = plan.validUntilDate
    ? new Date(plan.validUntilDate).toLocaleDateString("en-IN", { month: "long", year: "numeric" })
    : null

  return (
    <div
      className="border rounded p-6"
      style={{ borderColor: "#E8C547", background: "#111114" }}
    >
      <div className="flex items-baseline justify-between mb-4">
        <h2
          className="text-xl font-medium text-white"
          style={{ fontFamily: "'Inter', sans-serif" }}
        >
          {plan.displayName}
        </h2>
        <div className="text-right">
          <div
            className="text-3xl font-light text-white"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            {symbol}{price}
          </div>
          <div
            className="text-[10px] tracking-[0.15em] text-[#7A7A7A] uppercase"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            one-time
          </div>
        </div>
      </div>

      <ul className="space-y-2.5 mb-6" style={{ fontFamily: "'Inter', sans-serif" }}>
        <Feature
          icon={<Mic className="w-4 h-4" style={{ color: "#E8C547" }} />}
          text={plan.voiceMinutes > 0 ? `${plan.voiceMinutes} voice exam minutes` : "Voice exam practice"}
        />
        <Feature
          icon={<MessageSquare className="w-4 h-4" style={{ color: "#E8C547" }} />}
          text={
            plan.chatMessages === -1
              ? "Unlimited chat with your AI tutor"
              : plan.chatMessages > 0
              ? `${plan.chatMessages} tutor chat messages`
              : "Chat with AI tutor"
          }
        />
        <Feature
          icon={<ShieldCheck className="w-4 h-4" style={{ color: "#E8C547" }} />}
          text="Full-paper mock exams, section-tested"
        />
        {validUntilStr && (
          <Feature
            icon={<Calendar className="w-4 h-4" style={{ color: "#E8C547" }} />}
            text={`Valid until ${validUntilStr}`}
          />
        )}
      </ul>

      <button
        onClick={onBuy}
        disabled={busy}
        className="w-full flex items-center justify-center gap-2 py-3 px-6 disabled:opacity-50"
        style={{
          fontFamily: "'Inter', sans-serif",
          fontSize: 14, fontWeight: 600, letterSpacing: "0.05em",
          background: "#E8C547", color: "#0A0A0A", borderRadius: 4,
        }}
      >
        {busy ? (
          <>
            <Loader2 className="w-4 h-4 animate-spin" />
            OPENING CHECKOUT…
          </>
        ) : (
          `BUY · ${symbol}${price}`
        )}
      </button>
    </div>
  )
}

function Feature({ icon, text }: { icon: React.ReactNode; text: string }) {
  return (
    <li className="flex items-center gap-3 text-sm text-[#BFBFBF]">
      {icon}
      <span>{text}</span>
    </li>
  )
}
