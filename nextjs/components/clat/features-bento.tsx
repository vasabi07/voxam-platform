"use client"

import { cn } from "@/lib/utils"
import { motion } from "motion/react"
import { Card, CardContent } from "@/components/ui/card"
import {
  Mic,
  Brain,
  Newspaper,
  Scale,
  MessageSquare,
  Lightbulb,
  BarChart3,
  Sparkles,
} from "lucide-react"

function MiniChatVisual() {
  return (
    <div className="rounded-tl-xl relative -mb-6 -mr-6 mt-6 h-fit border-l border-t border-white/10 p-4 sm:ml-6">
      <div className="absolute left-3 top-2 flex gap-1">
        <span className="block size-2 rounded-full border border-white/10 bg-white/10" />
        <span className="block size-2 rounded-full border border-white/10 bg-white/10" />
        <span className="block size-2 rounded-full border border-white/10 bg-white/10" />
      </div>
      <div className="mt-4 space-y-3">
        <div className="flex items-start gap-2">
          <div className="w-5 h-5 rounded-full bg-amber-500/30 flex items-center justify-center shrink-0 mt-0.5">
            <Sparkles className="h-2.5 w-2.5 text-amber-400" />
          </div>
          <div className="rounded-lg bg-white/10 px-3 py-2 text-[11px] text-white/60 leading-relaxed">
            &quot;Based on the passage, can Ravi enforce the contract?&quot;
          </div>
        </div>
        <div className="flex items-start gap-2">
          <div className="w-5 h-5 rounded-full bg-white/10 flex items-center justify-center shrink-0 mt-0.5">
            <Mic className="h-2.5 w-2.5 text-white/50" />
          </div>
          <div className="rounded-lg bg-white/5 px-3 py-2 text-[11px] text-white/50 leading-relaxed">
            &quot;No, the agreement is void ab initio because...&quot;
          </div>
        </div>
        <div className="flex items-start gap-2">
          <div className="w-5 h-5 rounded-full bg-amber-500/30 flex items-center justify-center shrink-0 mt-0.5">
            <Sparkles className="h-2.5 w-2.5 text-amber-400" />
          </div>
          <div className="rounded-lg bg-white/10 px-3 py-2 text-[11px] text-white/60 leading-relaxed">
            &quot;Good. What if Priya lied about her age?&quot;
          </div>
        </div>
      </div>
    </div>
  )
}

function MasteryBarsVisual() {
  const topics = [
    { name: "Contract Law", pct: 82 },
    { name: "Torts", pct: 45 },
    { name: "Constitutional", pct: 67 },
    { name: "Criminal Law", pct: 31 },
  ]
  return (
    <div className="mt-6 space-y-3">
      {topics.map((t) => (
        <div key={t.name} className="space-y-1">
          <div className="flex justify-between text-[11px]">
            <span className="text-white/50">{t.name}</span>
            <span className="text-white/30">{t.pct}%</span>
          </div>
          <div className="h-1.5 rounded-full bg-white/10 overflow-hidden">
            <div
              className="h-full rounded-full bg-amber-500/70"
              style={{ width: `${t.pct}%` }}
            />
          </div>
        </div>
      ))}
    </div>
  )
}

const clatSections = [
  {
    name: "Legal Reasoning",
    marks: "28-32",
    desc: "Fact patterns, legal principles, case application",
    highlight: true,
    icon: Scale,
  },
  {
    name: "Current Affairs",
    marks: "28-32",
    desc: "Last 12 months news, static GK",
    highlight: false,
    icon: Newspaper,
  },
  {
    name: "English",
    marks: "22-26",
    desc: "Comprehension, inference, vocabulary",
    highlight: false,
    icon: MessageSquare,
  },
  {
    name: "Logical Reasoning",
    marks: "22-26",
    desc: "Arguments, assumptions, conclusions",
    highlight: false,
    icon: Lightbulb,
  },
  {
    name: "Quantitative",
    marks: "10-14",
    desc: "Basic math, data interpretation",
    highlight: false,
    icon: BarChart3,
  },
]

function SectionCard({
  section,
  index,
}: {
  section: (typeof clatSections)[number]
  index: number
}) {
  const Icon = section.icon
  return (
    <div
      className={cn(
        "flex flex-col py-8 px-6 relative group/feature border-white/10",
        "lg:border-r",
        index === 0 && "lg:border-l",
        section.highlight && "bg-amber-500/5"
      )}
    >
      {/* Hover gradient */}
      <div className="opacity-0 group-hover/feature:opacity-100 transition duration-200 absolute inset-0 h-full w-full bg-gradient-to-b from-amber-500/5 to-transparent pointer-events-none" />

      <div className="mb-3 relative z-10 text-white/40">
        <Icon className={cn("h-5 w-5", section.highlight && "text-amber-400")} />
      </div>
      <div className="text-sm font-bold mb-1 relative z-10">
        <div
          className={cn(
            "absolute left-0 inset-y-0 h-5 group-hover/feature:h-7 w-1 rounded-tr-full rounded-br-full transition-all duration-200 origin-center",
            section.highlight
              ? "bg-amber-500 group-hover/feature:bg-amber-400"
              : "bg-white/20 group-hover/feature:bg-amber-500"
          )}
        />
        <span
          className={cn(
            "group-hover/feature:translate-x-1 transition duration-200 inline-block",
            section.highlight ? "text-amber-400" : "text-white/90"
          )}
        >
          {section.name}
        </span>
      </div>
      <div
        className={cn(
          "text-xs mb-2",
          section.highlight ? "text-amber-400/60" : "text-white/40"
        )}
      >
        {section.marks} marks
      </div>
      <p className="text-xs text-white/40 leading-relaxed">{section.desc}</p>
      {section.highlight && (
        <div className="text-[10px] text-amber-400/50 mt-2 font-medium uppercase tracking-wider">
          Tiebreaker Section
        </div>
      )}
    </div>
  )
}

