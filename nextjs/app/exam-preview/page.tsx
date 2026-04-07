"use client";

import { useState, useEffect } from "react";
import { Source_Serif_4 } from "next/font/google";
import { ScrollArea } from "@/components/ui/scroll-area";
import { cn } from "@/lib/utils";
import { BookOpen } from "lucide-react";

const serifFont = Source_Serif_4({
  subsets: ["latin"],
  weight: ["400", "600"],
  variable: "--font-serif-passage",
});

// ── Mock Data (P01 + P02 from CLAT Legal Reasoning Batch 1) ──

const PASSAGES = [
  {
    id: "P01",
    chapter: "Constitutional Law",
    section: "Fundamental Rights",
    text: `Article 14 of the Constitution of India guarantees to every person equality before the law and equal protection of the laws within the territory of India. The phrase 'equality before the law' is a negative concept that ensures the absence of any special privilege in favour of any individual, while 'equal protection of the laws' is a positive concept that requires the State to treat similarly situated persons in a similar manner.

However, Article 14 does not mandate absolute equality. The Supreme Court, in State of West Bengal v Anwar Ali Sarkar (AIR 1952 SC 75), established the 'reasonable classification' test. Under this test, a classification made by the State is permissible if it satisfies two conditions: first, the classification must be based on an intelligible differentia \u2014 that is, there must be a distinguishable difference between those grouped together and those left out; second, the differentia must have a rational nexus to the object sought to be achieved by the statute in question.

Subsequently, the Supreme Court in E.P. Royappa v State of Tamil Nadu (1974) expanded the scope of Article 14 beyond the classification test. The Court held that Article 14 strikes at arbitrariness in State action, observing that equality is a dynamic concept with many aspects and dimensions and cannot be confined within traditional limits.

Rahul, a street food vendor in the city of Devgarh, recently received a notice from the Municipal Corporation. A new regulation requires all food vendors operating within 500 metres of government schools to obtain a special hygiene certification costing Rs. 25,000 per year. The regulation applies only to street vendors; restaurants and cafeterias within the same 500-metre zone are exempt from this requirement. Rahul, who has been selling chaat from his cart for twelve years, argues that both street vendors and restaurants serve food to the same school-going children and the hygiene concern applies equally to both categories.`,
    questions: [
      {
        text: "Which of the following best describes the two-fold test established in Anwar Ali Sarkar for permissible classification under Article 14?",
        options: [
          "The classification must be based on economic criteria, and it must have received judicial approval before implementation.",
          "The classification must be based on an intelligible differentia, and the differentia must have a rational nexus to the object of the legislation.",
          "The classification must be approved by Parliament, and it must apply uniformly across all States.",
          "The classification must benefit the weaker sections of society, and it must not violate any Directive Principles.",
        ],
        bloom_level: "remember",
        difficulty: "foundation",
      },
      {
        text: "Applying the principles discussed in the passage, which of the following arguments would be strongest for Rahul in challenging the regulation?",
        options: [
          "The regulation violates Article 14 because the Municipal Corporation does not have the authority to impose hygiene certifications on food vendors.",
          "The regulation violates Article 14 because Rs. 25,000 is an unreasonably high fee and constitutes an indirect tax on street vendors.",
          "The regulation violates Article 14 because the classification between street vendors and restaurants lacks a rational nexus to the object of ensuring hygiene near schools, since both serve food to the same population.",
          "The regulation violates Article 14 because Rahul has been operating for twelve years and has acquired a right to carry on his business without additional costs.",
        ],
        bloom_level: "apply",
        difficulty: "foundation",
      },
      {
        text: "If the Municipal Corporation could demonstrate that street food vendors have historically been responsible for 85% of foodborne illness cases near schools while restaurants accounted for only 5%, how would this affect the analysis under Article 14?",
        options: [
          "It would strengthen the classification only if Rahul himself had caused foodborne illness in the past.",
          "It would strengthen the classification because the differentia (street vendors vs restaurants) would now have a rational nexus to the object (preventing foodborne illness near schools).",
          "It would make no difference because Article 14 guarantees absolute equality and no classification is permissible.",
          "It would weaken the classification because historical data cannot justify future restrictions under the Royappa principle.",
        ],
        bloom_level: "analyze",
        difficulty: "foundation",
      },
      {
        text: "How did the Supreme Court's reasoning in E.P. Royappa expand upon the traditional understanding of Article 14?",
        options: [
          "It held that Article 14 requires the State to provide financial compensation whenever a classification is found to be unreasonable.",
          "It held that Article 14 applies only to citizens and not to all persons within the territory of India.",
          "It held that Article 14 also strikes at arbitrariness in State action, extending protection beyond the classification test to a broader anti-arbitrariness principle.",
          "It held that Article 14 can be suspended during a national emergency.",
        ],
        bloom_level: "understand",
        difficulty: "foundation",
      },
      {
        text: "Suppose the regulation was amended to apply to all food establishments \u2014 both street vendors and restaurants \u2014 operating within 500 metres of government schools, but with a fee of Rs. 25,000 for street vendors and Rs. 5,000 for restaurants. Would this amended regulation survive scrutiny under Article 14?",
        options: [
          "No, because the differential fee structure creates a new classification that requires its own justification \u2014 and charging street vendors five times more than restaurants for the same certification lacks rational nexus to the hygiene objective.",
          "Yes, because the regulation now applies to all food establishments equally and any classification within it is a matter of policy, not fundamental rights.",
          "Yes, because the differential fee reflects the different economic capacities of street vendors and restaurants, which is a valid intelligible differentia.",
          "No, because Article 14 prohibits the State from imposing any fee on the exercise of the right to carry on a trade or occupation.",
        ],
        bloom_level: "evaluate",
        difficulty: "intermediate",
      },
    ],
  },
  {
    id: "P02",
    chapter: "Constitutional Law",
    section: "Fundamental Rights",
    text: `Article 19(1)(a) of the Constitution of India guarantees to all citizens the right to freedom of speech and expression. This right, however, is not absolute. Article 19(2) empowers the State to impose reasonable restrictions on this right in the interests of the sovereignty and integrity of India, the security of the State, friendly relations with foreign States, public order, decency or morality, contempt of court, defamation, or incitement to an offence.

The question of what constitutes a 'reasonable restriction' has been examined by the Supreme Court in several landmark decisions. In Shreya Singhal v Union of India (2015), the Court struck down Section 66A of the Information Technology Act, 2000, which criminalised the sending of offensive messages through communication services. The Court held that the provision was vague and overbroad, as terms like 'grossly offensive' and 'menacing' were not defined and could cover a wide range of protected speech. Importantly, the Court drew a distinction between three categories: discussion, advocacy, and incitement \u2014 holding that only incitement to an imminent act of violence can be restricted, not mere discussion or advocacy of an unpopular idea.

In S. Rangarajan v P. Jagjivan Ram (1989), the Court held that the anticipated danger from speech must be judged from the standpoint of a reasonable, strong-minded person, not a weak or overly sensitive individual. The danger should not be remote or far-fetched but must have a proximate and direct nexus with the expression.

Kavita, a university professor in the city of Nandpur, regularly publishes articles on her personal blog criticising the State government's education policies. Her most recent article, titled 'Why the New Curriculum Fails Our Students', argues with statistical data that the revised syllabus has led to declining comprehension scores. The State government, citing 'public order concerns', has issued a notice directing Kavita's internet service provider to block access to her blog. The government claims that the article has caused unrest among teachers' unions and could potentially lead to protests.`,
    questions: [
      {
        text: "Based on the distinction drawn by the Supreme Court in Shreya Singhal, into which category would Kavita's blog article most likely fall?",
        options: [
          "Incitement \u2014 since the article has caused unrest among teachers' unions and could lead to protests.",
          "Neither discussion nor incitement \u2014 since the article is published on a personal blog, it falls outside the scope of Article 19(1)(a).",
          "Advocacy bordering on incitement \u2014 since any criticism of government policy has the inherent potential to disturb public order.",
          "Discussion or advocacy \u2014 since the article uses statistical data to critique a policy, it constitutes reasoned argument rather than incitement to any imminent act.",
        ],
        bloom_level: "apply",
        difficulty: "foundation",
      },
      {
        text: "Applying the test from S. Rangarajan, which of the following would be the most relevant inquiry in evaluating the government's 'public order' claim?",
        options: [
          "Whether a reasonable, strong-minded person reading the article would be incited to violence or disruption, and whether the danger to public order is proximate and direct rather than remote or speculative.",
          "Whether the government sincerely believes that the article poses a threat to public order, regardless of the article's actual content.",
          "Whether any person, including the most sensitive reader, could potentially be disturbed by the content of the article.",
          "Whether the article has received a large number of views, since the reach of speech is the primary factor in determining its potential to disrupt public order.",
        ],
        bloom_level: "analyze",
        difficulty: "foundation",
      },
      {
        text: "Under which of the following grounds listed in Article 19(2) could the State most plausibly attempt to justify the blocking of Kavita's blog?",
        options: [
          "Defamation \u2014 since the article criticises the State government's education policies.",
          "Public order \u2014 since the government claims the article has caused unrest and may lead to protests.",
          "Security of the State \u2014 since education policy is a matter of national importance.",
          "Decency or morality \u2014 since the article's title is provocative and could be considered indecent.",
        ],
        bloom_level: "understand",
        difficulty: "foundation",
      },
      {
        text: "If the State government argued that the restriction was necessary because some readers might misinterpret the article and engage in disruptive behaviour, how would this argument fare under the principles established in the cases discussed?",
        options: [
          "The argument would succeed because the State has an overriding duty to prevent any possibility of disruption, however remote.",
          "The argument would fail only if Kavita can prove that no reader has actually misinterpreted her article.",
          "The argument would likely fail because the S. Rangarajan test requires the danger to be judged from the standpoint of a reasonable person, not from the possibility of misinterpretation by a few individuals.",
          "The argument would succeed because Article 19(2) allows restrictions based on potential consequences, not just actual consequences.",
        ],
        bloom_level: "evaluate",
        difficulty: "intermediate",
      },
      {
        text: "The Supreme Court in Shreya Singhal found Section 66A of the IT Act to be unconstitutional primarily because:",
        options: [
          "The provision imposed criminal penalties, and the Court held that speech can only be regulated through civil remedies.",
          "The provision did not provide for prior judicial approval before prosecuting offenders.",
          "The terms used in the provision, such as 'grossly offensive' and 'menacing', were vague and overbroad, capable of covering constitutionally protected speech.",
          "The provision applied only to electronic communication and not to print media, creating an arbitrary distinction.",
        ],
        bloom_level: "remember",
        difficulty: "foundation",
      },
    ],
  },
];

