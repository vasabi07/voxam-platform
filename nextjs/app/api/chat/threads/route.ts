import { createClient } from "@/lib/supabase/server"
import { NextRequest, NextResponse } from "next/server"

const PYTHON_API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"

export async function GET(_req: NextRequest) {
  const supabase = await createClient()
  const { data: { session } } = await supabase.auth.getSession()

  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 })
  }

  try {
    const res = await fetch(`${PYTHON_API}/chat/threads`, {
      headers: { Authorization: `Bearer ${session.access_token}` },
    })
    const data = await res.json()
    return NextResponse.json(data, { status: res.status })
  } catch (e) {
    console.error("Failed to list threads:", e)
    return NextResponse.json({ threads: [], error: "Failed to list threads" }, { status: 500 })
  }
}

export async function POST(req: NextRequest) {
  const supabase = await createClient()
  const { data: { session } } = await supabase.auth.getSession()

  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 })
  }

  try {
    const body = await req.json().catch(() => ({}))
    const res = await fetch(`${PYTHON_API}/chat/threads`, {
      method: "POST",
      headers: {
        Authorization: `Bearer ${session.access_token}`,
        "Content-Type": "application/json",
      },
      body: JSON.stringify(body),
    })
    const data = await res.json()
    return NextResponse.json(data, { status: res.status })
  } catch (e) {
    console.error("Failed to create thread:", e)
    return NextResponse.json({ error: "Failed to create thread" }, { status: 500 })
  }
}
