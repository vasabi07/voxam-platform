"use client"

import Link from 'next/link'
import Image from 'next/image'
import { motion } from 'motion/react'
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Scale,
  ArrowRight,
  Check,
  Sparkles,
  BarChart3,
  Lightbulb,
} from "lucide-react"

function FloatingOrb({ delay = 0, size = 300, color = "amber" }: { delay?: number; size?: number; color?: string }) {
  const colorMap: Record<string, string> = {
    primary: "bg-primary/20",
    accent: "bg-accent/20",
    amber: "bg-amber-500/20"
  }

  return (
    <motion.div
      className={`absolute rounded-full blur-3xl ${colorMap[color]}`}
      style={{ width: size, height: size }}
      animate={{
        y: [-20, 20, -20],
        x: [-10, 10, -10],
        scale: [1, 1.1, 1]
      }}
      transition={{
        duration: 8,
        delay,
        repeat: Infinity,
        ease: "easeInOut"
      }}
    />
  )
}

export default function CLATPage() {
  return (
    <div className="min-h-screen bg-background text-foreground overflow-x-hidden">
      <div className="noise-overlay" />

      {/* Header */}
      <header className="fixed top-0 z-50 w-full">
        <div className="absolute inset-0 bg-background/60 backdrop-blur-xl border-b border-border/40" />
        <div className="relative container mx-auto flex h-20 items-center justify-between px-6">
          <Link href="/" className="flex items-center gap-2 group">
            <Image
              src="/logo-full.png"
              alt="VOXAM"
              width={180}
              height={50}
              className="h-14 w-auto"
              priority
            />
          </Link>

          <div className="flex items-center gap-4">
            <Link href="/login">
              <Button className="rounded-full px-6 h-11 font-medium bg-amber-500 hover:bg-amber-600 text-white">
                Start CLAT Prep
                <ArrowRight className="ml-2 h-4 w-4" />
              </Button>
            </Link>
          </div>
        </div>
      </header>

      <main>
        {/* Hero Section */}
        <section className="relative min-h-[80vh] flex items-center justify-center overflow-hidden pt-20">
          <div className="absolute inset-0">
            <div className="absolute inset-0 bg-gradient-to-b from-amber-500/10 via-transparent to-transparent" />
            <FloatingOrb delay={0} size={500} color="amber" />
            <div className="absolute top-1/3 right-1/4">
              <FloatingOrb delay={2} size={350} color="amber" />
            </div>
            <div className="absolute bottom-1/4 left-1/4">
              <FloatingOrb delay={4} size={250} color="primary" />
            </div>
          </div>

          <div className="relative container mx-auto px-6 text-center py-20">
            <motion.div
              initial={{ opacity: 0, y: 30 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.2 }}
            >
              <span className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-amber-500/10 border border-amber-500/20 text-sm font-medium text-amber-500 mb-6">
                <Scale className="h-4 w-4" />
                CLAT Prep by VOXAM
              </span>
            </motion.div>

            <motion.h1
              className="text-5xl sm:text-6xl md:text-7xl font-bold tracking-tight leading-[1.1] mb-8"
              initial={{ opacity: 0, y: 30 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.4 }}
            >
              Crack CLAT.
              <br />
              <span className="text-amber-500">No Notes Needed.</span>
            </motion.h1>

            <motion.p
              className="max-w-2xl mx-auto text-xl md:text-2xl text-foreground/90 font-medium mb-4"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.6 }}
            >
              We&apos;ve built the knowledge base. You just practice.
            </motion.p>

            <motion.p
              className="max-w-2xl mx-auto text-lg text-muted-foreground leading-relaxed mb-10"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.7 }}
            >
              Start your CLAT prep instantly — no uploads, no setup, just voice-based
              practice with an AI examiner that challenges your reasoning.
            </motion.p>

            <motion.div
              className="flex flex-col sm:flex-row items-center justify-center gap-4"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.8 }}
            >
              <Link href="/login">
                <Button size="lg" className="h-14 rounded-full px-8 text-base font-medium bg-amber-500 hover:bg-amber-600 text-white">
                  Start CLAT Practice Now
                  <ArrowRight className="ml-2 h-5 w-5" />
                </Button>
              </Link>
            </motion.div>
          </div>
        </section>

        {/* Why Voice for Law */}
        <section className="py-24 relative">
          <div className="container mx-auto px-6">
            <motion.div
              className="max-w-4xl mx-auto"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <Card className="border-amber-500/20 bg-gradient-to-br from-amber-500/5 to-transparent backdrop-blur-sm overflow-hidden">
                <CardContent className="p-8 md:p-12">
                  <div className="flex flex-col md:flex-row items-start gap-6">
                    <div className="w-16 h-16 rounded-2xl bg-amber-500/20 flex items-center justify-center flex-shrink-0">
                      <Scale className="h-8 w-8 text-amber-500" />
                    </div>
                    <div>
                      <h2 className="text-3xl font-bold mb-4">Why Voice Testing for Law?</h2>
                      <p className="text-lg text-muted-foreground leading-relaxed mb-6">
                        Law is verbal. Lawyers argue, negotiate, and cross-examine — all through speech.
                        CLAT tests reasoning, not recall. Voice exams force you to articulate your thinking,
                        building skills you&apos;ll need for moot courts, interviews, and real legal practice.
                      </p>
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                        {[
                          { label: "Argue", desc: "Present legal arguments out loud" },
                          { label: "Reason", desc: "Explain your chain of logic" },
                          { label: "Defend", desc: "Face follow-up challenges" },
                        ].map((item, i) => (
                          <div key={i} className="p-4 rounded-xl bg-amber-500/10 border border-amber-500/10">
                            <div className="font-semibold text-amber-500 mb-1">{item.label}</div>
                            <div className="text-sm text-muted-foreground">{item.desc}</div>
                          </div>
                        ))}
                      </div>
                    </div>
                  </div>
                </CardContent>
              </Card>
            </motion.div>
          </div>
        </section>

        {/* 5 CLAT Sections Grid */}
        <section className="py-24 relative bg-secondary/30">
          <div className="container mx-auto px-6">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-amber-500 font-medium mb-4 block">Complete Coverage</span>
              <h2 className="text-4xl md:text-5xl font-bold tracking-tight mb-6">
                All 5 CLAT Sections Covered
              </h2>
              <p className="max-w-2xl mx-auto text-lg text-muted-foreground">
                Practice every section with AI-generated questions and real-time voice examination.
              </p>
            </motion.div>

            <div className="grid grid-cols-1 md:grid-cols-3 lg:grid-cols-5 gap-4 max-w-5xl mx-auto">
              {[
                { name: "English Language", marks: "22-26", desc: "Comprehension passages, inference questions", highlight: false },
                { name: "Current Affairs & GK", marks: "28-32", desc: "Last 12 months news, static GK", highlight: false },
                { name: "Legal Reasoning", marks: "28-32", desc: "Fact patterns, legal principles, case application", highlight: true },
                { name: "Logical Reasoning", marks: "22-26", desc: "Arguments, assumptions, conclusions", highlight: false },
                { name: "Quantitative", marks: "10-14", desc: "Basic math, data interpretation", highlight: false },
              ].map((section, index) => (
                <motion.div
                  key={section.name}
                  initial={{ opacity: 0, y: 20 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true }}
                  transition={{ duration: 0.4, delay: index * 0.1 }}
                >
                  <Card className={`text-center h-full transition-all duration-300 ${
                    section.highlight
                      ? 'border-amber-500 bg-amber-500/10 shadow-lg shadow-amber-500/10'
                      : 'border-border/50 bg-card/50 hover:border-amber-500/30'
                  }`}>
                    <CardContent className="p-5">
                      <div className={`text-sm font-medium mb-2 ${section.highlight ? 'text-amber-500' : 'text-muted-foreground'}`}>
                        {section.marks} marks
                      </div>
                      <div className={`font-semibold mb-2 ${section.highlight ? 'text-amber-500' : ''}`}>
                        {section.name}
                      </div>
                      <p className="text-xs text-muted-foreground">{section.desc}</p>
                      {section.highlight && (
                        <div className="text-xs text-amber-500/80 mt-2 font-medium">Most Critical</div>
                      )}
                    </CardContent>
                  </Card>
                </motion.div>
              ))}
            </div>
          </div>
        </section>

        {/* Sample Interactions */}
        <section className="py-24 relative overflow-hidden">
          <div className="absolute -top-48 -left-48">
            <FloatingOrb size={300} color="amber" delay={1} />
          </div>

          <div className="container mx-auto px-6 relative">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-amber-500 font-medium mb-4 block">See It In Action</span>
              <h2 className="text-4xl md:text-5xl font-bold tracking-tight mb-6">
                Sample Practice Sessions
              </h2>
              <p className="max-w-2xl mx-auto text-lg text-muted-foreground">
                Here&apos;s what a voice exam session looks like. The AI doesn&apos;t just ask — it challenges.
              </p>
            </motion.div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 max-w-6xl mx-auto">
              {/* Legal Reasoning Scenario */}
              <motion.div
                initial={{ opacity: 0, x: -30 }}
                whileInView={{ opacity: 1, x: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.6 }}
              >
                <Card className="border-amber-500/20 bg-card/80 backdrop-blur-sm h-full">
                  <CardHeader>
                    <div className="flex items-center gap-3 mb-2">
                      <div className="w-10 h-10 rounded-xl bg-amber-500/20 flex items-center justify-center">
                        <Scale className="h-5 w-5 text-amber-500" />
                      </div>
                      <CardTitle className="text-lg">Legal Reasoning</CardTitle>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <div className="p-4 rounded-xl bg-amber-500/5 border border-amber-500/10">
                      <div className="text-xs font-medium text-amber-500 mb-2">AI EXAMINER</div>
                      <p className="text-sm text-muted-foreground">
                        &quot;A shopkeeper put up a sign saying &apos;Imported chocolates - Rs 500&apos;. A customer picks up
                        a box and brings it to the counter. The shopkeeper says the price is actually Rs 800.
                        Is the shopkeeper bound by the displayed price? What&apos;s the legal principle here?&quot;
                      </p>
                    </div>
                    <div className="p-4 rounded-xl bg-secondary/50">
                      <div className="text-xs font-medium text-emerald-500 mb-2">STUDENT</div>
                      <p className="text-sm text-muted-foreground">
                        &quot;The shopkeeper is not bound because the display is an invitation to treat, not an offer.&quot;
                      </p>
                    </div>
                    <div className="p-4 rounded-xl bg-amber-500/5 border border-amber-500/10">
                      <div className="text-xs font-medium text-amber-500 mb-2">AI FOLLOW-UP</div>
                      <p className="text-sm text-muted-foreground">
                        &quot;Good. You&apos;ve identified the principle correctly. But can you explain WHY a price display
                        is an invitation to treat and not an offer? What case established this?&quot;
                      </p>
                    </div>
                  </CardContent>
                </Card>
              </motion.div>

              {/* Logical Reasoning Scenario */}
              <motion.div
                initial={{ opacity: 0, x: 30 }}
                whileInView={{ opacity: 1, x: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.6 }}
              >
                <Card className="border-amber-500/20 bg-card/80 backdrop-blur-sm h-full">
                  <CardHeader>
                    <div className="flex items-center gap-3 mb-2">
                      <div className="w-10 h-10 rounded-xl bg-amber-500/20 flex items-center justify-center">
                        <Lightbulb className="h-5 w-5 text-amber-500" />
                      </div>
                      <CardTitle className="text-lg">Logical Reasoning</CardTitle>
                    </div>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    <div className="p-4 rounded-xl bg-amber-500/5 border border-amber-500/10">
                      <div className="text-xs font-medium text-amber-500 mb-2">AI EXAMINER</div>
                      <p className="text-sm text-muted-foreground">
                        &quot;Consider this argument: &apos;All successful lawyers read extensively. Rahul reads extensively.
                        Therefore, Rahul is a successful lawyer.&apos; Is this argument valid? What&apos;s the flaw, if any?&quot;
                      </p>
                    </div>
                    <div className="p-4 rounded-xl bg-secondary/50">
                      <div className="text-xs font-medium text-emerald-500 mb-2">STUDENT</div>
                      <p className="text-sm text-muted-foreground">
                        &quot;It&apos;s invalid because just because all successful lawyers read doesn&apos;t mean everyone who reads is a successful lawyer.&quot;
                      </p>
                    </div>
                    <div className="p-4 rounded-xl bg-amber-500/5 border border-amber-500/10">
                      <div className="text-xs font-medium text-amber-500 mb-2">AI FOLLOW-UP</div>
                      <p className="text-sm text-muted-foreground">
                        &quot;Exactly — that&apos;s affirming the consequent. Can you give me another example of this fallacy from everyday life?&quot;
                      </p>
                    </div>
                  </CardContent>
                </Card>
              </motion.div>
            </div>
          </div>
        </section>

        {/* VOXAM vs Others + What You Get */}
        <section className="py-24 relative bg-secondary/30">
          <div className="container mx-auto px-6">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-amber-500 font-medium mb-4 block">The VOXAM Difference</span>
              <h2 className="text-4xl md:text-5xl font-bold tracking-tight mb-6">
                Why Students Choose VOXAM
              </h2>
            </motion.div>

            <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 max-w-5xl mx-auto">
              {/* What You Get */}
              <motion.div
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.5 }}
              >
                <Card className="border-amber-500/20 bg-card/80 backdrop-blur-sm h-full">
                  <CardHeader>
                    <CardTitle className="text-xl flex items-center gap-3">
                      <Sparkles className="h-5 w-5 text-amber-500" />
                      What You Get
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-4">
                    {[
                      "Pre-built CLAT question bank — no uploads needed",
                      "Updated Current Affairs content",
                      "Legal reasoning fact patterns with case references",
                      "AI follow-up questions that challenge weak points",
                      "Comprehensive correction reports after every session",
                      "Practice all 5 sections via voice or chat",
                    ].map((item, i) => (
                      <div key={i} className="flex items-start gap-3">
                        <Check className="h-5 w-5 text-amber-500 flex-shrink-0 mt-0.5" />
                        <span className="text-muted-foreground">{item}</span>
                      </div>
                    ))}
                  </CardContent>
                </Card>
              </motion.div>

              {/* VOXAM vs Others */}
              <motion.div
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.5, delay: 0.1 }}
              >
                <Card className="border-border/50 bg-card/80 backdrop-blur-sm h-full">
                  <CardHeader>
                    <CardTitle className="text-xl flex items-center gap-3">
                      <BarChart3 className="h-5 w-5 text-amber-500" />
                      VOXAM vs Others
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="space-y-5">
                    {[
                      { other: "MCQ clicking", voxam: "Explain your reasoning" },
                      { other: "Memorization works", voxam: "Understanding required" },
                      { other: "No follow-ups", voxam: "AI challenges weak points" },
                      { other: "You find content", voxam: "We provide it" },
                      { other: "No oral practice", voxam: "Moot court preparation" },
                    ].map((row, i) => (
                      <div key={i} className="flex items-center gap-3">
                        <span className="text-muted-foreground/60 line-through flex-1 text-sm">{row.other}</span>
                        <ArrowRight className="h-4 w-4 text-amber-500 flex-shrink-0" />
                        <span className="text-amber-500 font-medium flex-1 text-sm">{row.voxam}</span>
                      </div>
                    ))}
                  </CardContent>
                </Card>
              </motion.div>
            </div>
          </div>
        </section>

        {/* What Gap We're Filling */}
        <section className="py-24 relative overflow-hidden">
          <div className="absolute -bottom-48 -right-48">
            <FloatingOrb size={350} color="amber" delay={2} />
          </div>

          <div className="container mx-auto px-6 relative">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-amber-500 font-medium mb-4 block">The Gap</span>
              <h2 className="text-4xl md:text-5xl font-bold tracking-tight mb-6">
                What&apos;s Missing in CLAT Prep
              </h2>
              <p className="max-w-2xl mx-auto text-lg text-muted-foreground">
                Current options leave a critical gap. VOXAM fills it.
              </p>
            </motion.div>

            <div className="max-w-4xl mx-auto">
              <motion.div
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.5 }}
              >
                <Card className="border-border/50 bg-card/80 backdrop-blur-sm overflow-hidden">
                  <CardContent className="p-0">
                    <div className="overflow-x-auto">
                      <table className="w-full">
                        <thead>
                          <tr className="border-b border-border/50">
                            <th className="text-left p-5 font-semibold">Option</th>
                            <th className="text-left p-5 font-semibold text-muted-foreground">Problem</th>
                            <th className="text-left p-5 font-semibold text-amber-500">VOXAM</th>
                          </tr>
                        </thead>
                        <tbody>
                          {[
                            { option: "Unacademy, BYJU's", problem: "Video lectures, not interactive", voxam: "Two-way conversation" },
                            { option: "Mock test apps", problem: "MCQ only, no reasoning required", voxam: "Explain your thinking" },
                            { option: "Coaching institutes", problem: "Expensive, fixed schedule", voxam: "Practice anytime, affordable" },
                            { option: "Self-study", problem: "No feedback on reasoning", voxam: "AI corrects and guides" },
                          ].map((row, i) => (
                            <tr key={i} className="border-b border-border/30 last:border-0">
                              <td className="p-5 font-medium">{row.option}</td>
                              <td className="p-5 text-muted-foreground">{row.problem}</td>
                              <td className="p-5 text-amber-500 font-medium">{row.voxam}</td>
                            </tr>
                          ))}
                        </tbody>
                      </table>
                    </div>
                  </CardContent>
                </Card>
              </motion.div>
            </div>
          </div>
        </section>

        {/* CTA Section */}
        <section className="py-32 relative overflow-hidden">
          <div className="absolute inset-0">
            <div className="absolute inset-0 bg-gradient-to-br from-amber-500/20 via-background to-amber-500/5" />
            <FloatingOrb size={400} color="amber" delay={0} />
            <FloatingOrb size={300} color="amber" delay={2} />
          </div>

          <div className="container mx-auto px-6 relative">
            <motion.div
              className="max-w-3xl mx-auto text-center"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <h2 className="text-4xl md:text-5xl lg:text-6xl font-bold tracking-tight mb-6">
                Stop Memorizing.
                <br />
                <span className="text-amber-500">Start Reasoning.</span>
              </h2>
              <p className="text-lg text-muted-foreground mb-10 leading-relaxed">
                Your first 15 minutes are free. No credit card required. No uploads needed.
              </p>
              <Link href="/login">
                <Button size="lg" className="h-14 rounded-full px-10 text-base font-medium bg-amber-500 hover:bg-amber-600 text-white">
                  Start CLAT Practice Now
                  <ArrowRight className="ml-2 h-5 w-5" />
                </Button>
              </Link>
              <p className="text-sm text-muted-foreground mt-4">Start practicing in 30 seconds.</p>
            </motion.div>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="border-t border-border/40 py-16">
        <div className="container mx-auto px-6">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-8 mb-12">
            <div className="col-span-2 md:col-span-1">
              <Link href="/" className="flex items-center gap-2 mb-4">
                <Image
                  src="/logo-full.png"
                  alt="VOXAM"
                  width={120}
                  height={35}
                  className="h-9 w-auto"
                />
              </Link>
              <p className="text-sm text-muted-foreground leading-relaxed">
                Revolutionizing education through conversational AI assessment.
              </p>
            </div>
            <div>
              <h3 className="font-semibold mb-4">Product</h3>
              <ul className="space-y-3 text-sm text-muted-foreground">
                <li><Link href="/#features" className="hover:text-foreground transition-colors">Features</Link></li>
                <li><Link href="/#pricing" className="hover:text-foreground transition-colors">Pricing</Link></li>
                <li><Link href="/#how-it-works" className="hover:text-foreground transition-colors">How it Works</Link></li>
              </ul>
            </div>
            <div>
              <h3 className="font-semibold mb-4">Exam Prep</h3>
              <ul className="space-y-3 text-sm text-muted-foreground">
                <li><Link href="/clat" className="hover:text-foreground transition-colors text-amber-500">CLAT Prep</Link></li>
                <li><Link href="/ncert" className="hover:text-foreground transition-colors">NCERT Boards</Link></li>
              </ul>
            </div>
            <div>
              <h3 className="font-semibold mb-4">Contact</h3>
              <ul className="space-y-3 text-sm text-muted-foreground">
                <li>
                  <a href="mailto:vasanthan@voxam.in" className="hover:text-foreground transition-colors">
                    vasanthan@voxam.in
                  </a>
                </li>
              </ul>
            </div>
          </div>
          <div className="flex flex-col md:flex-row justify-between items-center pt-8 border-t border-border/40 text-sm text-muted-foreground">
            <p>&copy; {new Date().getFullYear()} VOXAM. All rights reserved.</p>
          </div>
        </div>
      </footer>
    </div>
  )
}
