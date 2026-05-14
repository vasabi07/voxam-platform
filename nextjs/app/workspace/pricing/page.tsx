"use client"

import { useState, useEffect } from "react"
import { useRouter } from "next/navigation"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { Button } from "@/components/ui/button"
import { Badge } from "@/components/ui/badge"
import { Separator } from "@/components/ui/separator"
import {
    Zap,
    BookOpen,
    MessageSquare,
    Clock,
    FileText,
    Check,
    Loader2,
    ArrowLeft,
    Sparkles,
    Crown,
    Rocket,
    type LucideIcon,
} from "lucide-react"
import { toast } from "sonner"
import { useCredits } from "@/hooks/useCredits"
import { createClient } from "@/lib/supabase/client"
import { getWorkspacePlans } from "./actions"
import type { Plan } from "@/app/generated/prisma"

type Region = "india" | "global"

// UI metadata keyed by plan.code. The DB owns price/quota; this owns chrome.
const PLAN_UI: Record<string, { description: string; icon: LucideIcon; popular: boolean }> = {
    starter: { description: "Perfect for getting started", icon: Zap, popular: false },
    standard: { description: "Great for regular studying", icon: Rocket, popular: true },
    achiever: { description: "For serious exam preparation", icon: Crown, popular: false },
    topup: { description: "Add more voice minutes", icon: Clock, popular: false },
}

const DEFAULT_UI = { description: "", icon: BookOpen, popular: false }

function currencySymbol(currency: string): string {
    return currency === "INR" ? "₹" : currency === "USD" ? "$" : currency
}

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
    prefill?: {
        email?: string
        name?: string
    }
    theme?: {
        color?: string
    }
    modal?: {
        ondismiss?: () => void
    }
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

