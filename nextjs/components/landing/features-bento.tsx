"use client"

import { motion } from "motion/react"
import { Card, CardContent } from "@/components/ui/card"
import {
  Mic,
  Brain,
  Share2,
  MessageSquare,
  Sparkles,
  Clock,
  Target,
} from "lucide-react"

function MiniWaveformVisual() {
  return (
    <div className="flex items-end gap-[2px] h-16 mt-6">
      {Array.from({ length: 24 }).map((_, i) => {
        const h = Math.sin(i * 0.4) * 20 + 28
        return (
          <motion.div
            key={i}
            className="w-1 rounded-full bg-gradient-to-t from-primary/30 via-primary/60 to-primary"
            initial={{ height: 4 }}
            animate={{ height: [4, h, 4], opacity: [0.3, 0.8, 0.3] }}
            transition={{
              duration: 1.4,
              delay: i * 0.06,
              repeat: Infinity,
              ease: "easeInOut",
            }}
          />
        )
      })}
    </div>
  )
}

function MiniChatVisual() {
  return (
    <div className="mt-6 space-y-2.5">
      <div className="flex items-start gap-2">
        <div className="w-5 h-5 rounded-full bg-primary/20 flex items-center justify-center shrink-0 mt-0.5">
          <Sparkles className="h-2.5 w-2.5 text-primary" />
        </div>
        <div className="rounded-sm bg-secondary/80 px-3 py-2 text-[11px] text-muted-foreground leading-relaxed">
          &quot;Why does the current decrease?&quot;
        </div>
      </div>
      <div className="flex items-start gap-2">
        <div className="w-5 h-5 rounded-full bg-secondary flex items-center justify-center shrink-0 mt-0.5">
          <Mic className="h-2.5 w-2.5 text-muted-foreground" />
        </div>
        <div className="rounded-sm bg-secondary/50 px-3 py-2 text-[11px] text-muted-foreground/70 leading-relaxed">
          &quot;Because resistance increases when...&quot;
        </div>
      </div>
      <div className="flex items-start gap-2">
        <div className="w-5 h-5 rounded-full bg-primary/20 flex items-center justify-center shrink-0 mt-0.5">
          <Sparkles className="h-2.5 w-2.5 text-primary" />
        </div>
        <div className="rounded-sm bg-secondary/80 px-3 py-2 text-[11px] text-muted-foreground leading-relaxed">
          &quot;Good. What if voltage doubled?&quot;
        </div>
      </div>
    </div>
  )
}

function MiniGraphVisual() {
  const nodes = [
    { label: "Ohm's Law", x: 50, y: 20, mastery: 92 },
    { label: "Kirchhoff", x: 20, y: 60, mastery: 64 },
    { label: "RC Circuits", x: 80, y: 60, mastery: 38 },
  ]
  return (
    <div className="mt-6 relative h-28">
      {/* Edges */}
      <svg className="absolute inset-0 w-full h-full" viewBox="0 0 100 80">
        <line x1="50" y1="25" x2="20" y2="55" stroke="currentColor" strokeWidth="0.5" className="text-border" />
        <line x1="50" y1="25" x2="80" y2="55" stroke="currentColor" strokeWidth="0.5" className="text-border" />
      </svg>
      {nodes.map((n) => (
        <div
          key={n.label}
          className="absolute flex flex-col items-center"
          style={{ left: `${n.x}%`, top: `${n.y}%`, transform: "translate(-50%, -50%)" }}
        >
          <div
            className={`w-8 h-8 rounded-full border-2 flex items-center justify-center text-[9px] font-bold ${
              n.mastery > 80
                ? "border-emerald-500 text-emerald-600 bg-emerald-500/10"
                : n.mastery > 50
                  ? "border-amber-500 text-amber-600 bg-amber-500/10"
                  : "border-red-400 text-red-500 bg-red-500/10"
            }`}
          >
            {n.mastery}%
          </div>
          <span className="text-[9px] text-muted-foreground mt-1 whitespace-nowrap">{n.label}</span>
        </div>
      ))}
    </div>
  )
}

function MiniMasteryVisual() {
  const bars = [
    { label: "Mechanics", pct: 88, color: "bg-emerald-500" },
    { label: "Circuits", pct: 52, color: "bg-amber-500" },
    { label: "Optics", pct: 35, color: "bg-red-400" },
  ]
  return (
    <div className="mt-4 space-y-2.5">
      {bars.map((b) => (
        <div key={b.label} className="space-y-1">
          <div className="flex justify-between text-[10px]">
            <span className="text-muted-foreground">{b.label}</span>
            <span className="text-muted-foreground/60">{b.pct}%</span>
          </div>
          <div className="h-1.5 rounded-full bg-secondary overflow-hidden">
            <div className={`h-full rounded-full ${b.color}`} style={{ width: `${b.pct}%` }} />
          </div>
        </div>
      ))}
    </div>
  )
}

