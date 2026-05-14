"use server"

import { createClient } from "@/lib/supabase/server"
import { db } from "@/lib/prisma"

const API_URL = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000"

async function getAuthToken() {
    const supabase = await createClient()
    const { data: { session } } = await supabase.auth.getSession()
    return session?.access_token
}

async function fetchMasteryApi(path: string) {
    const token = await getAuthToken()
    if (!token) return { error: "Not authenticated" }

    const res = await fetch(`${API_URL}${path}`, {
        headers: { "Authorization": `Bearer ${token}` },
        cache: "no-store",
    })
    return res.json()
}

export async function getMasteryOverview(docId: string) {
    return fetchMasteryApi(`/mastery/overview?doc_id=${docId}`)
}

export async function getMasteryConcepts(docId: string) {
    return fetchMasteryApi(`/mastery/concepts/${docId}`)
}

export async function getMasterySuggestions(docId: string) {
    return fetchMasteryApi(`/mastery/suggestions?doc_id=${docId}`)
}

export async function getMasteryMentalMap(docId: string) {
    return fetchMasteryApi(`/mastery/mental-map/${docId}`)
}

export async function getMasteryHistory(docId: string) {
    return fetchMasteryApi(`/mastery/history?doc_id=${docId}`)
}

export async function getUserDocuments() {
    const supabase = await createClient()
    const { data: { user } } = await supabase.auth.getUser()
    if (!user) return []

    const docs = await db.document.findMany({
        where: { userId: user.id, status: "READY" },
        orderBy: { createdAt: "desc" },
        select: { id: true, title: true, fileName: true, createdAt: true },
    })

    return docs
}
