"use client"

import { useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import Image from 'next/image'
import { motion, useScroll, useTransform, useInView } from 'motion/react'
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import {
  Mic,
  FileText,
  Brain,
  GraduationCap,
  Check,
  ArrowRight,
  Play,
  Sparkles,
  Target,
  MessageSquare,
  Stethoscope,
  Scale,
  Cpu,
  ChevronDown,
  Globe,
  Volume2,
  Eye,
  Share2,
  Clock,
  TrendingDown,
  GitBranch,
  TrendingUp,
  type LucideIcon
} from "lucide-react"

// Animated Voice Waveform Component
function VoiceWaveform({ className = "" }: { className?: string }) {
  const bars = 48

  return (
    <div className={`flex items-center justify-center gap-[3px] h-32 ${className}`}>
      {Array.from({ length: bars }).map((_, i) => {
        const delay = i * 0.05
        const baseHeight = Math.sin(i * 0.3) * 30 + 50

        return (
          <motion.div
            key={i}
            className="w-1 rounded-full bg-gradient-to-t from-primary/40 via-primary to-accent"
            initial={{ height: 8 }}
            animate={{
              height: [8, baseHeight, 8],
              opacity: [0.4, 1, 0.4]
            }}
            transition={{
              duration: 1.2,
              delay: delay,
              repeat: Infinity,
              ease: "easeInOut"
            }}
          />
        )
      })}
    </div>
  )
}

// Floating Orb Component
function FloatingOrb({ delay = 0, size = 300, color = "primary" }: { delay?: number; size?: number; color?: string }) {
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

// Feature Card with Hover Effect
function FeatureCard({
  icon: Icon,
  title,
  description,
  accent = "primary",
  delay = 0
}: {
  icon: LucideIcon
  title: string
  description: string
  accent?: "primary" | "accent" | "amber" | "emerald"
  delay?: number
}) {
  const ref = useRef(null)
  const isInView = useInView(ref, { once: true, margin: "-100px" })

  const accentColors: Record<string, string> = {
    primary: "from-primary/20 to-transparent group-hover:from-primary/30",
    accent: "from-accent/20 to-transparent group-hover:from-accent/30",
    amber: "from-amber-500/20 to-transparent group-hover:from-amber-500/30",
    emerald: "from-emerald-500/20 to-transparent group-hover:from-emerald-500/30"
  }

  const iconColors: Record<string, string> = {
    primary: "text-primary",
    accent: "text-accent",
    amber: "text-amber-500",
    emerald: "text-emerald-500"
  }

  return (
    <motion.div
      ref={ref}
      initial={{ opacity: 0, y: 40 }}
      animate={isInView ? { opacity: 1, y: 0 } : {}}
      transition={{ duration: 0.6, delay }}
    >
      <Card className="group relative overflow-hidden border-border/50 bg-card/50 backdrop-blur-sm transition-all duration-500 hover:border-primary/30 hover:shadow-xl hover:shadow-primary/5">
        <div className={`absolute inset-0 bg-gradient-to-br ${accentColors[accent]} transition-all duration-500`} />
        <CardHeader className="relative">
          <div className={`mb-4 w-14 h-14 rounded-2xl bg-secondary/80 flex items-center justify-center ${iconColors[accent]} transition-transform duration-300 group-hover:scale-110`}>
            <Icon className="h-7 w-7" />
          </div>
          <CardTitle className="text-xl tracking-tight">{title}</CardTitle>
        </CardHeader>
        <CardContent className="relative">
          <p className="text-muted-foreground leading-relaxed">{description}</p>
        </CardContent>
      </Card>
    </motion.div>
  )
}

// Stats Counter Component
function StatCounter({ value, label, suffix = "" }: { value: number; label: string; suffix?: string }) {
  const ref = useRef(null)
  const isInView = useInView(ref, { once: true })
  const [count, setCount] = useState(0)

  useEffect(() => {
    if (isInView) {
      const duration = 2000
      const steps = 60
      const increment = value / steps
      let current = 0

      const timer = setInterval(() => {
        current += increment
        if (current >= value) {
          setCount(value)
          clearInterval(timer)
        } else {
          setCount(Math.floor(current))
        }
      }, duration / steps)

      return () => clearInterval(timer)
    }
  }, [isInView, value])

  return (
    <div ref={ref} className="text-center">
      <div className="text-5xl md:text-6xl font-bold tracking-tight text-gradient">
        {count.toLocaleString()}{suffix}
      </div>
      <div className="mt-2 text-muted-foreground">{label}</div>
    </div>
  )
}

// Pricing Card
function PricingCard({
  title,
  price,
  description,
  features,
  popular = false,
  delay = 0
}: {
  title: string
  price: string
  description: string
  features: string[]
  popular?: boolean
  delay?: number
}) {
  const ref = useRef(null)
  const isInView = useInView(ref, { once: true, margin: "-50px" })

  return (
    <motion.div
      ref={ref}
      initial={{ opacity: 0, y: 40, scale: 0.95 }}
      animate={isInView ? { opacity: 1, y: 0, scale: 1 } : {}}
      transition={{ duration: 0.5, delay }}
      className="relative"
    >
      {popular && (
        <div className="absolute -top-4 left-1/2 -translate-x-1/2 z-10">
          <span className="px-4 py-1.5 rounded-full bg-primary text-primary-foreground text-sm font-medium">
            Most Popular
          </span>
        </div>
      )}
      <Card className={`relative overflow-hidden h-full transition-all duration-300 ${
        popular
          ? 'border-primary bg-card shadow-2xl shadow-primary/10 scale-105'
          : 'border-border/50 bg-card/50 hover:border-primary/30 hover:shadow-xl hover:shadow-primary/5'
      }`}>
        {popular && (
          <div className="absolute inset-0 bg-gradient-to-br from-primary/10 via-transparent to-accent/5" />
        )}
        <CardHeader className="relative text-center pb-2">
          <CardTitle className="text-2xl">{title}</CardTitle>
          <div className="mt-4">
            <span className="text-5xl font-bold tracking-tight">{price}</span>
          </div>
          <CardDescription className="mt-2">{description}</CardDescription>
        </CardHeader>
        <CardContent className="relative pt-6">
          <ul className="space-y-4">
            {features.map((feature, i) => (
              <li key={i} className="flex items-start gap-3">
                <Check className="h-5 w-5 text-primary shrink-0 mt-0.5" />
                <span className="text-muted-foreground">{feature}</span>
              </li>
            ))}
          </ul>
          <Link href="/login" className="block mt-8">
            <Button
              className={`w-full h-12 text-base font-medium ${
                popular ? '' : 'bg-secondary hover:bg-secondary/80 text-foreground'
              }`}
              variant={popular ? "default" : "secondary"}
            >
              Get Started
            </Button>
          </Link>
        </CardContent>
      </Card>
    </motion.div>
  )
}

export default function Home() {
  const heroRef = useRef(null)
  const { scrollYProgress } = useScroll({
    target: heroRef,
    offset: ["start start", "end start"]
  })

  const heroOpacity = useTransform(scrollYProgress, [0, 0.5], [1, 0])
  const heroScale = useTransform(scrollYProgress, [0, 0.5], [1, 0.95])
  const heroY = useTransform(scrollYProgress, [0, 0.5], [0, 100])

  return (
    <div className="min-h-screen bg-background text-foreground overflow-x-hidden">
      {/* Noise Overlay */}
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

          <nav className="hidden md:flex items-center gap-10 text-sm font-medium text-muted-foreground">
            <button
              onClick={() => document.getElementById('features')?.scrollIntoView({ behavior: 'smooth' })}
              className="hover:text-foreground transition-colors"
            >
              Features
            </button>
            <button
              onClick={() => document.getElementById('how-it-works')?.scrollIntoView({ behavior: 'smooth' })}
              className="hover:text-foreground transition-colors"
            >
              How it Works
            </button>
            <button
              onClick={() => document.getElementById('pricing')?.scrollIntoView({ behavior: 'smooth' })}
              className="hover:text-foreground transition-colors"
            >
              Pricing
            </button>
          </nav>

          <div className="flex items-center gap-4">
            <Link href="/login">
              <Button className="rounded-full px-6 h-11 font-medium">
                Start Free
                <ArrowRight className="ml-2 h-4 w-4" />
              </Button>
            </Link>
          </div>
        </div>
      </header>

      <main>
        {/* Hero Section */}
        <section ref={heroRef} className="relative min-h-screen flex items-center justify-center overflow-hidden pt-20">
          {/* Background Effects */}
          <div className="absolute inset-0">
            <FloatingOrb delay={0} size={500} color="primary" />
            <FloatingOrb delay={2} size={400} color="accent" />
            <FloatingOrb delay={4} size={300} color="amber" />
            <div className="absolute top-1/4 left-1/4">
              <FloatingOrb delay={1} size={200} color="primary" />
            </div>
            <div className="absolute bottom-1/4 right-1/4">
              <FloatingOrb delay={3} size={250} color="accent" />
            </div>
          </div>

          {/* Grid Pattern */}
          <div
            className="absolute inset-0 opacity-[0.02]"
            style={{
              backgroundImage: `linear-gradient(rgba(255,255,255,0.1) 1px, transparent 1px),
                               linear-gradient(90deg, rgba(255,255,255,0.1) 1px, transparent 1px)`,
              backgroundSize: '60px 60px'
            }}
          />

          <motion.div
            className="relative container mx-auto px-6 text-center"
            style={{ opacity: heroOpacity, scale: heroScale, y: heroY }}
          >
            <motion.div
              initial={{ opacity: 0, y: 30 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.2 }}
            >
              <span className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-secondary/80 border border-border/50 text-sm font-medium text-muted-foreground mb-4">
                <Sparkles className="h-4 w-4 text-primary" />
                AI-Powered Visual + Voice Exams
              </span>
            </motion.div>

            <motion.h1
              className="text-5xl sm:text-6xl md:text-7xl lg:text-8xl font-bold tracking-tight leading-[1.1] mb-8"
              initial={{ opacity: 0, y: 30 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.4 }}
            >
              Learn by
              <br />
              <span className="text-gradient">Speaking</span>
            </motion.h1>

            {/* Voice Waveform */}
            <motion.div
              className="my-5 md:my-6"
              initial={{ opacity: 0, scale: 0.9 }}
              animate={{ opacity: 1, scale: 1 }}
              transition={{ duration: 1, delay: 0.6 }}
            >
              <VoiceWaveform />
            </motion.div>

            <motion.p
              className="max-w-xl mx-auto text-xl md:text-2xl text-foreground/90 font-medium mb-3"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.8 }}
            >
              Stop re-reading notes. Start explaining them.
            </motion.p>

            <motion.p
              className="max-w-2xl mx-auto text-lg text-muted-foreground leading-relaxed mb-8"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.95 }}
            >
              Upload your materials. Explain concepts out loud. VOXAM tracks what you
              know, what you&apos;ve forgotten, and what you need next — building a mastery
              map that makes every exam smarter than the last.
            </motion.p>

            <motion.div
              className="flex flex-col sm:flex-row items-center justify-center gap-4"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 1 }}
            >
              <Link href="/login">
                <Button size="lg" className="h-14 rounded-full px-8 text-base font-medium glow-blue">
                  Start Your Free Exam
                  <ArrowRight className="ml-2 h-5 w-5" />
                </Button>
              </Link>
              <Button
                size="lg"
                variant="outline"
                className="h-14 rounded-full px-8 text-base font-medium border-border/50 hover:bg-secondary/50"
              >
                <Play className="mr-2 h-5 w-5" />
                Watch Demo
              </Button>
            </motion.div>
          </motion.div>

          {/* Scroll Indicator */}
          <motion.div
            className="absolute bottom-10 left-1/2 -translate-x-1/2"
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ delay: 1.5 }}
          >
            <motion.div
              className="w-6 h-10 rounded-full border-2 border-muted-foreground/30 flex items-start justify-center p-2"
              animate={{ y: [0, 5, 0] }}
              transition={{ duration: 1.5, repeat: Infinity }}
            >
              <motion.div
                className="w-1.5 h-1.5 rounded-full bg-primary"
                animate={{ y: [0, 16, 0], opacity: [1, 0.5, 1] }}
                transition={{ duration: 1.5, repeat: Infinity }}
              />
            </motion.div>
          </motion.div>
        </section>

        {/* Features Section */}
        <section id="features" className="py-32 relative">
          <div className="container mx-auto px-6">
            <motion.div
              className="text-center mb-20"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-primary font-medium mb-4 block">Features</span>
              <h2 className="text-4xl md:text-5xl lg:text-6xl font-bold tracking-tight mb-6">
                Voice + Mastery
              </h2>
              <p className="max-w-2xl mx-auto text-lg text-muted-foreground">
                Speak to prove understanding. Build a mastery graph that remembers
                everything — so the AI always knows where to push you next.
              </p>
            </motion.div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
              <FeatureCard
                icon={Eye}
                title="See It. Speak It."
                description="Questions, options, and images appear on screen. You explain your answer out loud. Not a phone call — a real exam, with visuals and voice."
                accent="primary"
                delay={0}
              />
              <FeatureCard
                icon={Brain}
                title="Socratic Follow-ups"
                description="Can't bluff a follow-up question. The AI probes until it finds where understanding breaks — then helps you rebuild it."
                accent="emerald"
                delay={0.1}
              />
              <FeatureCard
                icon={Share2}
                title="Your Knowledge Graph"
                description="Every concept you study becomes a node. Prerequisites, connections, mastery levels — all tracked across every exam you take."
                accent="accent"
                delay={0.2}
              />
              <FeatureCard
                icon={Clock}
                title="It Remembers What You Forget"
                description="Concepts decay over time. VOXAM models how memory fades and surfaces what's slipping — before your exam does."
                accent="amber"
                delay={0.3}
              />
              <FeatureCard
                icon={Target}
                title="Adaptive Probing"
                description="The AI reads your mastery profile before question one. Weak areas get harder follow-ups. Strong areas move fast."
                accent="primary"
                delay={0.4}
              />
              <FeatureCard
                icon={MessageSquare}
                title="Chat With Your Notes"
                description="Ask anything about your materials. Get answers that cite the exact paragraph. Study at your own pace when you're not ready to talk."
                accent="accent"
                delay={0.5}
              />
            </div>
          </div>
        </section>

        {/* Trust Badges */}
        <section className="py-16 border-y border-border/40">
          <div className="container mx-auto px-6">
            <motion.div
              className="flex flex-col items-center justify-center gap-4"
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <p className="text-sm text-muted-foreground">Backed by</p>
              <div className="flex items-center gap-8">
                <Image
                  src="/startupbanner_deepgram.png"
                  alt="Deepgram Startup Community - Building Success Together"
                  width={400}
                  height={200}
                  className="h-24 w-auto rounded-lg"
                />
              </div>
            </motion.div>
          </div>
        </section>

        {/* How It Works Section */}
        <section id="how-it-works" className="py-32 relative bg-secondary/30">
          <div className="container mx-auto px-6">
            <motion.div
              className="text-center mb-20"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-primary font-medium mb-4 block">How It Works</span>
              <h2 className="text-4xl md:text-5xl lg:text-6xl font-bold tracking-tight mb-6">
                Three Simple Steps
              </h2>
            </motion.div>

            <div className="grid grid-cols-1 lg:grid-cols-3 gap-8 lg:gap-12">
              {[
                {
                  step: "01",
                  title: "Upload Your Notes",
                  description: "PDFs, textbooks, handwritten notes. AI extracts concepts and builds your knowledge graph — no manual setup required.",
                  icon: FileText
                },
                {
                  step: "02",
                  title: "See Questions. Speak Answers.",
                  description: "Questions and images appear on screen. Explain your answer out loud. The AI listens, follows up, and adapts in real time.",
                  icon: Mic
                },
                {
                  step: "03",
                  title: "Watch Your Mastery Grow",
                  description: "Track what you know, what's fading, and what to study next. Every exam makes the next one smarter.",
                  icon: TrendingUp
                }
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
                      <div className="absolute inset-0 bg-primary/30 blur-2xl" />
                      <div className="relative w-20 h-20 rounded-2xl bg-card border border-border/50 flex items-center justify-center">
                        <item.icon className="h-8 w-8 text-primary" />
                      </div>
                      <span className="absolute -top-3 -right-3 w-8 h-8 rounded-full bg-primary text-primary-foreground text-sm font-bold flex items-center justify-center">
                        {item.step}
                      </span>
                    </div>
                    <h3 className="text-2xl font-bold mb-4">{item.title}</h3>
                    <p className="text-muted-foreground leading-relaxed max-w-sm">{item.description}</p>
                  </div>
                  {index < 2 && (
                    <div className="hidden lg:block absolute top-10 left-[calc(100%+1rem)] w-[calc(100%-2rem)]">
                      <div className="w-full h-px bg-gradient-to-r from-border via-primary/50 to-border" />
                    </div>
                  )}
                </motion.div>
              ))}
            </div>
          </div>
        </section>

        {/* Multilingual Section */}
        <section className="py-32 relative overflow-hidden">
          <div className="absolute left-0 top-1/2 -translate-y-1/2 w-1/2 h-[600px]">
            <FloatingOrb size={350} color="accent" delay={0} />
            <FloatingOrb size={250} color="primary" delay={3} />
          </div>

          <div className="container mx-auto px-6">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-16 items-center">
              <motion.div
                initial={{ opacity: 0, x: -40 }}
                whileInView={{ opacity: 1, x: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.6 }}
              >
                <span className="text-emerald-500 font-medium mb-4 block">Multilingual</span>
                <h2 className="text-4xl md:text-5xl font-bold tracking-tight mb-6">
                  Take Exams in Your Language
                </h2>
                <p className="text-lg text-muted-foreground mb-10 leading-relaxed">
                  Speak in the language you think in. VOXAM understands and responds in
                  multiple Indian languages — so language is never a barrier to proving
                  what you know.
                </p>

                <div className="space-y-3">
                  {[
                    { lang: "Hindi", script: "हिन्दी", live: true },
                    { lang: "Tamil", script: "தமிழ்", live: true },
                    { lang: "English", script: "English", live: true },
                    { lang: "Telugu", script: "తెలుగు", live: false },
                    { lang: "Kannada", script: "ಕನ್ನಡ", live: false },
                    { lang: "Bengali", script: "বাংলা", live: false },
                    { lang: "Marathi", script: "मराठी", live: false },
                  ].map((item, i) => (
                    <motion.div
                      key={i}
                      className="flex items-center gap-3"
                      initial={{ opacity: 0, x: -20 }}
                      whileInView={{ opacity: 1, x: 0 }}
                      viewport={{ once: true }}
                      transition={{ duration: 0.4, delay: i * 0.07 }}
                    >
                      {item.live ? (
                        <div className="w-2 h-2 rounded-full bg-emerald-500" />
                      ) : (
                        <div className="w-2 h-2 rounded-full bg-muted-foreground/30" />
                      )}
                      <span className={`font-medium ${item.live ? 'text-foreground' : 'text-muted-foreground/60'}`}>
                        {item.lang}
                      </span>
                      <span className={`text-sm ${item.live ? 'text-muted-foreground' : 'text-muted-foreground/40'}`}>
                        {item.script}
                      </span>
                      {!item.live && (
                        <span className="text-xs px-2 py-0.5 rounded-full bg-secondary text-muted-foreground/60">
                          Coming Soon
                        </span>
                      )}
                    </motion.div>
                  ))}
                </div>
              </motion.div>

              <motion.div
                className="relative"
                initial={{ opacity: 0, x: 40 }}
                whileInView={{ opacity: 1, x: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.6 }}
              >
                <Card className="relative border-border/50 bg-card/80 backdrop-blur-xl shadow-2xl overflow-hidden">
                  <div className="absolute inset-0 bg-gradient-to-br from-emerald-500/5 via-transparent to-primary/5" />
                  <CardHeader className="relative">
                    <CardTitle className="flex items-center gap-3">
                      <Globe className="h-6 w-6 text-emerald-500" />
                      How It Works
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="relative space-y-6">
                    {[
                      {
                        step: "You speak",
                        desc: "Answer in Hindi, Tamil, or English — however you naturally think",
                        Icon: Mic
                      },
                      {
                        step: "AI understands",
                        desc: "Our speech engine processes your language with native-level accuracy",
                        Icon: Brain
                      },
                      {
                        step: "AI responds",
                        desc: "Get follow-up questions and feedback in the same language",
                        Icon: Volume2
                      }
                    ].map((item, i) => (
                      <motion.div
                        key={i}
                        className="flex items-start gap-4 p-4 rounded-xl bg-secondary/50"
                        initial={{ opacity: 0, y: 10 }}
                        whileInView={{ opacity: 1, y: 0 }}
                        viewport={{ once: true }}
                        transition={{ duration: 0.4, delay: i * 0.15 }}
                      >
                        <div className="w-10 h-10 rounded-xl bg-emerald-500/20 flex items-center justify-center flex-shrink-0">
                          <item.Icon className="h-5 w-5 text-emerald-500" />
                        </div>
                        <div>
                          <h3 className="font-semibold text-emerald-500 mb-1">{item.step}</h3>
                          <p className="text-sm text-muted-foreground">{item.desc}</p>
                        </div>
                      </motion.div>
                    ))}
                  </CardContent>
                </Card>
              </motion.div>
            </div>
          </div>
        </section>

        {/* Your Brain, Mapped — Mastery Section */}
        <section className="py-32 relative overflow-hidden">
          <div className="absolute right-0 top-1/2 -translate-y-1/2 w-1/2 h-[600px]">
            <FloatingOrb size={400} color="primary" delay={0} />
            <FloatingOrb size={300} color="accent" delay={2} />
          </div>

          <div className="container mx-auto px-6">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-16 items-center">
              <motion.div
                initial={{ opacity: 0, x: -40 }}
                whileInView={{ opacity: 1, x: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.6 }}
              >
                <span className="text-primary font-medium mb-4 block">Mastery System</span>
                <h2 className="text-4xl md:text-5xl font-bold tracking-tight mb-6">
                  Your Brain, Mapped
                </h2>
                <p className="text-lg text-muted-foreground mb-10 leading-relaxed">
                  Every exam builds your mastery graph. Every concept tracked.
                  The more you use VOXAM, the smarter it gets about what you need.
                </p>

                <div className="space-y-4">
                  {[
                    {
                      title: "Forgetting Curves",
                      desc: "We model how memory fades. Get nudged to revisit concepts before they slip away.",
                      Icon: TrendingDown,
                      color: "text-amber-500",
                      bg: "bg-amber-500/20"
                    },
                    {
                      title: "Prerequisite Gaps",
                      desc: "Struggling with Kirchhoff's Laws? Maybe because Ohm's Law isn't solid yet. We find the root.",
                      Icon: GitBranch,
                      color: "text-purple-500",
                      bg: "bg-purple-500/20"
                    },
                    {
                      title: "Adaptive Exams",
                      desc: "Your AI examiner reads your mastery profile. It pushes harder where you're weak, moves fast where you're strong.",
                      Icon: Target,
                      color: "text-primary",
                      bg: "bg-primary/20"
                    }
                  ].map((item, i) => (
                    <motion.div
                      key={i}
                      className="flex items-start gap-4 p-5 rounded-2xl bg-card/50 border border-border/50 backdrop-blur-sm"
                      initial={{ opacity: 0, x: -20 }}
                      whileInView={{ opacity: 1, x: 0 }}
                      viewport={{ once: true }}
                      transition={{ duration: 0.4, delay: i * 0.1 }}
                    >
                      <div className={`w-10 h-10 rounded-xl ${item.bg} flex items-center justify-center shrink-0`}>
                        <item.Icon className={`h-5 w-5 ${item.color}`} />
                      </div>
                      <div>
                        <h3 className="font-semibold text-lg mb-1">{item.title}</h3>
                        <p className="text-muted-foreground">{item.desc}</p>
                      </div>
                    </motion.div>
                  ))}
                </div>
              </motion.div>

              <motion.div
                className="relative"
                initial={{ opacity: 0, x: 40 }}
                whileInView={{ opacity: 1, x: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.6 }}
              >
                <Card className="relative border-border/50 bg-card/80 backdrop-blur-xl shadow-2xl overflow-hidden">
                  <div className="absolute inset-0 bg-gradient-to-br from-primary/5 via-transparent to-accent/5" />
                  <CardHeader className="relative">
                    <CardTitle className="flex items-center gap-3">
                      <Share2 className="h-6 w-6 text-primary" />
                      Mastery Overview
                    </CardTitle>
                  </CardHeader>
                  <CardContent className="relative space-y-5">
                    {[
                      { concept: "Ohm's Law", mastery: 92, trend: "stable", lastReview: "2d ago", color: "bg-emerald-500" },
                      { concept: "Kirchhoff's Laws", mastery: 64, trend: "decaying", lastReview: "12d ago", color: "bg-amber-500" },
                      { concept: "RC Circuits", mastery: 38, trend: "decaying", lastReview: "21d ago", color: "bg-red-500" },
                      { concept: "Thevenin's Theorem", mastery: 85, trend: "improving", lastReview: "3d ago", color: "bg-emerald-500" }
                    ].map((item, i) => (
                      <motion.div
                        key={i}
                        className="space-y-2"
                        initial={{ opacity: 0, y: 10 }}
                        whileInView={{ opacity: 1, y: 0 }}
                        viewport={{ once: true }}
                        transition={{ duration: 0.4, delay: i * 0.15 }}
                      >
                        <div className="flex justify-between items-center text-sm">
                          <span className="font-medium">{item.concept}</span>
                          <div className="flex items-center gap-2">
                            <span className={`text-xs px-2 py-0.5 rounded-full ${
                              item.trend === "stable" ? "bg-emerald-500/10 text-emerald-500" :
                              item.trend === "improving" ? "bg-blue-500/10 text-blue-500" :
                              "bg-amber-500/10 text-amber-500"
                            }`}>
                              {item.trend === "decaying" ? `fading · ${item.lastReview}` : item.lastReview}
                            </span>
                            <span className="text-muted-foreground font-medium">{item.mastery}%</span>
                          </div>
                        </div>
                        <div className="h-2 w-full rounded-full bg-secondary overflow-hidden">
                          <motion.div
                            className={`h-full ${item.color}`}
                            initial={{ width: 0 }}
                            whileInView={{ width: `${item.mastery}%` }}
                            viewport={{ once: true }}
                            transition={{ duration: 1, delay: i * 0.2 }}
                          />
                        </div>
                      </motion.div>
                    ))}
                    <div className="pt-3 border-t border-border/50">
                      <div className="flex items-center gap-2 text-xs text-muted-foreground">
                        <TrendingDown className="h-3.5 w-3.5 text-amber-500" />
                        <span>2 concepts need review before they slip</span>
                      </div>
                    </div>
                  </CardContent>
                </Card>
              </motion.div>
            </div>
          </div>
        </section>

        {/* Who Is This For Section */}
        <section className="py-32 relative bg-secondary/30">
          <div className="container mx-auto px-6">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-primary font-medium mb-4 block">Who Is This For</span>
              <h2 className="text-4xl md:text-5xl lg:text-6xl font-bold tracking-tight mb-6">
                Built For Students Who Want More
              </h2>
              <p className="max-w-2xl mx-auto text-lg text-muted-foreground">
                Whether you&apos;re preparing for board exams, competitive tests, or just want to
                master your coursework — VOXAM adapts to your subject and level.
              </p>
            </motion.div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6">
              {[
                {
                  icon: Stethoscope,
                  title: "Medical Students",
                  description: "Practice viva voce for anatomy, physiology, and clinical rounds",
                  accent: "primary"
                },
                {
                  icon: Cpu,
                  title: "Engineering Students",
                  description: "Master conceptual subjects like thermodynamics, circuits, and mechanics",
                  accent: "accent"
                },
                {
                  icon: Scale,
                  title: "Law Students",
                  description: "Prepare for moot court and sharpen your case analysis skills",
                  accent: "amber"
                },
                {
                  icon: GraduationCap,
                  title: "High School Students",
                  description: "Get ahead of the curve. Experience the future of learning before everyone else.",
                  accent: "emerald"
                }
              ].map((item, index) => {
                const accentColors: Record<string, string> = {
                  primary: "from-primary/20 to-transparent",
                  accent: "from-accent/20 to-transparent",
                  amber: "from-amber-500/20 to-transparent",
                  emerald: "from-emerald-500/20 to-transparent"
                }
                const iconColors: Record<string, string> = {
                  primary: "text-primary",
                  accent: "text-accent",
                  amber: "text-amber-500",
                  emerald: "text-emerald-500"
                }
                return (
                  <motion.div
                    key={index}
                    initial={{ opacity: 0, y: 30 }}
                    whileInView={{ opacity: 1, y: 0 }}
                    viewport={{ once: true }}
                    transition={{ duration: 0.5, delay: index * 0.1 }}
                  >
                    <Card className="relative overflow-hidden border-border/50 bg-card/50 backdrop-blur-sm h-full">
                      <div className={`absolute inset-0 bg-gradient-to-br ${accentColors[item.accent]}`} />
                      <CardHeader className="relative pb-2">
                        <div className={`mb-3 w-12 h-12 rounded-xl bg-secondary/80 flex items-center justify-center ${iconColors[item.accent]}`}>
                          <item.icon className="h-6 w-6" />
                        </div>
                        <CardTitle className="text-lg">{item.title}</CardTitle>
                      </CardHeader>
                      <CardContent className="relative">
                        <p className="text-sm text-muted-foreground">{item.description}</p>
                      </CardContent>
                    </Card>
                  </motion.div>
                )
              })}
            </div>
          </div>
        </section>

        {/* Ready-Made Exam Prep Section */}
        <section className="py-32 relative overflow-hidden">
          <div className="absolute inset-0 bg-gradient-to-b from-primary/5 via-transparent to-transparent" />
          <div className="container mx-auto px-6 relative">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-primary font-medium mb-4 block">Exam Prep</span>
              <h2 className="text-4xl md:text-5xl lg:text-6xl font-bold tracking-tight mb-6">
                Ready-Made Exam Prep
              </h2>
              <p className="max-w-2xl mx-auto text-lg text-muted-foreground">
                No uploads needed. We&apos;ve built the knowledge base. Just start practicing.
              </p>
            </motion.div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-6 max-w-3xl mx-auto">
              <motion.div
                initial={{ opacity: 0, y: 30 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.5 }}
              >
                <Link href="/clat" className="block group">
                  <Card className="relative overflow-hidden border-amber-500/20 bg-card/50 backdrop-blur-sm transition-all duration-500 hover:border-amber-500/40 hover:shadow-xl hover:shadow-amber-500/10 h-full">
                    <div className="absolute inset-0 bg-gradient-to-br from-amber-500/10 to-transparent transition-all duration-500 group-hover:from-amber-500/20" />
                    <CardHeader className="relative">
                      <div className="mb-4 w-14 h-14 rounded-2xl bg-amber-500/10 flex items-center justify-center text-amber-500 transition-transform duration-300 group-hover:scale-110">
                        <Scale className="h-7 w-7" />
                      </div>
                      <CardTitle className="text-2xl tracking-tight">CLAT Prep</CardTitle>
                    </CardHeader>
                    <CardContent className="relative">
                      <p className="text-muted-foreground leading-relaxed mb-4">
                        Pre-built question bank for all 5 CLAT sections. Practice legal reasoning,
                        current affairs, and more with voice-based AI examination.
                      </p>
                      <span className="inline-flex items-center gap-2 text-amber-500 font-medium group-hover:gap-3 transition-all">
                        Explore CLAT Prep <ArrowRight className="h-4 w-4" />
                      </span>
                    </CardContent>
                  </Card>
                </Link>
              </motion.div>

              <motion.div
                initial={{ opacity: 0, y: 30 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.5, delay: 0.1 }}
              >
                <Link href="/ncert" className="block group">
                  <Card className="relative overflow-hidden border-emerald-500/20 bg-card/50 backdrop-blur-sm transition-all duration-500 hover:border-emerald-500/40 hover:shadow-xl hover:shadow-emerald-500/10 h-full">
                    <div className="absolute inset-0 bg-gradient-to-br from-emerald-500/10 to-transparent transition-all duration-500 group-hover:from-emerald-500/20" />
                    <CardHeader className="relative">
                      <div className="mb-4 w-14 h-14 rounded-2xl bg-emerald-500/10 flex items-center justify-center text-emerald-500 transition-transform duration-300 group-hover:scale-110">
                        <GraduationCap className="h-7 w-7" />
                      </div>
                      <CardTitle className="text-2xl tracking-tight">NCERT Boards</CardTitle>
                    </CardHeader>
                    <CardContent className="relative">
                      <p className="text-muted-foreground leading-relaxed mb-4">
                        Class 10 & 12 science board prep. Pre-built NCERT knowledge base for
                        Physics, Chemistry, Biology, and Maths. Just start practicing.
                      </p>
                      <span className="inline-flex items-center gap-2 text-emerald-500 font-medium group-hover:gap-3 transition-all">
                        Explore NCERT Prep <ArrowRight className="h-4 w-4" />
                      </span>
                    </CardContent>
                  </Card>
                </Link>
              </motion.div>
            </div>
          </div>
        </section>

        {/* Platform Stats */}
        <section className="py-20 relative">
          <div className="container mx-auto px-6">
            <motion.div
              className="text-center"
              initial={{ opacity: 0, y: 20 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <p className="text-xl md:text-2xl text-muted-foreground font-medium mb-8">
                Built by students who were tired of not knowing what they actually know.
              </p>
              <div className="flex flex-wrap justify-center gap-8 md:gap-16">
                <div className="text-center">
                  <div className="text-3xl md:text-4xl font-bold text-gradient mb-2">2 Modes</div>
                  <div className="text-sm text-muted-foreground">Voice Exams + Chat</div>
                </div>
                <div className="text-center">
                  <div className="text-3xl md:text-4xl font-bold text-gradient mb-2">Concept-Level</div>
                  <div className="text-sm text-muted-foreground">Mastery tracking</div>
                </div>
                <div className="text-center">
                  <div className="text-3xl md:text-4xl font-bold text-gradient mb-2">Forgetting Curves</div>
                  <div className="text-sm text-muted-foreground">Memory decay tracking</div>
                </div>
              </div>
            </motion.div>
          </div>
        </section>

        {/* Pricing Section */}
        <section id="pricing" className="py-32 relative">
          <div className="container mx-auto px-6">
            <motion.div
              className="text-center mb-20"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-primary font-medium mb-4 block">Pricing</span>
              <h2 className="text-4xl md:text-5xl lg:text-6xl font-bold tracking-tight mb-6">
                Simple, Transparent
              </h2>
              <p className="max-w-xl mx-auto text-lg text-muted-foreground">
                Buy minutes once, use anytime. No subscriptions, no hidden fees.
              </p>
            </motion.div>

            <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-4 gap-6 max-w-6xl mx-auto">
              <PricingCard
                title="Free Trial"
                price="₹0"
                description="Try before you buy"
                features={[
                  "15 mins voice exam",
                  "10 chat messages",
                  "1 document (20 pages)"
                ]}
                delay={0}
              />
              <PricingCard
                title="Starter"
                price="₹399"
                description="Perfect for getting started"
                features={[
                  "100 mins voice exams",
                  "500 chat messages",
                  "100 document pages",
                  "AI feedback reports"
                ]}
                delay={0.1}
              />
              <PricingCard
                title="Standard"
                price="₹699"
                description="Best value for most students"
                features={[
                  "200 mins voice exams",
                  "1,000 chat messages",
                  "250 document pages",
                  "AI feedback reports"
                ]}
                popular
                delay={0.2}
              />
              <PricingCard
                title="Achiever"
                price="₹1,299"
                description="For serious exam prep"
                features={[
                  "350 mins voice exams",
                  "1,500 chat messages",
                  "500 document pages",
                  "AI feedback reports"
                ]}
                delay={0.3}
              />
            </div>
          </div>
        </section>

        {/* FAQ Section */}
        <section id="faq" className="py-32 relative bg-secondary/30">
          <div className="container mx-auto px-6">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-primary font-medium mb-4 block">FAQ</span>
              <h2 className="text-4xl md:text-5xl lg:text-6xl font-bold tracking-tight">
                Common Questions
              </h2>
            </motion.div>

            <div className="max-w-3xl mx-auto space-y-4">
              {[
                {
                  question: "What subjects does VOXAM work with?",
                  answer: "Any subject you can upload notes for — medicine, engineering, law, sciences, humanities, and more. If you can study it, VOXAM can examine you on it."
                },
                {
                  question: "What document types are supported?",
                  answer: "We support PDF files and images (JPG, PNG). Upload lecture slides, textbook chapters, handwritten notes — if it's readable, we can process it."
                },
                {
                  question: "What if I don't want to talk?",
                  answer: "Use chat mode instead. Same AI, same depth — just text-based. Ask questions, get explanations, and explore concepts at your own pace."
                },
                {
                  question: "Is my data private?",
                  answer: "Yes. Your documents are encrypted and never shared or used for AI training. Your study materials remain yours."
                },
                {
                  question: "Can I use it on mobile?",
                  answer: "Yes, VOXAM works on any device with a browser and microphone. Study anywhere, anytime."
                }
              ].map((item, index) => (
                <motion.div
                  key={index}
                  initial={{ opacity: 0, y: 20 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true }}
                  transition={{ duration: 0.4, delay: index * 0.1 }}
                >
                  <details className="group">
                    <summary className="flex cursor-pointer items-center justify-between rounded-2xl bg-card/80 border border-border/50 p-6 transition-colors hover:border-primary/30">
                      <span className="font-semibold text-lg">{item.question}</span>
                      <ChevronDown className="h-5 w-5 text-muted-foreground transition-transform group-open:rotate-180" />
                    </summary>
                    <div className="px-6 py-4 text-muted-foreground leading-relaxed">
                      {item.answer}
                    </div>
                  </details>
                </motion.div>
              ))}
            </div>
          </div>
        </section>

        {/* CTA Section */}
        <section className="py-32 relative overflow-hidden">
          <div className="absolute inset-0">
            <div className="absolute inset-0 bg-gradient-to-br from-primary/20 via-background to-accent/10" />
            <FloatingOrb size={400} color="primary" delay={0} />
            <FloatingOrb size={300} color="accent" delay={2} />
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
                Stop Guessing
                <br />
                <span className="text-gradient">What You Know.</span>
              </h2>
              <p className="text-lg text-muted-foreground mb-10 leading-relaxed">
                Upload your notes. Build your mastery graph. Know exactly where you stand.
              </p>
              <Link href="/login">
                <Button size="lg" className="h-14 rounded-full px-10 text-base font-medium glow-blue">
                  Start Your Free Exam
                  <ArrowRight className="ml-2 h-5 w-5" />
                </Button>
              </Link>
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
                <li><a href="#features" className="hover:text-foreground transition-colors">Features</a></li>
                <li><a href="#pricing" className="hover:text-foreground transition-colors">Pricing</a></li>
                <li><a href="#how-it-works" className="hover:text-foreground transition-colors">How it Works</a></li>
              </ul>
            </div>
            <div>
              <h3 className="font-semibold mb-4">Company</h3>
              <ul className="space-y-3 text-sm text-muted-foreground">
                <li><a href="#" className="hover:text-foreground transition-colors">About</a></li>
                <li><Link href="/blog" className="hover:text-foreground transition-colors">Blog</Link></li>
                <li><a href="#" className="hover:text-foreground transition-colors">Careers</a></li>
              </ul>
            </div>
            <div>
              <h3 className="font-semibold mb-4">Legal</h3>
              <ul className="space-y-3 text-sm text-muted-foreground">
                <li><a href="#" className="hover:text-foreground transition-colors">Privacy</a></li>
                <li><a href="#" className="hover:text-foreground transition-colors">Terms</a></li>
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
            <p>© 2025 VOXAM. All rights reserved.</p>
          </div>
        </div>
      </footer>
    </div>
  )
}