export default function PricingPage() {
    const router = useRouter()
    const { credits, loading: creditsLoading, refetch: refetchCredits } = useCredits(0) // No auto-refresh
    const [region, setRegion] = useState<Region>("india")
    const [plans, setPlans] = useState<Plan[]>([])
    const [plansLoading, setPlansLoading] = useState(true)
    const [processingPlan, setProcessingPlan] = useState<string | null>(null)
    const [userEmail, setUserEmail] = useState<string>("")

    // Load Razorpay script
    useEffect(() => {
        const script = document.createElement("script")
        script.src = "https://checkout.razorpay.com/v1/checkout.js"
        script.async = true
        document.body.appendChild(script)
        return () => {
            document.body.removeChild(script)
        }
    }, [])

    // Get user email and region
    useEffect(() => {
        async function getUserData() {
            const supabase = createClient()
            const { data: { user } } = await supabase.auth.getUser()
            if (user?.email) {
                setUserEmail(user.email)
            }
            // Check cookie for region (set by geo-detection middleware)
            const regionCookie = document.cookie
                .split("; ")
                .find(row => row.startsWith("region="))
                ?.split("=")[1]
            if (regionCookie === "global" || regionCookie === "india") {
                setRegion(regionCookie)
            }
        }
        getUserData()
    }, [])

    // Load plans from DB whenever region changes
    useEffect(() => {
        let cancelled = false
        setPlansLoading(true)
        getWorkspacePlans(region).then(rows => {
            if (cancelled) return
            // Filter to region-matching plans (universal trial drops out — not for sale)
            const purchaseable = rows.filter(p => p.region === region && p.priceMinor > 0)
            setPlans(purchaseable)
            setPlansLoading(false)
        }).catch(err => {
            if (cancelled) return
            console.error("Failed to load plans:", err)
            setPlansLoading(false)
        })
        return () => { cancelled = true }
    }, [region])

    const handlePurchase = async (planCode: string) => {
        setProcessingPlan(planCode)

        try {
            const response = await fetch("/api/payment/create-order", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({ product: "WORKSPACE", planCode }),
            })

            const data = await response.json()

            if (!data.success) {
                throw new Error(data.error || "Failed to create order")
            }

            // Open Razorpay checkout
            const options: RazorpayOptions = {
                key: data.keyId,
                amount: data.amount,
                currency: data.currency,
                name: "VOXAM",
                description: data.planName,
                order_id: data.orderId,
                handler: async function (response: RazorpayResponse) {
                    // Payment successful - webhook will credit the account
                    toast.success("Payment successful! Credits will be added shortly.", {
                        description: `Order ID: ${response.razorpay_order_id}`,
                    })

                    // Refetch credits after a delay (webhook processing)
                    setTimeout(() => {
                        refetchCredits()
                    }, 3000)

                    setProcessingPlan(null)
                },
                prefill: {
                    email: userEmail,
                },
                theme: {
                    color: "#0066FF",
                },
                modal: {
                    ondismiss: function () {
                        setProcessingPlan(null)
                    },
                },
            }

            const rzp = new window.Razorpay(options)
            rzp.open()
        } catch (error) {
            console.error("Purchase error:", error)
            toast.error("Failed to initiate payment", {
                description: error instanceof Error ? error.message : "Please try again",
            })
            setProcessingPlan(null)
        }
    }


    return (
        <div className="min-h-screen bg-gradient-to-b from-background to-muted/30 p-4 md:p-8">
            <div className="max-w-6xl mx-auto space-y-8">
                {/* Header */}
                <div className="flex items-center gap-4">
                    <Button variant="ghost" size="icon" onClick={() => router.back()}>
                        <ArrowLeft className="h-5 w-5" />
                    </Button>
                    <div>
                        <h1 className="text-3xl font-bold">Add Credits</h1>
                        <p className="text-muted-foreground">Choose a plan to continue your learning journey</p>
                    </div>
                </div>

                {/* Current Balance */}
                <Card className="border-2 border-primary/20 bg-gradient-to-r from-blue-50 to-violet-50">
                    <CardHeader className="pb-2">
                        <CardTitle className="flex items-center gap-2 text-lg">
                            <Sparkles className="h-5 w-5 text-primary" />
                            Your Current Balance
                        </CardTitle>
                    </CardHeader>
                    <CardContent>
                        {creditsLoading ? (
                            <div className="flex items-center gap-2 text-muted-foreground">
                                <Loader2 className="h-4 w-4 animate-spin" />
                                Loading...
                            </div>
                        ) : credits ? (
                            <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                                {/* Voice Minutes */}
                                <div className="flex items-center gap-3 p-3 rounded-lg bg-white/50">
                                    <Clock className="h-5 w-5 text-primary" />
                                    <div>
                                        <p className="text-xs text-muted-foreground">Voice Minutes</p>
                                        <p className="text-lg font-bold">{credits.voiceMinutes.remaining} <span className="text-sm font-normal">mins</span></p>
                                    </div>
                                </div>

                                {/* Pages */}
                                <div className="flex items-center gap-3 p-3 rounded-lg bg-white/50">
                                    <FileText className="h-5 w-5 text-blue-500" />
                                    <div>
                                        <p className="text-xs text-muted-foreground">Document Pages</p>
                                        <p className="text-lg font-bold">{credits.pages.remaining} <span className="text-sm font-normal">pages</span></p>
                                    </div>
                                </div>

                                {/* Chat Messages */}
                                <div className="flex items-center gap-3 p-3 rounded-lg bg-white/50">
                                    <MessageSquare className="h-5 w-5 text-green-500" />
                                    <div>
                                        <p className="text-xs text-muted-foreground">Chat</p>
                                        <p className="text-lg font-bold">{credits.chatMessages.remaining >= 999999 ? "Unlimited" : credits.chatMessages.remaining}</p>
                                    </div>
                                </div>
                            </div>
                        ) : (
                            <p className="text-muted-foreground">Unable to load balance</p>
                        )}
                    </CardContent>
                </Card>

                {/* Region Toggle */}
                <div className="flex items-center justify-center gap-2">
                    <span className={`text-sm ${region === "india" ? "font-medium" : "text-muted-foreground"}`}>
                        India (INR)
                    </span>
                    <button
                        onClick={() => setRegion(r => r === "india" ? "global" : "india")}
                        className={`relative inline-flex h-6 w-11 items-center rounded-full transition-colors ${
                            region === "global" ? "bg-primary" : "bg-muted"
                        }`}
                    >
                        <span
                            className={`inline-block h-4 w-4 transform rounded-full bg-white transition-transform ${
                                region === "global" ? "translate-x-6" : "translate-x-1"
                            }`}
                        />
                    </button>
                    <span className={`text-sm ${region === "global" ? "font-medium" : "text-muted-foreground"}`}>
                        Global (USD)
                    </span>
                </div>

                {/* Pricing Cards */}
                {plansLoading ? (
                    <div className="flex justify-center py-12">
                        <Loader2 className="h-8 w-8 animate-spin text-muted-foreground" />
                    </div>
                ) : (
                    <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-4">
                        {plans.map((plan) => {
                            const ui = PLAN_UI[plan.code] ?? DEFAULT_UI
                            const Icon = ui.icon
                            const isProcessing = processingPlan === plan.code
                            const displayPrice = plan.currency === "INR"
                                ? (plan.priceMinor / 100).toFixed(0)
                                : (plan.priceMinor / 100).toFixed(2)

                            return (
                                <Card
                                    key={plan.id}
                                    className={`relative overflow-hidden transition-all hover:shadow-lg ${
                                        ui.popular ? "border-2 border-primary shadow-md" : ""
                                    }`}
                                >
                                    {ui.popular && (
                                        <div className="absolute top-0 right-0">
                                            <Badge className="rounded-none rounded-bl-lg bg-primary">
                                                Most Popular
                                            </Badge>
                                        </div>
                                    )}

                                    <CardHeader className="pb-2">
                                        <div className="flex items-center gap-2">
                                            <div className={`p-2 rounded-lg ${ui.popular ? "bg-primary/10 text-primary" : "bg-muted"}`}>
                                                <Icon className="h-5 w-5" />
                                            </div>
                                            <CardTitle className="text-lg">{plan.displayName}</CardTitle>
                                        </div>
                                        {ui.description && <CardDescription>{ui.description}</CardDescription>}
                                    </CardHeader>

                                    <CardContent className="space-y-4">
                                        {/* Price */}
                                        <div className="flex items-baseline gap-1">
                                            <span className="text-3xl font-bold">
                                                {currencySymbol(plan.currency)}{displayPrice}
                                            </span>
                                            <span className="text-muted-foreground text-sm">
                                                {plan.currency}
                                            </span>
                                        </div>

                                        <Separator />

                                        {/* Features */}
                                        <ul className="space-y-2">
                                            <li className="flex items-center gap-2 text-sm">
                                                <Check className="h-4 w-4 text-green-500 shrink-0" />
                                                <span><strong>{plan.voiceMinutes}</strong> voice minutes</span>
                                            </li>
                                            {plan.pages > 0 && (
                                                <li className="flex items-center gap-2 text-sm">
                                                    <Check className="h-4 w-4 text-green-500 shrink-0" />
                                                    <span><strong>{plan.pages}</strong> document pages</span>
                                                </li>
                                            )}
                                            {plan.chatMessages > 0 && (
                                                <li className="flex items-center gap-2 text-sm">
                                                    <Check className="h-4 w-4 text-green-500 shrink-0" />
                                                    <span><strong>{plan.chatMessages.toLocaleString()}</strong> chat messages</span>
                                                </li>
                                            )}
                                            <li className="flex items-center gap-2 text-sm">
                                                <Check className="h-4 w-4 text-green-500 shrink-0" />
                                                <span>AI feedback reports</span>
                                            </li>
                                        </ul>

                                        <Button
                                            className="w-full"
                                            variant={ui.popular ? "default" : "outline"}
                                            disabled={isProcessing || !!processingPlan}
                                            onClick={() => handlePurchase(plan.code)}
                                        >
                                            {isProcessing ? (
                                                <>
                                                    <Loader2 className="h-4 w-4 mr-2 animate-spin" />
                                                    Processing...
                                                </>
                                            ) : (
                                                <>
                                                    <BookOpen className="h-4 w-4 mr-2" />
                                                    Get {plan.displayName}
                                                </>
                                            )}
                                        </Button>
                                    </CardContent>
                                </Card>
                            )
                        })}
                    </div>
                )}

                {/* FAQ / Info */}
                <Card className="mt-8">
                    <CardHeader>
                        <CardTitle className="text-lg">How it works</CardTitle>
                    </CardHeader>
                    <CardContent className="space-y-3 text-sm text-muted-foreground">
                        <p>
                            <strong className="text-foreground">Voice Minutes:</strong> Used for AI-powered voice exams and learning sessions.
                            Each minute of conversation with the AI tutor deducts from your balance.
                        </p>
                        <p>
                            <strong className="text-foreground">Document Pages:</strong> Upload study materials for AI processing.
                            Each page of your PDFs or documents counts toward this limit.
                        </p>
                        <p>
                            <strong className="text-foreground">Chat Messages:</strong> Paid plans include unlimited text-based chat with your documents.
                        </p>
                        <p className="text-xs pt-2 border-t">
                            Credits never expire. Secure payments powered by Razorpay.
                        </p>
                    </CardContent>
                </Card>
            </div>
        </div>
    )
}
