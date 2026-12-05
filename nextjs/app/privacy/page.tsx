import Link from "next/link"
import type { Metadata } from "next"
import { ArrowLeft } from "lucide-react"

export const metadata: Metadata = {
  title: "Privacy - VOXAM",
  description: "What the VOXAM demo stores and which services process it.",
  alternates: { canonical: "/privacy" },
}

export default function PrivacyPage() {
  return (
    <div className="min-h-screen bg-background text-foreground">
      <div className="container mx-auto px-6 py-16 max-w-2xl">
        <Link href="/" className="inline-flex items-center text-sm text-muted-foreground hover:text-foreground mb-8">
          <ArrowLeft className="mr-2 h-4 w-4" />
          Back to home
        </Link>
        <h1 className="text-3xl font-medium tracking-tight mb-2">Privacy notes</h1>
        <p className="text-sm text-muted-foreground mb-8">
          Plain-language notes, not legal advice. Last updated 28 November 2026.
        </p>

        <div className="space-y-6 text-sm leading-relaxed">
          <section>
            <h2 className="text-lg font-semibold mb-1">What is stored</h2>
            <ul className="list-disc pl-5 space-y-1">
              <li>Your email address and display name, from sign-up or Google sign-in.</li>
              <li>The documents you upload and the text, headings and concepts extracted from them.</li>
              <li>Your chat conversations, exam sessions, scores and feedback reports, including the transcript of what you said in voice exams.</li>
              <li>Usage counters (voice minutes, document pages, chat messages).</li>
              <li>Session cookies that keep you signed in, and a cookie that remembers your region.</li>
            </ul>
          </section>
          <section>
            <h2 className="text-lg font-semibold mb-1">Who processes it</h2>
            <p>
              The app uses third-party services to work: Supabase (accounts and database), Neo4j
              (knowledge graph), Cloudflare R2 (file storage), LiveKit and Deepgram (live voice and
              speech-to-text), Google Cloud text-to-speech, Mistral (reading uploaded documents), OpenAI
              and other language-model providers (answers, questions and feedback), and Resend (email).
              Parts of your documents and conversations are sent to these services to produce results.
            </p>
          </section>
          <section>
            <h2 className="text-lg font-semibold mb-1">Keeping and deleting data</h2>
            <p>
              This is a demo with no fixed retention schedule. To have your account and data removed,
              email <a className="underline" href="mailto:vasanthan@voxam.in">vasanthan@voxam.in</a>.
              Please do not upload confidential or sensitive material.
            </p>
          </section>
          <section>
            <h2 className="text-lg font-semibold mb-1">No selling, no ads</h2>
            <p>Your data is not sold and is not used for advertising.</p>
          </section>
          <p className="text-muted-foreground">
            See also the <Link className="underline" href="/terms">terms of use</Link>.
          </p>
        </div>
      </div>
    </div>
  )
}