export function FeaturesBento() {
  return (
    <section className="py-24 relative">
      <div className="container mx-auto px-6">
        <motion.div
          className="text-center mb-16"
          initial={{ opacity: 0, y: 30 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true }}
          transition={{ duration: 0.6 }}
        >
          <span className="text-amber-400 font-medium mb-4 block text-sm tracking-wide uppercase">
            The Examination System
          </span>
          <h2
            className="text-4xl md:text-5xl font-bold tracking-tight"
            style={{ fontFamily: "'Clash Display', sans-serif" }}
          >
            Built for How CLAT Actually Works
          </h2>
        </motion.div>

        <div className="max-w-6xl mx-auto space-y-3">
          {/* Row 1 — Feature Cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
            {/* Voice Exams — Hero Card */}
            <motion.div
              className="col-span-full lg:col-span-3"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-50px" }}
              transition={{ duration: 0.5 }}
            >
              <Card className="h-full border-amber-500/20 bg-white/5 text-white shadow-none">
                <CardContent className="grid h-full pt-6 sm:grid-cols-2">
                  <div className="relative z-10 flex flex-col justify-between space-y-12 lg:space-y-6">
                    <div className="relative flex aspect-square size-12 rounded-full border border-white/10 before:absolute before:-inset-2 before:rounded-full before:border before:border-white/5">
                      <Mic className="m-auto size-5 text-amber-400" strokeWidth={1.5} />
                    </div>
                    <div className="space-y-2">
                      <h3 className="text-lg font-semibold text-white">
                        Voice Examination
                      </h3>
                      <p className="text-sm text-white/50 leading-relaxed">
                        Read the passage. Hear the question. Explain the principle. The AI examiner probes until it knows whether you understood — or just memorized.
                      </p>
                    </div>
                  </div>
                  <MiniChatVisual />
                </CardContent>
              </Card>
            </motion.div>

            {/* Mastery System */}
            <motion.div
              className="sm:col-span-1 lg:col-span-2"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-50px" }}
              transition={{ duration: 0.5, delay: 0.1 }}
            >
              <Card className="h-full border-white/10 bg-white/5 text-white shadow-none">
                <CardContent className="pt-6">
                  <div className="relative flex aspect-square size-12 rounded-full border border-white/10 before:absolute before:-inset-2 before:rounded-full before:border before:border-white/5">
                    <Brain className="m-auto size-5 text-white/60" strokeWidth={1.5} />
                  </div>
                  <div className="mt-6 space-y-2">
                    <h3 className="text-lg font-semibold text-white">
                      Personalized Assessment
                    </h3>
                    <p className="text-sm text-white/50 leading-relaxed">
                      Knowledge graph measures what you actually understand. Every exam calibrates to your capability profile.
                    </p>
                  </div>
                  <MasteryBarsVisual />
                </CardContent>
              </Card>
            </motion.div>

            {/* Daily GK & Current Affairs */}
            <motion.div
              className="sm:col-span-1 lg:col-span-1"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-50px" }}
              transition={{ duration: 0.5, delay: 0.2 }}
            >
              <Card className="h-full border-white/10 bg-white/5 text-white shadow-none">
                <CardContent className="pt-6 flex flex-col h-full">
                  <div className="relative flex aspect-square size-12 rounded-full border border-white/10 before:absolute before:-inset-2 before:rounded-full before:border before:border-white/5">
                    <Newspaper className="m-auto size-5 text-white/60" strokeWidth={1.5} />
                  </div>
                  <div className="mt-6 space-y-2 flex-1">
                    <h3 className="text-lg font-semibold text-white">
                      Daily GK
                    </h3>
                    <p className="text-sm text-white/50 leading-relaxed">
                      AI-curated daily news digests covering the CLAT window. Get examined on current affairs.
                    </p>
                  </div>
                </CardContent>
              </Card>
            </motion.div>
          </div>

          {/* Row 2 — 5 CLAT Sections with hover effects */}
          <motion.div
            initial={{ opacity: 0, y: 30 }}
            whileInView={{ opacity: 1, y: 0 }}
            viewport={{ once: true, margin: "-50px" }}
            transition={{ duration: 0.5, delay: 0.1 }}
          >
            <Card className="border-white/10 bg-white/5 text-white shadow-none overflow-hidden">
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5">
                {clatSections.map((section, index) => (
                  <SectionCard key={section.name} section={section} index={index} />
                ))}
              </div>
            </Card>
          </motion.div>
        </div>
      </div>
    </section>
  )
}
