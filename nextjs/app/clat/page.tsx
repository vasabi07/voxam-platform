"use client"

import Link from "next/link"
import Image from "next/image"
import { motion, useScroll, useTransform } from "motion/react"
import { useRef } from "react"
import { Button } from "@/components/ui/button"
import { Card, CardContent, CardHeader, CardTitle } from "@/components/ui/card"
import { MeshGradientBg } from "@/components/ui/mesh-gradient-bg"
import { ContainerScroll } from "@/components/ui/container-scroll"
import { ExamPreview } from "@/components/clat/exam-preview"
import { FeaturesBento } from "@/components/clat/features-bento"
import { FeatureSteps } from "@/components/clat/feature-steps"
import {
  Scale,
  ArrowRight,
  Check,
  Sparkles,
  BarChart3,
  Lightbulb,
  Mic,
  Brain,
  Newspaper,
  TrendingUp,
  Users,
  Clock,
  MessageSquare,
  Target,
  Zap,
  TrendingDown,
  GitBranch,
  Share2,
  FileText,
  CheckCircle,
  AlertTriangle,
  Linkedin,
} from "lucide-react"

export default function CLATPage() {
  return (
    <div className="min-h-screen bg-black text-white overflow-x-hidden">
      {/* Mesh Gradient Background */}
      <MeshGradientBg
        colors={["#000000", "#1a0f00", "#3d2200", "#f59e0b"]}
        speed={0.3}
        distortion={0.6}
        swirl={0.5}
        veilClassName="bg-black/30"
      />

      {/* Header */}
      <header className="fixed top-0 z-50 w-full">
        <div className="absolute inset-0 bg-black/60 backdrop-blur-xl border-b border-white/10" />
        <div className="relative container mx-auto flex h-20 items-center justify-between px-6">
          <Link href="/" className="flex items-center gap-2 group">
            <span className="text-2xl font-bold tracking-tight text-white" style={{ fontFamily: "'Clash Display', sans-serif" }}>VOXAM</span>
          </Link>

          <div className="flex items-center gap-4">
            <Link href="/clat/beta">
              <Button className="rounded-full px-4 sm:px-6 h-10 sm:h-11 text-sm font-medium bg-amber-500 hover:bg-amber-600 text-black">
                <span className="hidden sm:inline">Start CLAT Exam</span>
                <span className="sm:hidden">Start Exam</span>
                <ArrowRight className="ml-1.5 h-4 w-4" />
              </Button>
            </Link>
          </div>
        </div>
      </header>

      <main>
        {/* ===== HERO ===== */}
        <section className="relative min-h-screen flex items-center justify-center pt-20">
          <div className="relative container mx-auto px-6 text-center py-20">
            <motion.div
              initial={{ opacity: 0, y: 30 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.2 }}
            >
              <span className="inline-flex items-center gap-2 px-4 py-2 rounded-full bg-amber-500/15 border border-amber-500/30 text-sm font-medium text-amber-400 mb-8">
                <Scale className="h-4 w-4" />
                AI Examination Platform
              </span>
            </motion.div>

            <motion.h1
              className="text-4xl sm:text-5xl md:text-6xl lg:text-7xl font-bold tracking-tight leading-[1.05] mb-8"
              style={{ fontFamily: "'Clash Display', sans-serif" }}
              initial={{ opacity: 0, y: 30 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.4 }}
            >
              CLAT Tests Reasoning.
              <br />
              <span className="text-amber-400">So Does VOXAM.</span>
            </motion.h1>

            <motion.p
              className="max-w-2xl mx-auto text-xl md:text-2xl text-white/80 font-medium mb-4"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.6 }}
            >
              The first AI that examines your legal reasoning, not your memory.
            </motion.p>

            <motion.p
              className="max-w-2xl mx-auto text-base text-amber-400/80 font-medium mb-4"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.65 }}
            >
              And it remembers where your reasoning broke last time.
            </motion.p>

            <motion.p
              className="max-w-2xl mx-auto text-lg text-white/50 leading-relaxed mb-10"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.7 }}
            >
              CLAT gives you 20,000 words in 120 minutes. You can&apos;t pattern-match your way through.{" "}
              VOXAM makes you articulate, apply, and defend. The way the exam demands.
            </motion.p>

            <motion.div
              className="flex flex-col sm:flex-row items-center justify-center gap-4 mb-16"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 0.8 }}
            >
              <Link href="/clat/beta">
                <Button size="lg" className="h-14 rounded-full px-10 text-base font-semibold bg-amber-500 hover:bg-amber-600 text-black">
                  Take Your First Exam
                  <ArrowRight className="ml-2 h-5 w-5" />
                </Button>
              </Link>
              <span className="text-sm text-white/40">15 minutes free. No card required.</span>
            </motion.div>

            {/* Hero Stats Bar */}
            <motion.div
              className="flex flex-wrap items-center justify-center gap-6 sm:gap-10 text-center"
              initial={{ opacity: 0, y: 20 }}
              animate={{ opacity: 1, y: 0 }}
              transition={{ duration: 0.8, delay: 1.0 }}
            >
              {[
                { value: "20,000", label: "Words per paper" },
                { value: "120", label: "Minutes" },
                { value: "20:1", label: "Competition ratio" },
                { value: "₹4,999", label: "Until CLAT 2027" },
              ].map((stat) => (
                <div key={stat.label}>
                  <div className="text-2xl sm:text-3xl font-bold text-amber-400">{stat.value}</div>
                  <div className="text-xs sm:text-sm text-white/40 mt-1">{stat.label}</div>
                </div>
              ))}
            </motion.div>
          </div>
        </section>

        {/* ===== PRODUCT PREVIEW (ContainerScroll) ===== */}
        <section className="py-16 md:py-32 relative">
          <ContainerScroll
            titleComponent={
              <div className="text-center">
                <span className="text-amber-400 font-medium mb-4 block text-sm tracking-wide uppercase">
                  See How It Works
                </span>
                <h2
                  className="text-3xl md:text-5xl font-bold tracking-tight"
                  style={{ fontFamily: "'Clash Display', sans-serif" }}
                >
                  Your AI Agent Examiner,{" "}
                  <span className="text-amber-400">Live</span>
                </h2>
              </div>
            }
          >
            <ExamPreview />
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
              <p className="text-sm text-white/50 uppercase tracking-[0.2em]">Backed by</p>
              <div className="flex items-center justify-center gap-4 md:gap-0">
                <div className="flex items-center justify-center gap-1.5 md:gap-2.5 md:w-40 opacity-60 hover:opacity-90 transition-opacity">
                  <svg className="w-5 h-5 md:w-6 md:h-6 shrink-0 fill-white/80" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path d="M11.203 24H1.517a.364.364 0 0 1-.258-.62l6.239-6.275a.366.366 0 0 1 .259-.108h3.52c2.723 0 5.025-2.127 5.107-4.845a5.004 5.004 0 0 0-4.999-5.148H7.613v4.646c0 .2-.164.364-.365.364H.968a.365.365 0 0 1-.363-.364V.364C.605.164.768 0 .969 0h10.416c6.684 0 12.111 5.485 12.01 12.187C23.293 18.77 17.794 24 11.202 24z"/></svg>
                  <span className="text-sm md:text-lg font-semibold text-white/80">Deepgram</span>
                </div>
                <div className="w-px h-8 md:h-10 bg-white/20" />
                <div className="flex items-center justify-center gap-1.5 md:gap-2.5 md:w-40 opacity-60 hover:opacity-90 transition-opacity">
                  <svg className="w-5 h-5 md:w-6 md:h-6 shrink-0" fill="#FF4438" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path d="M22.71 13.145c-1.66 2.092-3.452 4.483-7.038 4.483-3.203 0-4.397-2.825-4.48-5.12.701 1.484 2.073 2.685 4.214 2.63 4.117-.133 6.94-3.852 6.94-7.239 0-4.05-3.022-6.972-8.268-6.972-3.752 0-8.4 1.428-11.455 3.685C2.59 6.937 3.885 9.958 4.35 9.626c2.648-1.904 4.748-3.13 6.784-3.744C8.12 9.244.886 17.05 0 18.425c.1 1.261 1.66 4.648 2.424 4.648.232 0 .431-.133.664-.365a100.49 100.49 0 0 0 5.54-6.765c.222 3.104 1.748 6.898 6.014 6.898 3.819 0 7.604-2.756 9.33-8.965.2-.764-.73-1.361-1.261-.73zm-4.349-5.013c0 1.959-1.926 2.922-3.685 2.922-.941 0-1.664-.247-2.235-.568 1.051-1.592 2.092-3.225 3.21-4.973 1.972.334 2.71 1.43 2.71 2.619z"/></svg>
                  <span className="text-sm md:text-lg font-semibold text-white/80">Redis</span>
                </div>
                <div className="w-px h-8 md:h-10 bg-white/20" />
                <div className="flex items-center justify-center gap-1.5 md:gap-2.5 md:w-40 opacity-60 hover:opacity-90 transition-opacity">
                  <svg className="w-5 h-5 md:w-6 md:h-6 shrink-0" fill="#4581C3" viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path d="M9.629 13.227c-.593 0-1.139.2-1.58.533l-2.892-1.976a2.61 2.61 0 0 0 .101-.711 2.633 2.633 0 0 0-2.629-2.629A2.632 2.632 0 0 0 0 11.073a2.632 2.632 0 0 0 2.629 2.629c.593 0 1.139-.2 1.579-.533L7.1 15.145c-.063.226-.1.465-.1.711 0 .247.037.484.1.711l-2.892 1.976a2.608 2.608 0 0 0-1.579-.533A2.632 2.632 0 0 0 0 20.639a2.632 2.632 0 0 0 2.629 2.629 2.632 2.632 0 0 0 2.629-2.629c0-.247-.037-.485-.101-.711l2.892-1.976c.441.333.987.533 1.58.533a2.633 2.633 0 0 0 2.629-2.629c0-1.45-1.18-2.629-2.629-2.629ZM16.112.732c-4.72 0-7.888 2.748-7.888 8.082v3.802a3.525 3.525 0 0 1 3.071.008v-3.81c0-3.459 1.907-5.237 4.817-5.237s4.817 1.778 4.817 5.237v8.309H24V8.814C24 3.448 20.832.732 16.112.732Z"/></svg>
                  <span className="text-sm md:text-lg font-semibold text-white/80">Neo4j</span>
                </div>
              </div>
            </motion.div>
          </div>
        </section>

        {/* ===== WHY VOICE FOR LAW ===== */}
        <section className="py-24 relative">
          <div className="container mx-auto px-6">
            <motion.div
              className="max-w-5xl mx-auto"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <div className="rounded-3xl border border-amber-500/20 bg-white/5 backdrop-blur-sm overflow-hidden p-8 md:p-14">
                <div className="flex flex-col md:flex-row items-start gap-8">
                  <div className="w-16 h-16 rounded-2xl bg-amber-500/20 flex items-center justify-center shrink-0">
                    <Scale className="h-8 w-8 text-white" />
                  </div>
                  <div>
                    <h2 className="text-3xl md:text-4xl font-bold mb-6" style={{ fontFamily: "'Clash Display', sans-serif" }}>
                      Why Voice Examination for CLAT?
                    </h2>
                    <p className="text-lg text-white/70 leading-relaxed mb-4">
                      CLAT gives you a passage, a legal principle, and a fact pattern. Then it asks: <span className="text-amber-400 font-medium">do you actually understand what you just read?</span>
                      MCQs let you guess. Voice examination doesn&apos;t. You have to articulate the principle, apply it, and defend your reasoning.
                    </p>
                    <p className="text-base text-white/50 leading-relaxed mb-8">
                      The students who can explain their answer are the ones who understood the passage. VOXAM measures that.
                    </p>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                      {[
                        { label: "Apply", desc: "Map the legal principle to the fact pattern" },
                        { label: "Reason", desc: "Articulate why one answer is correct" },
                        { label: "Defend", desc: "Handle follow-ups that twist the facts" },
                      ].map((item) => (
                        <div key={item.label} className="p-4 rounded-xl bg-white/10 border border-white/10">
                          <div className="font-semibold text-amber-400 mb-1">{item.label}</div>
                          <div className="text-sm text-white/50">{item.desc}</div>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            </motion.div>
          </div>
        </section>

        {/* ===== FEATURES BENTO ===== */}
        <FeaturesBento />

        {/* ===== HOW CLAT PREP WORKS ===== */}
        <FeatureSteps
          features={[
            {
              step: "Step 1",
              title: "Read the Passage",
              content: "Real CLAT-format passages with a legal principle and fact scenario. Read at your own pace, just like the actual exam.",
            },
            {
              step: "Step 2",
              title: "Explain Your Reasoning",
              content: "The AI examiner asks questions from the passage. Explain your reasoning out loud. No hiding behind option elimination.",
            },
            {
              step: "Step 3",
              title: "Get Challenged",
              content: "AI follow-ups twist the facts. \"What if she lied about her age?\" Tests whether you actually understood the principle.",
            },
            {
              step: "Step 4",
              title: "Know Where You Stand",
              content: "See exactly where you're strong and weak across Constitutional Law, Torts, Contracts, Criminal Law, and current legislation.",
            },
          ]}
          title="How the Examination Works"
          autoPlayInterval={5000}
        />

        {/* ===== MASTERY SYSTEM ===== */}
        <section className="py-24 relative overflow-hidden">
          <div className="container mx-auto px-6">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-16 items-center max-w-6xl mx-auto">
              <motion.div
                initial={{ opacity: 0, x: -40 }}
                whileInView={{ opacity: 1, x: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.6 }}
              >
                <span className="text-amber-400 font-medium mb-4 block text-sm tracking-wide uppercase">Mastery System</span>
                <h2 className="text-4xl md:text-5xl font-bold tracking-tight mb-6" style={{ fontFamily: "'Clash Display', sans-serif" }}>
                  Your Legal Reasoning, Measured
                </h2>
                <p className="text-lg text-white/50 mb-10 leading-relaxed">
                  Not a generic mock test. An examiner with memory. VOXAM models your knowledge graph, tracks every CLAT concept, and calibrates every session to your capability profile. Every exam builds on the last.
                </p>

                <div className="space-y-4">
                  {[
                    {
                      title: "Forgetting Curves",
                      desc: "Models YOUR decay rates and re-examines before concepts slip. Not generic intervals. Personalized to how you forget.",
                      Icon: TrendingDown,
                    },
                    {
                      title: "Prerequisite Gaps",
                      desc: "Traces YOUR dependency graph to find the root gap. Struggling with Torts? Maybe Contract basics aren't solid yet.",
                      Icon: GitBranch,
                    },
                    {
                      title: "Adaptive Exams",
                      desc: "Calibrated to YOUR capability profile. Pushes harder where you're weak, moves fast where you're strong.",
                      Icon: Target,
                    },
                  ].map((item, i) => (
                    <motion.div
                      key={i}
                      className="flex items-start gap-4 p-5 rounded-2xl bg-white/5 border border-white/10 backdrop-blur-sm"
                      initial={{ opacity: 0, x: -20 }}
                      whileInView={{ opacity: 1, x: 0 }}
                      viewport={{ once: true }}
                      transition={{ duration: 0.4, delay: i * 0.1 }}
                    >
                      <div className="w-10 h-10 rounded-xl bg-white/10 flex items-center justify-center shrink-0">
                        <item.Icon className="h-5 w-5 text-white" />
                      </div>
                      <div>
                        <h3 className="font-semibold text-lg mb-1">{item.title}</h3>
                        <p className="text-white/50">{item.desc}</p>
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
                <div className="rounded-2xl border border-amber-500/20 bg-white/5 backdrop-blur-xl overflow-hidden">
                  <div className="p-6 border-b border-white/10">
                    <div className="flex items-center gap-3">
                      <Share2 className="h-5 w-5 text-white" />
                      <span className="font-semibold">Mastery Overview</span>
                    </div>
                  </div>
                  <div className="p-6 space-y-5">
                    {[
                      { concept: "Contract Law", mastery: 92, trend: "stable", lastReview: "2d ago", color: "bg-emerald-500" },
                      { concept: "Tort Law", mastery: 64, trend: "decaying", lastReview: "12d ago", color: "bg-amber-500" },
                      { concept: "Constitutional Rights", mastery: 38, trend: "decaying", lastReview: "21d ago", color: "bg-red-500" },
                      { concept: "Criminal Law", mastery: 85, trend: "improving", lastReview: "3d ago", color: "bg-emerald-500" },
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
                          <span className="font-medium text-white/80">{item.concept}</span>
                          <div className="flex items-center gap-2">
                            <span className={`text-xs px-2 py-0.5 rounded-full ${
                              item.trend === "stable" ? "bg-emerald-500/10 text-emerald-400" :
                              item.trend === "improving" ? "bg-blue-500/10 text-blue-400" :
                              "bg-amber-500/10 text-amber-400"
                            }`}>
                              {item.trend === "decaying" ? `fading · ${item.lastReview}` : item.lastReview}
                            </span>
                            <span className="text-white/50 font-medium">{item.mastery}%</span>
                          </div>
                        </div>
                        <div className="h-2 w-full rounded-full bg-white/10 overflow-hidden">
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
                    <div className="pt-3 border-t border-white/10">
                      <div className="flex items-center gap-2 text-xs text-white/40">
                        <TrendingDown className="h-3.5 w-3.5 text-amber-400" />
                        <span>2 topics need review before they slip</span>
                      </div>
                    </div>
                  </div>
                </div>
              </motion.div>
            </div>
          </div>
        </section>

        {/* ===== AN EXAMINER THAT LEARNS YOU ===== */}
        <section className="py-24 relative">
          <div className="container mx-auto px-6">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-amber-400 font-medium mb-4 block text-sm tracking-wide uppercase">Long-Term Memory</span>
              <h2 className="text-4xl md:text-5xl font-bold tracking-tight" style={{ fontFamily: "'Clash Display', sans-serif" }}>
                An Examiner That{" "}
                <span className="text-amber-400">Learns You</span>
              </h2>
            </motion.div>

            <div className="max-w-2xl mx-auto">
              {[
                {
                  exam: "1",
                  text: "The AI discovers you're strong on Contract Law but weak on Torts.",
                },
                {
                  exam: "3",
                  text: "It probes harder on Tort negligence, the exact concept you struggled with.",
                },
                {
                  exam: "5",
                  text: "It notices your Constitutional Law knowledge is fading and re-examines before you forget.",
                },
              ].map((item, i) => (
                <motion.div
                  key={item.exam}
                  className="flex gap-6 mb-8 last:mb-0"
                  initial={{ opacity: 0, x: -20 }}
                  whileInView={{ opacity: 1, x: 0 }}
                  viewport={{ once: true }}
                  transition={{ duration: 0.4, delay: i * 0.15 }}
                >
                  {/* Timeline line + badge */}
                  <div className="flex flex-col items-center">
                    <div className="w-10 h-10 rounded-full bg-amber-500/20 border-2 border-amber-500/50 flex items-center justify-center shrink-0">
                      <span className="text-sm font-bold text-amber-400">{item.exam}</span>
                    </div>
                    {i < 2 && <div className="w-px flex-1 bg-amber-500/20 mt-2" />}
                  </div>
                  {/* Content */}
                  <div className="pb-8">
                    <span className="text-xs font-medium text-amber-400/60 uppercase tracking-wide">Exam {item.exam}</span>
                    <p className="text-lg text-white/70 mt-1">{item.text}</p>
                  </div>
                </motion.div>
              ))}

              <motion.p
                className="text-center text-white/40 italic mt-8 text-base"
                initial={{ opacity: 0 }}
                whileInView={{ opacity: 1 }}
                viewport={{ once: true }}
                transition={{ duration: 0.5, delay: 0.5 }}
              >
                Every other platform resets between sessions. VOXAM compounds.
              </motion.p>
            </div>
          </div>
        </section>

        {/* ===== CORRECTION REPORTS ===== */}
        <section className="py-24 relative">
          <div className="container mx-auto px-6">
            <div className="grid grid-cols-1 lg:grid-cols-2 gap-16 items-center max-w-6xl mx-auto">
              {/* Report Preview */}
              <motion.div
                className="relative order-2 lg:order-1"
                initial={{ opacity: 0, x: -40 }}
                whileInView={{ opacity: 1, x: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.6 }}
              >
                <div className="rounded-2xl border border-amber-500/20 bg-white/5 backdrop-blur-xl overflow-hidden">
                  <div className="p-6 border-b border-white/10">
                    <div className="flex items-center justify-between">
                      <div className="flex items-center gap-3">
                        <FileText className="h-5 w-5 text-white" />
                        <span className="font-semibold">Correction Report</span>
                      </div>
                      <span className="text-xs text-white/40">Legal Reasoning · 12 min session</span>
                    </div>
                  </div>
                  <div className="p-6 space-y-4">
                    {/* Score */}
                    <div className="flex items-center gap-4 p-4 rounded-xl bg-white/5">
                      <div className="text-3xl font-bold text-emerald-400">7/10</div>
                      <div>
                        <div className="text-sm font-medium text-white/80">Overall Score</div>
                        <div className="text-xs text-white/40">Above average for this section</div>
                      </div>
                    </div>

                    {/* Strengths */}
                    <div className="p-4 rounded-xl bg-emerald-500/5 border border-emerald-500/10">
                      <div className="flex items-center gap-2 mb-2">
                        <CheckCircle className="h-4 w-4 text-emerald-400" />
                        <span className="text-sm font-medium text-emerald-400">Strengths</span>
                      </div>
                      <ul className="space-y-1 text-sm text-white/60">
                        <li>Correctly identified invitation to treat vs offer</li>
                        <li>Strong grasp of mens rea in criminal scenarios</li>
                      </ul>
                    </div>

                    {/* Areas to Improve */}
                    <div className="p-4 rounded-xl bg-amber-500/5 border border-amber-500/10">
                      <div className="flex items-center gap-2 mb-2">
                        <AlertTriangle className="h-4 w-4 text-amber-400" />
                        <span className="text-sm font-medium text-amber-400">Needs Work</span>
                      </div>
                      <ul className="space-y-1 text-sm text-white/60">
                        <li>Could not cite Pharmaceutical Society v Boots</li>
                        <li>Confused strict liability with absolute liability</li>
                      </ul>
                    </div>

                    {/* Next Steps */}
                    <div className="pt-3 border-t border-white/10 text-xs text-white/40">
                      Recommended: Revisit Tort Law: Strict Liability vs Absolute Liability
                    </div>
                  </div>
                </div>
              </motion.div>

              {/* Text */}
              <motion.div
                className="order-1 lg:order-2"
                initial={{ opacity: 0, x: 40 }}
                whileInView={{ opacity: 1, x: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.6 }}
              >
                <span className="text-amber-400 font-medium mb-4 block text-sm tracking-wide uppercase">After Every Examination</span>
                <h2 className="text-4xl md:text-5xl font-bold tracking-tight mb-6" style={{ fontFamily: "'Clash Display', sans-serif" }}>
                  Know Exactly Where You Stand
                </h2>
                <p className="text-lg text-white/50 mb-8 leading-relaxed">
                  Every examination ends with a detailed correction report.
                  What you got right, what you missed, and exactly what to revisit next.
                </p>

                <div className="space-y-4">
                  {[
                    "Scored breakdown per question with AI reasoning",
                    "Strengths and weaknesses identified per session",
                    "Case references and legal principles you missed",
                    "Personalized next-step recommendations",
                    "Track improvement across sessions over time",
                  ].map((item) => (
                    <div key={item} className="flex items-start gap-3">
                      <Check className="h-5 w-5 text-amber-400 shrink-0 mt-0.5" />
                      <span className="text-white/60">{item}</span>
                    </div>
                  ))}
                </div>
              </motion.div>
            </div>
          </div>
        </section>

        {/* ===== VOXAM VS OTHERS ===== */}
        <section className="py-24 relative">
          <div className="container mx-auto px-6">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-amber-400 font-medium mb-4 block text-sm tracking-wide uppercase">Examination vs. Memorization</span>
              <h2 className="text-4xl md:text-5xl font-bold tracking-tight" style={{ fontFamily: "'Clash Display', sans-serif" }}>
                Why Assessment Beats Passive Prep
              </h2>
            </motion.div>

            <div className="max-w-4xl mx-auto">
              <motion.div
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.5 }}
              >
                <div className="rounded-2xl border border-white/10 bg-white/5 backdrop-blur-sm overflow-hidden">
                  <div className="overflow-x-auto">
                    <table className="w-full">
                      <thead>
                        <tr className="border-b border-white/10">
                          <th className="text-left p-5 font-semibold text-white/60">What You&apos;re Doing</th>
                          <th className="text-left p-5 font-semibold text-white/40">Why It Fails</th>
                          <th className="text-left p-5 font-semibold text-amber-400">What VOXAM Does</th>
                        </tr>
                      </thead>
                      <tbody>
                        {[
                          { option: "Video lectures", problem: "You watch. You nod. You forget.", voxam: "You explain. You get challenged. You remember." },
                          { option: "MCQ mocks", problem: "You eliminate options. You never explain why.", voxam: "You articulate the principle. The AI verifies." },
                          { option: "Coaching", problem: "One teacher, 200 students. No individual assessment.", voxam: "AI examiner calibrated to you. ₹4,999." },
                          { option: "Self-study", problem: "You re-read. You highlight. You feel ready. You're not.", voxam: "VOXAM measures whether you actually understood it." },
                          { option: "ChatGPT", problem: "You ask, it answers. No examination.", voxam: "It asks, you answer. Real assessment." },
                          { option: "Other AI tools", problem: "Every session starts from zero. No memory.", voxam: "Remembers your mastery across sessions. Gets harder where you're weak." },
                        ].map((row, i) => (
                          <tr key={i} className="border-b border-white/5 last:border-0">
                            <td className="p-5 font-medium text-white/80">{row.option}</td>
                            <td className="p-5 text-white/40">{row.problem}</td>
                            <td className="p-5 text-amber-400 font-medium">{row.voxam}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                </div>
              </motion.div>
            </div>
          </div>
        </section>

        {/* ===== PRICING ===== */}
        <section className="py-24 relative">
          <div className="container mx-auto px-6">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-amber-400 font-medium mb-4 block text-sm tracking-wide uppercase">Pricing</span>
              <h2 className="text-4xl md:text-5xl font-bold tracking-tight" style={{ fontFamily: "'Clash Display', sans-serif" }}>
                One Plan. Everything Included.
              </h2>
              <p className="max-w-xl mx-auto text-lg text-white/50 mt-6">
                Pay once, get examined until CLAT 2027. No subscriptions.
              </p>
            </motion.div>

            <div className="grid grid-cols-1 md:grid-cols-3 gap-6 max-w-5xl mx-auto items-stretch">
              {/* Single Exam Card */}
              <motion.div
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.5 }}
                className="flex"
              >
                <div className="rounded-2xl border border-white/10 bg-white/5 backdrop-blur-sm p-6 flex flex-col w-full">
                  <div className="text-center mb-6">
                    <div className="w-12 h-12 rounded-xl bg-amber-500/20 flex items-center justify-center mx-auto mb-4">
                      <Sparkles className="h-6 w-6 text-amber-400" />
                    </div>
                    <h3 className="text-lg font-bold mb-1">Single Exam</h3>
                    <p className="text-white/40 text-sm mb-4">Try before you commit</p>
                    <div className="mb-1">
                      <span className="text-white/30 line-through text-lg">₹249</span>
                    </div>
                    <div>
                      <span className="text-4xl font-bold text-white">₹149</span>
                      <span className="text-white/40 text-sm"> early bird</span>
                    </div>
                  </div>
                  <div className="space-y-3 text-left mb-6">
                    {[
                      "1 full exam session (15 questions)",
                      "Detailed correction report",
                      "30 min voice time included",
                    ].map((item) => (
                      <div key={item} className="flex items-start gap-2.5 text-sm text-white/50">
                        <Check className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
                        {item}
                      </div>
                    ))}
                  </div>
                  <div className="mt-auto">
                    <Link href="/clat/beta" className="block">
                      <Button className="w-full rounded-full h-11 font-semibold bg-white/10 hover:bg-white/20 text-white border border-white/10">
                        Try One Exam
                      </Button>
                    </Link>
                  </div>
                </div>
              </motion.div>

              {/* Full Plan — Prominent */}
              <motion.div
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.5, delay: 0.1 }}
                className="flex"
              >
                <div className="rounded-2xl border-2 border-amber-500/40 bg-white/5 backdrop-blur-sm p-6 relative flex flex-col w-full">
                  <div className="absolute -top-3 left-1/2 -translate-x-1/2">
                    <span className="px-3 py-1 rounded-full bg-amber-500 text-black text-xs font-bold">Most Popular</span>
                  </div>
                  <div className="text-center mb-6">
                    <div className="inline-flex items-center gap-2 px-3 py-1.5 rounded-full bg-amber-500/15 border border-amber-500/30 text-xs font-medium text-amber-400 mb-3">
                      <Zap className="h-3.5 w-3.5" />
                      CLAT 2027
                    </div>
                    <div className="flex items-baseline justify-center gap-2">
                      <span className="text-4xl font-bold text-white">₹4,999</span>
                      <span className="text-white/40 text-sm">one-time</span>
                    </div>
                    <p className="text-white/40 text-sm mt-1">Valid until CLAT 2027 exam day</p>
                  </div>

                  <div className="space-y-3 text-left mb-6">
                    {[
                      { icon: Mic, text: "300 min voice exam time" },
                      { icon: Target, text: "All 5 CLAT sections" },
                      { icon: Newspaper, text: "Daily GK & Current Affairs" },
                      { icon: Brain, text: "Mastery tracking & knowledge graph" },
                      { icon: BarChart3, text: "Correction reports every session" },
                      { icon: MessageSquare, text: "Unlimited chat assessment" },
                    ].map((item) => (
                      <div key={item.text} className="flex items-start gap-2.5 text-sm text-white/70">
                        <item.icon className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
                        {item.text}
                      </div>
                    ))}
                  </div>

                  <div className="mt-auto">
                    <Link href="/clat/beta" className="block">
                      <Button size="lg" className="w-full rounded-full h-12 text-base font-semibold bg-amber-500 hover:bg-amber-600 text-black">
                        Take Your First Exam
                        <ArrowRight className="ml-2 h-5 w-5" />
                      </Button>
                    </Link>
                    <p className="text-xs text-white/30 text-center mt-3">15 minutes free trial included</p>
                  </div>
                </div>
              </motion.div>

              {/* Voice Pack Card */}
              <motion.div
                initial={{ opacity: 0, y: 20 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true }}
                transition={{ duration: 0.5, delay: 0.2 }}
                className="flex"
              >
                <div className="rounded-2xl border border-white/10 bg-white/5 backdrop-blur-sm p-6 text-center flex flex-col w-full">
                  <div className="w-12 h-12 rounded-xl bg-amber-500/20 flex items-center justify-center mx-auto mb-4">
                    <Mic className="h-6 w-6 text-amber-400" />
                  </div>
                  <h3 className="text-lg font-bold mb-1">Voice Pack</h3>
                  <p className="text-white/40 text-sm mb-4">Need more voice time?</p>
                  <div className="mb-4">
                    <span className="text-3xl font-bold text-white">₹299</span>
                    <span className="text-white/40 text-sm"> / 100 min</span>
                  </div>
                  <div className="space-y-3 text-left mb-6">
                    {[
                      "Top up anytime",
                      "No expiry",
                      "Works across all sections",
                    ].map((item) => (
                      <div key={item} className="flex items-start gap-2.5 text-sm text-white/50">
                        <Check className="h-4 w-4 text-amber-400 shrink-0 mt-0.5" />
                        {item}
                      </div>
                    ))}
                  </div>
                  <div className="mt-auto pt-4 border-t border-white/10">
                    <p className="text-xs text-white/30">
                      300 min included with the ₹4,999 plan
                    </p>
                  </div>
                </div>
              </motion.div>
            </div>
          </div>
        </section>

        {/* ===== THE NUMBERS ===== */}
        <section className="py-24 relative">
          <div className="container mx-auto px-6">
            <motion.div
              className="text-center mb-16"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true }}
              transition={{ duration: 0.6 }}
            >
              <span className="text-amber-400 font-medium mb-4 block text-sm tracking-wide uppercase">The Reality</span>
              <h2 className="text-4xl md:text-5xl font-bold tracking-tight" style={{ fontFamily: "'Clash Display', sans-serif" }}>
                The Numbers Don&apos;t Lie
              </h2>
            </motion.div>

            <div className="grid grid-cols-1 sm:grid-cols-3 gap-6 max-w-4xl mx-auto">
              {[
                { value: "92,344", label: "CLAT registrants in 2026", sub: "Growing 17% year-over-year", icon: Users },
                { value: "20:1", label: "Competition ratio", sub: "3,500 NLU seats for 72,000+ UG candidates", icon: TrendingUp },
                { value: "0", label: "Second chances on exam day", sub: "You either understood the passage or you didn't", icon: Clock },
              ].map((stat, index) => (
                <motion.div
                  key={stat.label}
                  initial={{ opacity: 0, y: 20 }}
                  whileInView={{ opacity: 1, y: 0 }}
                  viewport={{ once: true }}
                  transition={{ duration: 0.4, delay: index * 0.1 }}
                >
                  <div className="text-center rounded-2xl border border-white/10 bg-white/5 backdrop-blur-sm p-8">
                    <stat.icon className="h-8 w-8 text-amber-400 mx-auto mb-4" />
                    <div className="text-4xl font-bold text-amber-400 mb-2">{stat.value}</div>
                    <div className="font-medium text-white/80 mb-1">{stat.label}</div>
                    <div className="text-sm text-white/40">{stat.sub}</div>
                  </div>
                </motion.div>
              ))}
            </div>
          </div>
        </section>

        {/* ===== CTA ===== */}
        <section className="py-32 relative overflow-hidden">
          <div className="container mx-auto px-6 relative">
            <motion.div
              className="max-w-3xl mx-auto text-center"
              initial={{ opacity: 0, scale: 0.9 }}
              whileInView={{ opacity: 1, scale: 1 }}
              viewport={{ once: true, margin: "-100px" }}
              transition={{ duration: 0.8, ease: "easeOut" }}
            >
              <h2 className="text-4xl md:text-5xl lg:text-6xl font-bold tracking-tight mb-6" style={{ fontFamily: "'Clash Display', sans-serif" }}>
                Stop Preparing.
                <br />
                <span className="text-amber-400">Start Getting Examined.</span>
              </h2>
              <p className="text-lg text-white/50 mb-4 leading-relaxed">
                The students who get examined on their reasoning, not just quizzed on their memory, are the ones who clear the cutoff.
              </p>
              <p className="text-base text-white/30 mb-10">
                15 minutes free. No credit card. No uploads needed.
              </p>
              <Link href="/clat/beta">
                <Button size="lg" className="h-14 rounded-full px-10 text-base font-semibold bg-amber-500 hover:bg-amber-600 text-black">
                  Take Your First CLAT Exam
                  <ArrowRight className="ml-2 h-5 w-5" />
                </Button>
              </Link>
            </motion.div>
          </div>
        </section>
      </main>

      {/* Footer */}
      <footer className="border-t border-white/10 py-16">
        <div className="container mx-auto px-6">
          <div className="grid grid-cols-2 md:grid-cols-4 gap-8 mb-12">
            <div className="col-span-2 md:col-span-1">
              <Link href="/" className="flex items-center gap-2 mb-4">
                <span className="text-xl font-bold tracking-tight text-white" style={{ fontFamily: "'Clash Display', sans-serif" }}>VOXAM</span>
              </Link>
              <p className="text-sm text-white/40 leading-relaxed">
                AI-powered voice examination. Know what you actually understand.
              </p>
            </div>
            <div>
              <h3 className="font-semibold mb-4 text-white/80">Product</h3>
              <ul className="space-y-3 text-sm text-white/40">
                <li><Link href="/#features" className="hover:text-white transition-colors">Features</Link></li>
                <li><Link href="/#pricing" className="hover:text-white transition-colors">Pricing</Link></li>
                <li><Link href="/#how-it-works" className="hover:text-white transition-colors">How it Works</Link></li>
              </ul>
            </div>
            <div>
              <h3 className="font-semibold mb-4 text-white/80">Exam Prep</h3>
              <ul className="space-y-3 text-sm text-white/40">
                <li><Link href="/clat" className="text-amber-400 hover:text-amber-300 transition-colors">CLAT Prep</Link></li>
                <li><Link href="/blog" className="hover:text-white transition-colors">Blog</Link></li>
                <li><Link href="/about" className="hover:text-white transition-colors">About</Link></li>
              </ul>
            </div>
            <div>
              <h3 className="font-semibold mb-4 text-white/80">Contact</h3>
              <ul className="space-y-3 text-sm text-white/40">
                <li>
                  <a href="mailto:vasanthan@voxam.in" className="hover:text-white transition-colors">
                    vasanthan@voxam.in
                  </a>
                </li>
                <li className="flex gap-3 pt-1">
                  <a href="https://linkedin.com/in/vasanthan-arutselvan" target="_blank" rel="noopener noreferrer" className="hover:text-white transition-colors" aria-label="Personal LinkedIn">
                    <Linkedin className="h-4 w-4" />
                  </a>
                  <a href="https://linkedin.com/company/112977244" target="_blank" rel="noopener noreferrer" className="hover:text-white transition-colors" aria-label="Company LinkedIn">
                    <Linkedin className="h-4 w-4" />
                  </a>
                </li>
              </ul>
            </div>
          </div>
          <div className="flex flex-col md:flex-row justify-between items-center pt-8 border-t border-white/10 text-sm text-white/30">
            <p>&copy; {new Date().getFullYear()} VOXAM. All rights reserved.</p>
          </div>
        </div>
      </footer>
    </div>
  )
}