// Flatten all questions with passage reference
const ALL_QUESTIONS = PASSAGES.flatMap((p, pi) =>
  p.questions.map((q, qi) => ({
    ...q,
    passageIndex: pi,
    globalIndex: pi * 5 + qi,
    questionNumber: pi * 5 + qi + 1,
  }))
);

const BLOOM_STYLE: Record<string, string> = {
  remember: "text-sky-400/90 bg-sky-400/10 border-sky-400/20",
  understand: "text-violet-400/90 bg-violet-400/10 border-violet-400/20",
  apply: "text-emerald-400/90 bg-emerald-400/10 border-emerald-400/20",
  analyze: "text-amber-400/90 bg-amber-400/10 border-amber-400/20",
  evaluate: "text-rose-400/90 bg-rose-400/10 border-rose-400/20",
};

// ── Components ──

function PassagePanel({ passage }: { passage: (typeof PASSAGES)[0] }) {
  return (
    <div className="h-full flex flex-col">
      <div className="shrink-0 px-7 h-[52px] flex items-center gap-2.5 border-b border-zinc-800/50">
        <BookOpen className="w-3.5 h-3.5 text-amber-500/60 shrink-0" />
        <span className="text-[11px] uppercase tracking-[0.15em] text-zinc-500 font-medium">
          {passage.chapter}
        </span>
        <span className="text-zinc-700">&middot;</span>
        <span className="text-[11px] text-zinc-500">
          {passage.section}
        </span>
      </div>
      <ScrollArea className="flex-1">
        <div
          className={cn(
            serifFont.className,
            "text-[15px] leading-[2] text-zinc-300/90 px-7 py-6 pr-5"
          )}
        >
          {passage.text}
        </div>
      </ScrollArea>
    </div>
  );
}

