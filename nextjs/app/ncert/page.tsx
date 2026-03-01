"use client"

import Link from 'next/link'
import Image from 'next/image'
import { motion } from 'motion/react'
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import {
  GraduationCap,
  ArrowRight,
  Check,
  BookOpen,
  Sparkles,
  Atom,
  FlaskConical,
  Leaf,
  Calculator,
  FileText,
  Mic,
  BarChart3,
} from "lucide-react"

function FloatingOrb({ delay = 0, size = 300, color = "emerald" }: { delay?: number; size?: number; color?: string }) {
  const colorMap: Record<string, string> = {
    primary: "bg-primary/20",
    accent: "bg-accent/20",
    emerald: "bg-emerald-500/20"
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

export default function NCERTPage() {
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
              <Button className="rounded-full px-6 h-11 font-medium bg-emerald-500 hover:bg-emerald-600 text-white">
                Start Board Prep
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
            <div className="absolute inset-0 bg-gradient-to-b from-emerald-500/10 via-transparent to-transparent" />
            <FloatingOrb delay={0} size={500} color="emerald" />
            <div className="absolute top-1/3 right-1/4">
              <FloatingOrb delay={2} size={350} color="emerald" />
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
              <span className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-emerald-500/10 border border-emerald-500/20 text-sm font-medium text-emerald-500 mb-6">
                <GraduationCap className="h-4 w-4" />
                NCERT Board Prep by VOXAM
              </span>
            </motion.div>

            <motion.h1
              className="text-5xl sm:text-6xl md:text-7xl font-bold tracking-tight leading-[1.1] mb-8"
              initial={{ opacity: 0, y: 30 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.4 }}
            >
              Ace Your Boards.
              <br />
              <span className="text-emerald-500">Explain, Don&apos;t Memorize.</span>
            </motion.h1>

            <motion.p
              className="max-w-2xl mx-auto text-xl md:text-2xl text-foreground/90 font-medium mb-4"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.6 }}
            >
              We&apos;ve built the NCERT knowledge base. Just start explaining.
            </motion.p>

            <motion.p
              className="max-w-2xl mx-auto text-lg text-muted-foreground leading-relaxed mb-10"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.7 }}
            >
              Board exams test understanding, not recall. If you can explain photosynthesis,
              Newton&apos;s laws, or chemical bonding out loud, you truly know it.
            </motion.p>

            <motion.div
              className="flex flex-col sm:flex-row items-center justify-center gap-4"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.8 }}
            >
              <Link href="/login">
                <Button size="lg" className="h-14 rounded-full px-8 text-base font-medium bg-emerald-500 hover:bg-emerald-600 text-white">
                  Start Board Exam Practice
                  <ArrowRight className="ml-2 h-5 w-5" />
                </Button>
              </Link>
            </motion.div>
          </div>
        </section>

        {/* Why Voice for Boards */}
        <section className="py-24 relative">
          <div className="container mx-auto px-6">
            <motion.div
              className="max-w-4xl mx-auto"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <Card className="border-emerald-500/20 bg-gradient-to-br from-emerald-500/5 to-transparent backdrop-blur-sm overflow-hidden">
                <CardContent className="p-8 md:p-12">
                  <div className="flex flex-col md:flex-row items-start gap-6">
                    <div className="w-16 h-16 rounded-2xl bg-emerald-500/20 flex items-center justify-center flex-shrink-0">
                      <GraduationCap className="h-8 w-8 text-emerald-500" />
                    </div>
                    <div>
                      <h2 className="text-3xl font-bold mb-4">Why Voice Testing for Boards?</h2>
                      <p className="text-lg text-muted-foreground leading-relaxed mb-6">
                        Reading your textbook 5 times doesn&apos;t mean you understand it. Explaining a concept
                        out loud reveals gaps that re-reading never will. If you can describe how photosynthesis
                        works without looking at the page, you actually know it.
                      </p>
                      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                        {[
                          { label: "Explain", desc: "Describe processes in your own words" },
                          { label: "Connect", desc: "Link concepts across chapters" },
                          { label: "Apply", desc: "Solve problems by reasoning aloud" },
                        ].map((item, i) => (
                          <div key={i} className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/10">
                            <div className="font-semibold text-emerald-500 mb-1">{item.label}</div>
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

        {/* Subjects Grid */}
        <section className="py-24 relative bg-secondary/30">
          <div className="container mx-auto px-6">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-emerald-500 font-medium mb-4 block">Subjects</span>
              <h2 className="text-4xl md:text-5xl font-bold tracking-tight mb-6">
                Science Subjects Covered
              </h2>
              <p className="max-w-2xl mx-auto text-lg text-muted-foreground">
                Practice explaining key concepts from your NCERT syllabus with AI.
              </p>
            </motion.div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 max-w-5xl mx-auto">
              {([
                {
                  icon: Atom,
                  title: "Physics",
                  example: "Explain Newton's 3rd law using a rocket launch as an example",
                  topics: "Mechanics, Optics, Electricity, Modern Physics"
                },
                {
                  icon: FlaskConical,
                  title: "Chemistry",
                  example: "Why does sodium react violently with water but gold doesn't?",
                  topics: "Organic, Inorganic, Physical Chemistry"
                },
                {
                  icon: Leaf,
                  title: "Biology",
                  example: "Walk me through what happens during photosynthesis step by step",
                  topics: "Botany, Zoology, Human Physiology, Genetics"
                },
                {
                  icon: Calculator,
                  title: "Maths",
                  example: "Explain your approach to solving this quadratic equation",
                  topics: "Algebra, Calculus, Geometry, Statistics"
                },
              ] as const).map((subject, index) => (
                <motion.div
                  key={subject.title}
                  initial={{ opacity: 0, y: 30 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true }}
                  transition={{ duration: 0.5, delay: index * 0.1 }}
                >
                  <Card className="group relative overflow-hidden border-border/50 bg-card/50 backdrop-blur-sm transition-all duration-500 hover:border-emerald-500/30 hover:shadow-xl hover:shadow-emerald-500/5 h-full">
                    <div className="absolute inset-0 bg-gradient-to-br from-emerald-500/10 to-transparent transition-all duration-500 group-hover:from-emerald-500/20" />
                    <CardHeader className="relative">
                      <div className="mb-4 w-14 h-14 rounded-2xl bg-emerald-500/10 flex items-center justify-center text-emerald-500 transition-transform duration-300 group-hover:scale-110">
                        <subject.icon className="h-7 w-7" />
                      </div>
                      <CardTitle className="text-xl tracking-tight">{subject.title}</CardTitle>
                    </CardHeader>
                    <CardContent className="relative space-y-3">
                      <div className="p-3 rounded-lg bg-emerald-500/5 border border-emerald-500/10">
                        <p className="text-sm text-muted-foreground italic">&quot;{subject.example}&quot;</p>
                      </div>
                      <p className="text-xs text-muted-foreground">{subject.topics}</p>
                    </CardContent>
                  </Card>
                </motion.div>
              ))}
            </div>
          </div>
        </section>

        {/* How It Works */}
        <section className="py-24 relative overflow-hidden">
          <div className="absolute -top-48 -left-48">
            <FloatingOrb size={300} color="emerald" delay={1} />
          </div>

          <div className="container mx-auto px-6 relative">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-emerald-500 font-medium mb-4 block">How It Works</span>
              <h2 className="text-4xl md:text-5xl font-bold tracking-tight mb-6">
                Four Simple Steps
              </h2>
            </motion.div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-8 max-w-5xl mx-auto">
              {[
                { step: "01", icon: FileText, title: "Pick Your Chapter", desc: "Choose from our pre-built NCERT knowledge base. No uploads or setup needed." },
                { step: "02", icon: Sparkles, title: "Get 15 Questions", desc: "AI generates targeted questions based on key concepts from the chapter." },
                { step: "03", icon: Mic, title: "Practice Explaining", desc: "Answer questions out loud. The AI listens, challenges, and guides you." },
                { step: "04", icon: BarChart3, title: "Get Correction Report", desc: "See exactly which concepts you nailed and which need more work." },
              ].map((item, index) => (
                <motion.div
                  key={index}
                  className="relative"
                  initial={{ opacity: 0, y: 40 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true }}
                  transition={{ duration: 0.6, delay: index * 0.15 }}
                >
                  <div className="flex flex-col items-center text-center">
                    <div className="relative mb-8">
                      <div className="absolute inset-0 bg-emerald-500/30 blur-2xl" />
                      <div className="relative w-20 h-20 rounded-2xl bg-card border border-border/50 flex items-center justify-center">
                        <item.icon className="h-8 w-8 text-emerald-500" />
                      </div>
                      <span className="absolute -top-3 -right-3 w-8 h-8 rounded-full bg-emerald-500 text-white text-sm font-bold flex items-center justify-center">
                        {item.step}
                      </span>
                    </div>
                    <h3 className="text-xl font-bold mb-3">{item.title}</h3>
                    <p className="text-muted-foreground leading-relaxed text-sm">{item.desc}</p>
                  </div>
                </motion.div>
              ))}
            </div>
          </div>
        </section>

        {/* Class 10 + Class 12 */}
        <section className="py-24 relative bg-secondary/30">
          <div className="container mx-auto px-6">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-emerald-500 font-medium mb-4 block">Class Coverage</span>
              <h2 className="text-4xl md:text-5xl font-bold tracking-tight mb-6">
                Class 10 & Class 12
              </h2>
              <p className="max-w-2xl mx-auto text-lg text-muted-foreground">
                Works with NCERT textbooks for both 10th and 12th standard science.
              </p>
            </motion.div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-8 max-w-4xl mx-auto">
              {[
                {
                  title: "Class 10 Science",
                  subtitle: "CBSE Board Preparation",
                  topics: [
                    "Chemical Reactions & Equations",
                    "Life Processes & Control",
                    "Light — Reflection & Refraction",
                    "Electricity & Magnetic Effects",
                    "Heredity and Evolution",
                    "Carbon and its Compounds",
                  ]
                },
                {
                  title: "Class 12 Science",
                  subtitle: "Board + Competitive Prep",
                  topics: [
                    "Electrostatics & Current Electricity",
                    "Organic Chemistry Reactions",
                    "Genetics & Molecular Biology",
                    "Optics & Wave Theory",
                    "Electrochemistry & Kinetics",
                    "Human Reproduction & Health",
                  ]
                },
              ].map((card, index) => (
                <motion.div
                  key={card.title}
                  initial={{ opacity: 0, y: 20 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true }}
                  transition={{ duration: 0.5, delay: index * 0.1 }}
                >
                  <Card className="border-emerald-500/20 bg-card/80 backdrop-blur-sm h-full">
                    <CardHeader>
                      <div className="w-12 h-12 rounded-xl bg-emerald-500/20 flex items-center justify-center mb-3">
                        <BookOpen className="h-6 w-6 text-emerald-500" />
                      </div>
                      <CardTitle className="text-xl">{card.title}</CardTitle>
                      <p className="text-sm text-muted-foreground">{card.subtitle}</p>
                    </CardHeader>
                    <CardContent className="space-y-3">
                      {card.topics.map((topic, i) => (
                        <div key={i} className="flex items-start gap-3">
                          <Check className="h-4 w-4 text-emerald-500 flex-shrink-0 mt-0.5" />
                          <span className="text-sm text-muted-foreground">{topic}</span>
                        </div>
                      ))}
                    </CardContent>
                  </Card>
                </motion.div>
              ))}
            </div>
          </div>
        </section>

        {/* VOXAM vs MCQ Comparison */}
        <section className="py-24 relative overflow-hidden">
          <div className="absolute -bottom-48 -right-48">
            <FloatingOrb size={350} color="emerald" delay={2} />
          </div>

          <div className="container mx-auto px-6 relative">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-emerald-500 font-medium mb-4 block">The Difference</span>
              <h2 className="text-4xl md:text-5xl font-bold tracking-tight mb-6">
                VOXAM vs MCQ Apps
              </h2>
            </motion.div>

            <div className="max-w-3xl mx-auto">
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
                            <th className="text-left p-5 font-semibold text-muted-foreground">MCQ Apps</th>
                            <th className="text-left p-5 font-semibold text-emerald-500">VOXAM</th>
                          </tr>
                        </thead>
                        <tbody>
                          {[
                            { mcq: "Pick A, B, C, or D", voxam: "Explain your answer in your own words" },
                            { mcq: "Can guess and eliminate", voxam: "Must actually understand the concept" },
                            { mcq: "No follow-up questions", voxam: "AI asks 'why?' and 'how?'" },
                            { mcq: "One correct answer", voxam: "Multiple valid reasoning paths" },
                            { mcq: "Score: 75%", voxam: "Report: 'Strong on theory, weak on application'" },
                            { mcq: "Silent studying", voxam: "Active recall through speaking" },
                          ].map((row, i) => (
                            <tr key={i} className="border-b border-border/30 last:border-0">
                              <td className="p-5 text-muted-foreground">{row.mcq}</td>
                              <td className="p-5 text-emerald-500 font-medium">{row.voxam}</td>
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
            <div className="absolute inset-0 bg-gradient-to-br from-emerald-500/20 via-background to-emerald-500/5" />
            <FloatingOrb size={400} color="emerald" delay={0} />
            <FloatingOrb size={300} color="emerald" delay={2} />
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
                Stop Re-reading.
                <br />
                <span className="text-emerald-500">Start Explaining.</span>
              </h2>
              <p className="text-lg text-muted-foreground mb-10 leading-relaxed">
                Your first 15 minutes are free. No uploads needed — just pick a chapter and go.
              </p>
              <Link href="/login">
                <Button size="lg" className="h-14 rounded-full px-10 text-base font-medium bg-emerald-500 hover:bg-emerald-600 text-white">
                  Start Board Exam Practice
                  <ArrowRight className="ml-2 h-5 w-5" />
                </Button>
              </Link>
              <p className="text-sm text-muted-foreground mt-4">No credit card required.</p>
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
                <li><Link href="/clat" className="hover:text-foreground transition-colors">CLAT Prep</Link></li>
                <li><Link href="/ncert" className="hover:text-foreground transition-colors text-emerald-500">NCERT Boards</Link></li>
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
