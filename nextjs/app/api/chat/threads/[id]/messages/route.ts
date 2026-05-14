import { createClient } from "@/lib/supabase/server"
import { NextRequest, NextResponse } from "next/server"

const PYTHON_API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"

export async function GET(
  _req: NextRequest,
  ctx: { params: Promise<{ id: string }> }
) {
  const supabase = await createClient()
  const { data: { session } } = await supabase.auth.getSession()

  if (!session) {
    return NextResponse.json({ error: "Unauthorized" }, { status: 401 })
  }

  const { id } = await ctx.params
  try {
    const res = await fetch(
      `${PYTHON_API}/chat/threads/${encodeURIComponent(id)}/messages`,
      { headers: { Authorization: `Bearer ${session.access_token}` } }
    )
    const data = await res.json()
    return NextResponse.json(data, { status: res.status })
  } catch (e) {
    console.error("Failed to fetch thread messages:", e)
    return NextResponse.json(
      { messages: [], error: "Failed to fetch messages" },
      { status: 500 }
    )
  }
}