function QuestionPanel({
  question,
  totalQuestions,
}: {
  question: (typeof ALL_QUESTIONS)[0];
  totalQuestions: number;
}) {
  return (
    <div className="h-full flex flex-col">
      {/* Question header */}
      <div className="shrink-0 px-7 h-[52px] flex items-center gap-3 border-b border-zinc-800/50">
        <span className="text-[13px] font-semibold text-zinc-300 tabular-nums">
          Q{question.questionNumber}
          <span className="text-zinc-700 font-normal mx-1.5">/</span>
          <span className="text-zinc-600 font-normal">{totalQuestions}</span>
        </span>
        <span
          className={cn(
            "text-[10px] uppercase tracking-wider font-semibold px-2.5 py-1 rounded-md border",
            BLOOM_STYLE[question.bloom_level] || BLOOM_STYLE.remember
          )}
        >
          {question.bloom_level}
        </span>
        {question.difficulty !== "foundation" && (
          <span className="text-[10px] uppercase tracking-wider font-medium text-amber-500/70 bg-amber-500/8 px-2 py-0.5 rounded">
            {question.difficulty}
          </span>
        )}
      </div>

      <ScrollArea className="flex-1">
        <div className="px-7 py-6">
          {/* Question text */}
          <p className="text-[15px] leading-[1.8] text-zinc-200 mb-8">
            {question.text}
          </p>

          {/* Options */}
          <div className="space-y-3">
            {question.options.map((option, idx) => (
              <div
                key={idx}
                className="group flex items-start gap-4 p-4 rounded-xl border border-zinc-800/60 bg-zinc-900/30 hover:bg-zinc-800/40 hover:border-zinc-700/60 transition-colors cursor-default"
              >
                <span className="text-[13px] font-semibold text-zinc-500 shrink-0 w-6 h-6 flex items-center justify-center rounded-md bg-zinc-800/80 group-hover:bg-zinc-700/80 transition-colors">
                  {String.fromCharCode(65 + idx)}
                </span>
                <span className="text-[14px] text-zinc-400 leading-relaxed group-hover:text-zinc-300 transition-colors">
                  {option}
                </span>
              </div>
            ))}
          </div>
        </div>
      </ScrollArea>
    </div>
  );
}

