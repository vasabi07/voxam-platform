import Link from "next/link"
import { Metadata } from "next"
import { ArrowLeft, Linkedin } from "lucide-react"

export const metadata: Metadata = {
  title: "About - VOXAM",
  description: "Meet the team behind VOXAM. We're building AI-powered voice examinations that test understanding, not memory.",
  alternates: {
    canonical: "/about",
  },
  openGraph: {
    title: "About - VOXAM",
    description: "Meet the team behind VOXAM. We're building AI-powered voice examinations that test understanding, not memory.",
  },
  twitter: {
    card: "summary",
    title: "About - VOXAM",
    description: "Meet the team behind VOXAM. We're building AI-powered voice examinations that test understanding, not memory.",
  },
}

const team = [
  {
    name: "Vasanthan Arutselvan",
    role: "Founder & Engineer",
    bio: "Ex-Cognizant. Built VOXAM from scratch, the AI engine, voice pipeline, and everything in between.",
    linkedin: "https://linkedin.com/in/vasanthan-arutselvan",
  },
  {
    name: "Agilan R V",
    role: "CLAT Content Advisor",
    bio: "Advocate at the High Court of Madras. Guides CLAT content accuracy, question quality, and legal reasoning coverage.",
    linkedin: "https://www.linkedin.com/in/agilan-r-v-630482221/",
  },
]

export default function AboutPage() {
  return (
    <div className="min-h-screen bg-background text-foreground">
      <div className="container mx-auto px-6 py-16 max-w-3xl">
        <Link
          href="/"
          className="inline-flex items-center gap-1.5 text-sm text-muted-foreground hover:text-foreground transition-colors mb-12"
        >
          <ArrowLeft className="h-4 w-4" />
          Back to home
        </Link>

        <h1
          className="text-4xl md:text-5xl font-bold tracking-tight mb-6"
          style={{ fontFamily: "'Clash Display', sans-serif" }}
        >
          About VOXAM
        </h1>

        <p className="text-lg text-muted-foreground leading-relaxed mb-16">
          VOXAM is an AI examiner that listens to you explain concepts in your own words, remembers what you struggle with across sessions, and tells you exactly where your understanding breaks down. We&apos;re building a future where every Indian student has access to personalized, adaptive assessment, not just another mock test.
        </p>

        <section className="mb-16">
          <h2 className="text-sm uppercase tracking-widest text-muted-foreground mb-8">Team</h2>
          <div className="space-y-10">
            {team.map((person) => (
              <div key={person.name} className="flex flex-col gap-2">
                <div className="flex items-center gap-3">
                  <h3 className="text-xl font-semibold">{person.name}</h3>
                  {person.linkedin !== "#" && (
                    <a
                      href={person.linkedin}
                      target="_blank"
                      rel="noopener noreferrer"
                      className="text-muted-foreground hover:text-foreground transition-colors"
                      aria-label={`${person.name} LinkedIn`}
                    >
                      <Linkedin className="h-4 w-4" />
                    </a>
                  )}
                </div>
                <p className="text-sm font-medium text-muted-foreground">{person.role}</p>
                <p className="text-muted-foreground leading-relaxed">{person.bio}</p>
              </div>
            ))}
          </div>
        </section>

        <section className="mb-16">
          <h2 className="text-sm uppercase tracking-widest text-muted-foreground mb-8">Company</h2>
          <div className="space-y-4 text-muted-foreground leading-relaxed">
            <p>
              VOXAM is a product company based in Chennai, India. We build AI-powered examination systems that help students prepare for competitive exams through voice-based assessment.
            </p>
            <p>
              Our first product focuses on CLAT (Common Law Admission Test) preparation, where understanding legal reasoning matters more than rote memorization.
            </p>
          </div>
          <div className="mt-6 flex items-center gap-4">
            <a
              href="https://linkedin.com/company/112977244"
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-2 text-sm text-muted-foreground hover:text-foreground transition-colors"
            >
              <Linkedin className="h-4 w-4" />
              VOXAM on LinkedIn
            </a>
            <a
              href="mailto:vasanthan@voxam.in"
              className="text-sm text-muted-foreground hover:text-foreground transition-colors"
            >
              vasanthan@voxam.in
            </a>
          </div>
        </section>
      </div>
    </div>
  )
}