export function GeneralFeaturesBento() {
  return (
    <section id="features" className="py-32 relative">
      <div className="container mx-auto px-6">
        <motion.div
          className="text-center mb-20"
          initial={{ opacity: 0, y: 30 }}
          whileInView={{ opacity: 1, y: 0 }}
          viewport={{ once: true }}
          transition={{ duration: 0.6 }}
        >
          <span className="text-primary font-medium mb-4 block">The Examination System</span>
          <h2 className="text-4xl md:text-5xl lg:text-6xl font-bold tracking-tight mb-6">
            Examination + Measurement
          </h2>
          <p className="max-w-2xl mx-auto text-lg text-muted-foreground">
            The AI examines your understanding. The knowledge graph measures it.
            Together, they build a personalized examiner that knows exactly where to push you next.
          </p>
        </motion.div>

        <div className="max-w-6xl mx-auto space-y-3">
          {/* Row 1 — 3 cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-6 gap-3">
            {/* Hero card — See It. Speak It. */}
            <motion.div
              className="col-span-full lg:col-span-3"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-50px" }}
              transition={{ duration: 0.5 }}
            >
              <Card className="h-full border-border/50 bg-card/50 backdrop-blur-sm shadow-none">
                <CardContent className="grid h-full pt-6 sm:grid-cols-2">
                  <div className="relative z-10 flex flex-col justify-between space-y-12 lg:space-y-6">
                    <div className="relative flex aspect-square size-12 rounded-full border border-border/50 before:absolute before:-inset-2 before:rounded-full before:border before:border-border/30">
                      <Mic className="m-auto size-5 text-primary" strokeWidth={1.5} />
                    </div>
                    <div className="space-y-2">
                      <h3 className="text-lg font-semibold">
                        Voice Examination
                      </h3>
                      <p className="text-sm text-muted-foreground leading-relaxed">
                        Questions appear on screen. You explain your answer out loud. The AI verifies whether you understood — or just memorized.
                      </p>
                    </div>
                  </div>
                  <div className="relative -mb-6 -mr-6 mt-6 h-fit border-l border-t border-border/30 p-4 sm:ml-6">
                    <MiniWaveformVisual />
                  </div>
                </CardContent>
              </Card>
            </motion.div>

            {/* Socratic Follow-ups */}
            <motion.div
              className="sm:col-span-1 lg:col-span-2"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-50px" }}
              transition={{ duration: 0.5, delay: 0.1 }}
            >
              <Card className="h-full border-border/50 bg-card/50 backdrop-blur-sm shadow-none">
                <CardContent className="pt-6">
                  <div className="relative flex aspect-square size-12 rounded-full border border-border/50 before:absolute before:-inset-2 before:rounded-full before:border before:border-border/30">
                    <MessageSquare className="m-auto size-5 text-emerald-500" strokeWidth={1.5} />
                  </div>
                  <div className="mt-6 space-y-2">
                    <h3 className="text-lg font-semibold">
                      Follow-up Probing
                    </h3>
                    <p className="text-sm text-muted-foreground leading-relaxed">
                      The AI probes until it finds where understanding breaks — then measures the gap precisely.
                    </p>
                  </div>
                  <MiniChatVisual />
                </CardContent>
              </Card>
            </motion.div>

            {/* Knowledge Graph */}
            <motion.div
              className="sm:col-span-1 lg:col-span-1"
              initial={{ opacity: 0, y: 30 }}
              whileInView={{ opacity: 1, y: 0 }}
              viewport={{ once: true, margin: "-50px" }}
              transition={{ duration: 0.5, delay: 0.2 }}
            >
              <Card className="h-full border-border/50 bg-card/50 backdrop-blur-sm shadow-none">
                <CardContent className="pt-6 flex flex-col h-full">
                  <div className="relative flex aspect-square size-12 rounded-full border border-border/50 before:absolute before:-inset-2 before:rounded-full before:border before:border-border/30">
                    <Share2 className="m-auto size-5 text-accent" strokeWidth={1.5} />
                  </div>
                  <div className="mt-6 space-y-2 flex-1">
                    <h3 className="text-lg font-semibold">
                      Knowledge Graph
                    </h3>
                    <p className="text-sm text-muted-foreground leading-relaxed">
                      Every concept becomes a node. Prerequisites and mastery — all tracked.
                    </p>
                  </div>
                  <MiniGraphVisual />
                </CardContent>
              </Card>
            </motion.div>
          </div>

          {/* Row 2 — 3 smaller cards */}
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-3">
            {[
              {
                icon: Clock,
                title: "Memory Tracking",
                desc: "Models YOUR decay rates. Re-examines before concepts slip — not on generic intervals, but personalized to you.",
                color: "text-amber-500",
              },
              {
                icon: Target,
                title: "Adaptive Probing",
                desc: "Calibrated to YOUR capability profile. Weak areas get harder probing. Strong areas move fast.",
                color: "text-primary",
              },
              {
                icon: Brain,
                title: "Chat With Notes",
                desc: "Ask anything about your materials. Get answers citing the exact paragraph.",
                color: "text-accent",
              },
            ].map((item, i) => (
              <motion.div
                key={item.title}
                initial={{ opacity: 0, y: 30 }}
                whileInView={{ opacity: 1, y: 0 }}
                viewport={{ once: true, margin: "-50px" }}
                transition={{ duration: 0.5, delay: i * 0.1 }}
              >
                <Card className="h-full border-border/50 bg-card/50 backdrop-blur-sm shadow-none">
                  <CardContent className="pt-6">
                    <div className="relative flex aspect-square size-12 rounded-full border border-border/50 before:absolute before:-inset-2 before:rounded-full before:border before:border-border/30">
                      <item.icon className={`m-auto size-5 ${item.color}`} strokeWidth={1.5} />
                    </div>
                    <div className="mt-6 space-y-2">
                      <h3 className="text-lg font-semibold">{item.title}</h3>
                      <p className="text-sm text-muted-foreground leading-relaxed">{item.desc}</p>
                    </div>
                    {item.title === "Memory Tracking" && <MiniMasteryVisual />}
                  </CardContent>
                </Card>
              </motion.div>
            ))}
          </div>
        </div>
      </div>
    </section>
  )
}