// ── Main Page ──

export default function ExamPreviewPage() {
  const [currentIndex, setCurrentIndex] = useState(0);
  const [passageExpanded, setPassageExpanded] = useState(true);
  const [voiceState, setVoiceState] = useState<"speaking" | "listening">("speaking");
  const question = ALL_QUESTIONS[currentIndex];
  const passage = PASSAGES[question.passageIndex];

  // Mock captions and probes that cycle
  const speakingCaptions = [
    "Which of the following best describes the two-fold test established in Anwar Ali Sarkar?",
    "Take a look at the options on your screen.",
    "Why did you choose that option?",
    "Can you explain how the intelligible differentia requirement connects to the facts here?",
    "Got it. Let's move on.",
  ];
  const mockProbes = [
    null,
    null,
    "Why did you choose that option?",
    "Can you explain how the intelligible differentia requirement connects to the facts here?",
    null,
  ];
  const [captionIdx, setCaptionIdx] = useState(0);
  const mockCaption = voiceState === "speaking"
    ? speakingCaptions[captionIdx % speakingCaptions.length]
    : "";
  const currentProbe = mockProbes[captionIdx % mockProbes.length] || null;

  // Elapsed timer (count-up)
  const [elapsedSeconds, setElapsedSeconds] = useState(0);
  useEffect(() => {
    const interval = setInterval(() => setElapsedSeconds((s) => s + 1), 1000);
    return () => clearInterval(interval);
  }, []);
  const formatElapsed = (s: number) => {
    const mins = Math.floor(s / 60);
    const secs = s % 60;
    return `${mins.toString().padStart(2, "0")}:${secs.toString().padStart(2, "0")}`;
  };

  // Auto-toggle voice state and captions for demo
  useEffect(() => {
    const interval = setInterval(() => {
      setVoiceState((v) => {
        if (v === "speaking") {
          return "listening";
        } else {
          setCaptionIdx((i) => i + 1);
          return "speaking";
        }
      });
    }, 4000);
    return () => clearInterval(interval);
  }, []);

  // Arrow keys to cycle questions (dev preview only)
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight") setCurrentIndex((i) => Math.min(ALL_QUESTIONS.length - 1, i + 1));
      if (e.key === "ArrowLeft") setCurrentIndex((i) => Math.max(0, i - 1));
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, []);

  return (
    <div className={cn(serifFont.variable, "bg-zinc-950 text-zinc-100 flex flex-col")} style={{ height: "100dvh" }}>
      {/* Header */}
      <header className="sticky top-0 z-50 flex items-center justify-between px-5 py-2.5 bg-zinc-950/95 backdrop-blur-sm border-b border-zinc-800/60">
        <span
          className="text-sm font-semibold tracking-tight text-zinc-300"
          style={{ fontFamily: "'Clash Display', sans-serif" }}
        >
          VOXAM
        </span>

        <div className="flex items-center gap-3">
          <span className="text-xs text-zinc-500 font-medium tabular-nums">
            Q{question.questionNumber}
            <span className="text-zinc-700 mx-0.5">/</span>
            {ALL_QUESTIONS.length}
          </span>
          <span className="text-xs font-mono font-medium tabular-nums text-zinc-500">
            {formatElapsed(elapsedSeconds)}
          </span>
          <div className="flex items-center gap-1.5">
            <div className="h-1.5 w-1.5 rounded-full bg-emerald-400 animate-pulse" />
            <span className="text-[11px] font-medium text-emerald-400/80">Listening</span>
          </div>
        </div>
      </header>

      {/* Desktop: Split Pane */}
      <div className="hidden md:grid md:grid-cols-2 flex-1" style={{ height: "calc(100dvh - 45px - 44px - var(--safe-bottom))" }}>
        <div className="border-r border-zinc-800/40 overflow-hidden">
          <PassagePanel passage={passage} />
        </div>
        <div className="overflow-hidden">
          <QuestionPanel question={question} totalQuestions={ALL_QUESTIONS.length} />
        </div>
      </div>

      {/* Mobile: Collapsible passage + question */}
      <div className="md:hidden flex-1 overflow-y-auto" style={{ paddingBottom: "calc(44px + var(--safe-bottom) + 8px)" }}>
        {/* Collapsible Passage */}
        <div className="border-b border-zinc-800/50">
          <button
            onClick={() => setPassageExpanded(!passageExpanded)}
            className="w-full flex items-center justify-between px-5 py-3 text-left"
          >
            <div className="flex items-center gap-2">
              <BookOpen className="w-3.5 h-3.5 text-amber-500/60 shrink-0" />
              <span className="text-[11px] uppercase tracking-[0.15em] text-zinc-500 font-medium">
                {passage.chapter}
              </span>
              <span className="text-zinc-700">&middot;</span>
              <span className="text-[11px] text-zinc-500">{passage.section}</span>
            </div>
            <svg
              className={cn("w-4 h-4 text-zinc-500 transition-transform", passageExpanded && "rotate-180")}
              fill="none" viewBox="0 0 24 24" stroke="currentColor"
            >
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
            </svg>
          </button>
          {passageExpanded && (
            <div className="max-h-[40dvh] overflow-y-auto border-t border-zinc-800/30">
              <div className={cn(serifFont.className, "text-[14px] leading-[1.9] text-zinc-300/90 px-5 py-4")}>
                {passage.text}
              </div>
            </div>
          )}
        </div>

        {/* Question + Options */}
        <div className="px-5 py-5">
          <div className="flex items-center gap-3 mb-4">
            <span className="text-[13px] font-semibold text-zinc-300 tabular-nums">
              Q{question.questionNumber}
              <span className="text-zinc-700 font-normal mx-1.5">/</span>
              <span className="text-zinc-600 font-normal">{ALL_QUESTIONS.length}</span>
            </span>
          </div>
          <p className="text-[15px] leading-[1.75] text-zinc-200 mb-6">{question.text}</p>
          <div className="space-y-3">
            {question.options.map((option, idx) => (
              <div key={idx} className="flex items-start gap-3 p-3.5 rounded-xl border border-zinc-800/60 bg-zinc-900/30">
                <span className="text-[12px] font-semibold text-zinc-500 shrink-0 w-6 h-6 flex items-center justify-center rounded-md bg-zinc-800/80">
                  {String.fromCharCode(65 + idx)}
                </span>
                <span className="text-[13px] text-zinc-400 leading-relaxed">{option}</span>
              </div>
            ))}
          </div>
        </div>
      </div>

      {/* Voice UI: Agent text + Controls */}
      <div className="fixed bottom-0 left-0 right-0 z-50" style={{ paddingBottom: "var(--safe-bottom)" }}>
        {/* Agent speech text - all agent speech shown here */}
        {(currentProbe || mockCaption) && (
          <div className="px-5 py-2.5 bg-zinc-900/95 backdrop-blur-sm border-t border-zinc-800/40">
            <p className={cn(
              "text-sm leading-relaxed text-center",
              currentProbe ? "text-zinc-300 italic" : "text-zinc-400"
            )}>
              {currentProbe || mockCaption}
            </p>
          </div>
        )}

        {/* Controls bar */}
        <div className="flex items-center gap-3 px-5 py-2.5 bg-zinc-950/90 backdrop-blur-sm border-t border-zinc-800/40">
          {/* Mic toggle */}
          <button className="h-9 w-9 rounded-lg flex items-center justify-center bg-zinc-800 text-zinc-300 shrink-0">
            <svg className="h-3.5 w-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor"><path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 11a7 7 0 01-14 0m7 7v4m-4 0h8M12 1a3 3 0 00-3 3v7a3 3 0 006 0V4a3 3 0 00-3-3z" /></svg>
          </button>

          {/* Waveform */}
          <div className="flex items-center gap-[3px] h-5 shrink-0">
            {[4, 7, 5, 8, 4, 6, 3, 7, 5].map((h, i) => (
              <div
                key={i}
                className={cn(
                  "w-[2.5px] rounded-full transition-all duration-300",
                  voiceState === "speaking"
                    ? "bg-amber-400/80 animate-[waveform_0.8s_ease-in-out_infinite_alternate]"
                    : "bg-zinc-700 h-[3px]"
                )}
                style={voiceState === "speaking" ? {
                  height: `${h * 2.2}px`,
                  animationDelay: `${i * 80}ms`,
                } : undefined}
              />
            ))}
          </div>

          <div className="flex-1" />

          {/* End exam */}
          <button className="px-3 py-1.5 rounded-lg bg-red-500/8 border border-red-500/15 text-red-400/70 text-[11px] font-medium hover:bg-red-500/15 hover:text-red-400 transition-colors shrink-0">
            End Exam
          </button>
        </div>
      </div>

      {/* Waveform keyframes */}
      <style jsx>{`
        @keyframes waveform {
          0% { transform: scaleY(0.4); }
          100% { transform: scaleY(1); }
        }
      `}</style>
    </div>
  );
}
