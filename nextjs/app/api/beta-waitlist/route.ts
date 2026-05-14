import { db } from "@/lib/prisma"
import { Prisma } from "@/app/generated/prisma"
import { NextRequest, NextResponse } from "next/server"

// In-memory rate limit: max 5 requests per IP per 15 minutes
const rateLimit = new Map<string, number[]>()
const WINDOW_MS = 15 * 60 * 1000
const MAX_REQUESTS = 5

function isRateLimited(ip: string): boolean {
  const now = Date.now()
  const timestamps = (rateLimit.get(ip) || []).filter((t) => now - t < WINDOW_MS)
  if (timestamps.length >= MAX_REQUESTS) return true
  timestamps.push(now)
  rateLimit.set(ip, timestamps)
  return false
}

export async function POST(request: NextRequest) {
  const ip = request.headers.get("x-forwarded-for")?.split(",")[0]?.trim() || "unknown"
  if (isRateLimited(ip)) {
    return NextResponse.json({ error: "Too many requests. Please try again later." }, { status: 429 })
  }
  const body = await request.json()
  const { email, source } = body

  if (!email || typeof email !== "string") {
    return NextResponse.json({ error: "Email is required." }, { status: 400 })
  }

  const emailRegex = /^[^\s@]+@[^\s@]+\.[^\s@]+$/
  if (!emailRegex.test(email)) {
    return NextResponse.json({ error: "Invalid email format." }, { status: 400 })
  }

  try {
    await db.betaWaitlist.create({
      data: {
        email: email.toLowerCase().trim(),
        source: source || "clat",
      },
    })
  } catch (error) {
    if (error instanceof Prisma.PrismaClientKnownRequestError && error.code === "P2002") {
      return NextResponse.json({ error: "You're already on the list!" }, { status: 409 })
    }
    console.error("beta_waitlist insert error:", error)
    return NextResponse.json({ error: "Something went wrong. Please try again." }, { status: 500 })
  }

  return NextResponse.json({ success: true })
}
