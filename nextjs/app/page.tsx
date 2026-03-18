"use client"

import { useEffect, useRef, useState } from 'react'
import Link from 'next/link'
import Image from 'next/image'
import { motion, useScroll, useTransform, useInView } from 'motion/react'
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card"
import { ContainerScroll } from "@/components/ui/container-scroll"
import { GeneralExamPreview } from "@/components/landing/exam-preview"
import { GeneralFeaturesBento } from "@/components/landing/features-bento"
import { FeatureSteps } from "@/components/clat/feature-steps"
import {
  Mic,
  FileText,
  Brain,
  GraduationCap,
  Check,
  ArrowRight,
  Sparkles,
  Target,
  MessageSquare,
  Scale,
  ChevronDown,
  Globe,
  Volume2,
  Share2,
  Clock,
  TrendingDown,
  GitBranch,
  TrendingUp,
  Upload,
  Linkedin,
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
          <Link href="/clat/beta" className="block mt-8">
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
    <div className="theme-scholar min-h-screen bg-background text-foreground overflow-x-hidden">
      {/* Noise Overlay */}
      <div className="noise-overlay" />

      {/* Header */}
      <header className="fixed top-0 z-50 w-full">
        <div className="absolute inset-0 bg-background/60 backdrop-blur-xl border-b border-border/40" />
        <div className="relative container mx-auto flex h-20 items-center justify-between px-6">
          <Link href="/" className="flex items-center gap-2 group">
            <span className="text-2xl font-bold tracking-tight" style={{ fontFamily: "'Clash Display', sans-serif" }}>VOXAM</span>
          </Link>

          <nav className="hidden md:flex items-center gap-10 text-sm font-medium text-muted-foreground">
            <button
              onClick={() => document.getElementById('features')?.scrollIntoView({ behavior: 'smooth' })}
              className="hover:text-foreground transition-colors"
            >
              Features
            </button>
            <button
              onClick={() => document.getElementById('exam-prep')?.scrollIntoView({ behavior: 'smooth' })}
              className="hover:text-foreground transition-colors"
            >
              Exam Prep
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
            <Link href="/clat/beta">
              <Button className="rounded-full px-6 h-11 font-medium">
                Start Free
                <ArrowRight className="ml-2 h-4 w-4" />
              </Button>
            </Link>
          </div>
        </div>
      </header>

      <main>
        {/* ===== HERO ===== */}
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
                The AI Examination Platform
              </span>
            </motion.div>

            <h1
              className="text-5xl sm:text-6xl md:text-7xl lg:text-8xl font-bold tracking-tight leading-[1.1] mb-8 animate-fade-in-up"
            >
              You Think You{' '}
              <br />
              <span className="text-gradient">Understand.</span>
            </h1>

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
              Prove it. Out loud.
            </motion.p>

            <motion.p
              className="max-w-2xl mx-auto text-lg text-muted-foreground leading-relaxed mb-8"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.95 }}
            >
              Re-reading notes feels like learning. MCQs feel like testing. Neither
              measures understanding. VOXAM makes you explain, probes your reasoning,
              and maps what you know vs what you think you know. And it remembers. Every exam builds on the last, targeting exactly where your understanding breaks down.
            </motion.p>

            <motion.div
              className="flex flex-col sm:flex-row items-center justify-center gap-4"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 1 }}
            >
              <Link href="/clat/beta">
                <Button size="lg" className="h-14 rounded-full px-8 text-base font-medium glow-blue">
                  Take Your First Exam
                  <ArrowRight className="ml-2 h-5 w-5" />
                </Button>
              </Link>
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

        {/* ===== CONTAINER SCROLL + EXAM PREVIEW ===== */}
        <section className="py-16 md:py-32 relative">
          <ContainerScroll
            titleComponent={
              <div className="text-center">
                <span className="text-primary font-medium mb-4 block text-sm tracking-wide uppercase">
                  Live Demo
                </span>
                <h2
                  className="text-3xl md:text-5xl font-bold tracking-tight"
                  style={{ fontFamily: "'Clash Display', sans-serif" }}
                >
                  Your AI Agent Examiner,{" "}
                  <span className="text-primary">Live</span>
                </h2>
              </div>
            }
          >
            <GeneralExamPreview />
          </ContainerScroll>
        </section>

        {/* ===== BACKED BY ===== */}
        <section className="pb-16 -mt-8 relative">
          <div className="container mx-auto px-6">
            <motion.div
              className="flex flex-col items-center gap-4"
              initial={{ opacity: 0 }}
              whileInView={{ opacity: 1 }}
              viewport={{ once: true }}
              transition={{ duration: 0.8 }}
            >
              <p className="text-sm text-muted-foreground/80 uppercase tracking-[0.2em]">Backed by</p>
              <div className="flex items-center justify-center gap-4 md:gap-0">
                <div className="flex items-center justify-center gap-1.5 md:gap-2.5 md:w-40 opacity-70 hover:opacity-100 transition-opacity">
                  <svg className="w-5 h-5 md:w-6 md:h-6 shrink-0 fill-foreground/70" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path d="M11.203 24H1.517a.364.364 0 0 1-.258-.62l6.239-6.275a.366.366 0 0 1 .259-.108h3.52c2.723 0 5.025-2.127 5.107-4.845a5.004 5.004 0 0 0-4.999-5.148H7.613v4.646c0 .2-.164.364-.365.364H.968a.365.365 0 0 1-.363-.364V.364C.605.164.768 0 .969 0h10.416c6.684 0 12.111 5.485 12.01 12.187C23.293 18.77 17.794 24 11.202 24z"/></svg>
                  <span className="text-sm md:text-lg font-semibold text-foreground/70">Deepgram</span>
                </div>
                <div className="w-px h-8 md:h-10 bg-border/50" />
                <div className="flex items-center justify-center gap-1.5 md:gap-2.5 md:w-40 opacity-70 hover:opacity-100 transition-opacity">
                  <svg className="w-5 h-5 md:w-6 md:h-6 shrink-0" fill="#FF4438" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path d="M22.71 13.145c-1.66 2.092-3.452 4.483-7.038 4.483-3.203 0-4.397-2.825-4.48-5.12.701 1.484 2.073 2.685 4.214 2.63 4.117-.133 6.94-3.852 6.94-7.239 0-4.05-3.022-6.972-8.268-6.972-3.752 0-8.4 1.428-11.455 3.685C2.59 6.937 3.885 9.958 4.35 9.626c2.648-1.904 4.748-3.13 6.784-3.744C8.12 9.244.886 17.05 0 18.425c.1 1.261 1.66 4.648 2.424 4.648.232 0 .431-.133.664-.365a100.49 100.49 0 0 0 5.54-6.765c.222 3.104 1.748 6.898 6.014 6.898 3.819 0 7.604-2.756 9.33-8.965.2-.764-.73-1.361-1.261-.73zm-4.349-5.013c0 1.959-1.926 2.922-3.685 2.922-.941 0-1.664-.247-2.235-.568 1.051-1.592 2.092-3.225 3.21-4.973 1.972.334 2.71 1.43 2.71 2.619z"/></svg>
                  <span className="text-sm md:text-lg font-semibold text-foreground/70">Redis</span>
                </div>
                <div className="w-px h-8 md:h-10 bg-border/50" />
                <div className="flex items-center justify-center gap-1.5 md:gap-2.5 md:w-40 opacity-70 hover:opacity-100 transition-opacity">
                  <svg className="w-5 h-5 md:w-6 md:h-6 shrink-0" fill="#4581C3" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path d="M9.629 13.227c-.593 0-1.139.2-1.58.533l-2.892-1.976a2.61 2.61 0 0 0 .101-.711 2.633 2.633 0 0 0-2.629-2.629A2.632 2.632 0 0 0 0 11.073a2.632 2.632 0 0 0 2.629 2.629c.593 0 1.139-.2 1.579-.533L7.1 15.145c-.063.226-.1.465-.1.711 0 .247.037.484.1.711l-2.892 1.976a2.608 2.608 0 0 0-1.579-.533A2.632 2.632 0 0 0 0 20.639a2.632 2.632 0 0 0 2.629 2.629 2.632 2.632 0 0 0 2.629-2.629c0-.247-.037-.485-.101-.711l2.892-1.976c.441.333.987.533 1.58.533a2.633 2.633 0 0 0 2.629-2.629c0-1.45-1.18-2.629-2.629-2.629ZM16.112.732c-4.72 0-7.888 2.748-7.888 8.082v3.802a3.525 3.525 0 0 1 3.071.008v-3.81c0-3.459 1.907-5.237 4.817-5.237s4.817 1.778 4.817 5.237v8.309H24V8.814C24 3.448 20.832.732 16.112.732Z"/></svg>
                  <span className="text-sm md:text-lg font-semibold text-foreground/70">Neo4j</span>
                </div>
              </div>
            </motion.div>
          </div>
        </section>

        {/* ===== EXAM PREP ===== */}
        <section id="exam-prep" className="py-32 relative overflow-hidden">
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
                Pick Your Examination
              </h2>
              <p className="max-w-2xl mx-auto text-lg text-muted-foreground">
                Pre-built question banks or your own materials. Pick your path.
              </p>
            </motion.div>

            <div className="grid grid-cols-1 md:grid-cols-2 gap-6 max-w-4xl mx-auto">
              {/* CLAT Prep Card — Prominent */}
              <motion.div
                initial={{ opacity: 0, y: 30 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.5 }}
              >
                <Link href="/clat" className="block group h-full">
                  <Card className="relative overflow-hidden border-amber-500/30 bg-card/50 backdrop-blur-sm transition-all duration-500 hover:border-amber-500/50 hover:shadow-xl hover:shadow-amber-500/10 h-full">
                    <div className="absolute inset-0 bg-gradient-to-br from-amber-500/10 to-transparent transition-all duration-500 group-hover:from-amber-500/20" />
                    <CardHeader className="relative">
                      <div className="flex items-center justify-between mb-4">
                        <div className="w-14 h-14 rounded-2xl bg-amber-500/10 flex items-center justify-center text-amber-500 transition-transform duration-300 group-hover:scale-110">
                          <Scale className="h-7 w-7" />
                        </div>
                      </div>
                      <CardTitle className="text-2xl tracking-tight">CLAT Prep</CardTitle>
                    </CardHeader>
                    <CardContent className="relative">
                      <p className="text-muted-foreground leading-relaxed mb-6">
                        1,000+ passage-based questions across all 5 CLAT sections. No MCQ guessing. The AI examiner measures whether you actually understood the principle.
                      </p>
                      <div className="grid grid-cols-3 gap-3 mb-6">
                        {[
                          { value: "92K+", label: "Aspirants" },
                          { value: "25", label: "NLUs" },
                          { value: "5", label: "Sections" },
                        ].map((stat) => (
                          <div key={stat.label} className="text-center p-2 rounded-lg bg-amber-500/5 border border-amber-500/10">
                            <div className="text-sm font-bold text-amber-600">{stat.value}</div>
                            <div className="text-[11px] text-muted-foreground">{stat.label}</div>
                          </div>
                        ))}
                      </div>
                      <span className="inline-flex items-center gap-2 text-amber-600 font-medium group-hover:gap-3 transition-all">
                        Explore CLAT Prep <ArrowRight className="h-4 w-4" />
                      </span>
                    </CardContent>
                  </Card>
                </Link>
              </motion.div>

              {/* Upload Your Own Card */}
              <motion.div
                initial={{ opacity: 0, y: 30 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.5, delay: 0.1 }}
              >
                <Link href="/clat/beta" className="block group h-full">
                  <Card className="relative overflow-hidden border-primary/20 bg-card/50 backdrop-blur-sm transition-all duration-500 hover:border-primary/40 hover:shadow-xl hover:shadow-primary/10 h-full">
                    <div className="absolute inset-0 bg-gradient-to-br from-primary/5 to-transparent transition-all duration-500 group-hover:from-primary/10" />
                    <CardHeader className="relative">
                      <div className="mb-4 w-14 h-14 rounded-2xl bg-primary/10 flex items-center justify-center text-primary transition-transform duration-300 group-hover:scale-110">
                        <Upload className="h-7 w-7" />
                      </div>
                      <CardTitle className="text-2xl tracking-tight">Upload Your Own</CardTitle>
                    </CardHeader>
                    <CardContent className="relative">
                      <p className="text-muted-foreground leading-relaxed mb-6">
                        Upload your PDFs, textbook chapters, or handwritten notes. VOXAM extracts
                        concepts, generates questions, and measures your understanding by voice, for any subject.
                      </p>
                      <div className="space-y-3 mb-6">
                        {[
                          "Works with any subject or textbook",
                          "AI generates questions from your material",
                          "Knowledge graph tracks every concept",
                        ].map((item) => (
                          <div key={item} className="flex items-start gap-2.5 text-sm text-muted-foreground">
                            <Check className="h-4 w-4 text-primary shrink-0 mt-0.5" />
                            {item}
                          </div>
                        ))}
                      </div>
                      <span className="inline-flex items-center gap-2 text-primary font-medium group-hover:gap-3 transition-all">
                        Get Started <ArrowRight className="h-4 w-4" />
                      </span>
                    </CardContent>
                  </Card>
                </Link>
              </motion.div>
            </div>
          </div>
        </section>

        {/* ===== FEATURES BENTO ===== */}
        <GeneralFeaturesBento />

        {/* ===== HOW IT WORKS (FeatureSteps Carousel) ===== */}
        <section id="how-it-works">
          <FeatureSteps
            features={[
              {
                step: "Step 1",
                title: "Upload Your Notes",
                content: "PDFs, textbooks, handwritten notes. AI extracts concepts and builds your knowledge graph. No manual setup required.",
              },
              {
                step: "Step 2",
                title: "Face the Examination",
                content: "Questions and images appear on screen. Explain your answer out loud. The AI listens, follows up, and adapts in real time.",
              },
              {
                step: "Step 3",
                title: "See Exactly Where You Stand",
                content: "Track what you know, what's fading, and what to revisit next. Every exam makes the next one smarter.",
              },
            ]}
            title="How It Works"
            autoPlayInterval={5000}
            variant="light"
          />
        </section>

        {/* ===== MASTERY SYSTEM ===== */}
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
                  Your Understanding, Measured
                </h2>
                <p className="text-lg text-muted-foreground mb-10 leading-relaxed">
                  Not a generic test. An examiner with memory. VOXAM models YOUR knowledge graph, tracks YOUR forgetting curves, and calibrates every session to YOUR capability profile. Every exam builds on the last.
                </p>

                <div className="space-y-4">
                  {[
                    {
                      title: "Forgetting Curves",
                      desc: "Models YOUR decay rates and re-examines before concepts slip. Not generic intervals. Personalized to how you forget.",
                      Icon: TrendingDown,
                      color: "text-amber-500",
                      bg: "bg-amber-500/20"
                    },
                    {
                      title: "Prerequisite Gaps",
                      desc: "Traces YOUR dependency graph to find the root gap. Struggling with Kirchhoff's Laws? Maybe because Ohm's Law isn't solid yet.",
                      Icon: GitBranch,
                      color: "text-purple-500",
                      bg: "bg-purple-500/20"
                    },
                    {
                      title: "Adaptive Exams",
                      desc: "Calibrated to YOUR capability profile. Pushes harder where you're weak, moves fast where you're strong.",
                      Icon: Target,
                      color: "text-primary",
                      bg: "bg-primary/20"
                    }
                  ].map((item, i) => (
                    <motion.div
                      key={i}
                      className="flex items-start gap-4 p-5 rounded-none bg-card/50 border border-border/50 backdrop-blur-sm"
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

        {/* ===== MULTILINGUAL ===== */}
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
                  Get Examined in Your Language
                </h2>
                <p className="text-lg text-muted-foreground mb-10 leading-relaxed">
                  Speak in the language you think in. VOXAM understands and responds in
                  multiple Indian languages, so language is never a barrier to proving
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
                        desc: "Answer in Hindi, Tamil, or English. However you naturally think",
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

        {/* ===== TRUST BADGES ===== */}

        {/* ===== PRICING ===== */}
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

        {/* ===== FAQ ===== */}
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
                  answer: "Any subject you can upload notes for: medicine, engineering, law, sciences, humanities, and more. If you can study it, VOXAM can examine you on it."
                },
                {
                  question: "What document types are supported?",
                  answer: "We support PDF files and images (JPG, PNG). Upload lecture slides, textbook chapters, handwritten notes. If it's readable, we can process it."
                },
                {
                  question: "What if I don't want to talk?",
                  answer: "Use chat mode instead. Same AI, same depth. Just text-based. Ask questions, get explanations, and explore concepts at your own pace."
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
                    <summary className="flex cursor-pointer items-center justify-between rounded-none bg-card/80 border border-border/50 p-6 transition-colors hover:border-primary/30">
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

        {/* ===== CTA ===== */}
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
                Stop Guessing.
                <br />
                <span className="text-gradient">Start Knowing.</span>
              </h2>
              <p className="text-lg text-muted-foreground mb-10 leading-relaxed">
                Upload your notes. Get examined. Know exactly where you stand.
              </p>
              <Link href="/clat/beta">
                <Button size="lg" className="h-14 rounded-full px-10 text-base font-medium glow-blue">
                  Take Your First Exam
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
                <span className="text-xl font-bold tracking-tight" style={{ fontFamily: "'Clash Display', sans-serif" }}>VOXAM</span>
              </Link>
              <p className="text-sm text-muted-foreground leading-relaxed">
                AI-powered voice examination. Know what you actually understand.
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
              <h3 className="font-semibold mb-4">Exam Prep</h3>
              <ul className="space-y-3 text-sm text-muted-foreground">
                <li><Link href="/clat" className="text-amber-600 hover:text-amber-500 transition-colors">CLAT Prep</Link></li>
                <li><Link href="/blog" className="hover:text-foreground transition-colors">Blog</Link></li>
                <li><Link href="/about" className="hover:text-foreground transition-colors">About</Link></li>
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
                <li className="flex gap-3 pt-1">
                  <a href="https://linkedin.com/in/vasanthan-arutselvan" target="_blank" rel="noopener noreferrer" className="hover:text-foreground transition-colors" aria-label="Personal LinkedIn">
                    <Linkedin className="h-4 w-4" />
                  </a>
                  <a href="https://linkedin.com/company/112977244" target="_blank" rel="noopener noreferrer" className="hover:text-foreground transition-colors" aria-label="Company LinkedIn">
                    <Linkedin className="h-4 w-4" />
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
