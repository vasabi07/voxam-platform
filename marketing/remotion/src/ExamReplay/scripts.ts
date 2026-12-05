// Content for the landing-page exam replays (5 Dec 2026). Every examiner line is the exam agent's real output,
// copied verbatim:
// - workspace: exam session 80132d38 (4 Dec 2026, "short story.pdf"), Question 2, from the LangGraph checkpoint.
// - clat: one run of the live exam agent on the CLAT beta voice paper (passage P01), 5 Dec 2026.
// The student's lines are typed stand-ins (no real student took these sessions); questions, options and passage
// text are from the question papers. The landing page says "Replay of a real exam session" for this reason.

export type Turn = {
  speaker: "examiner" | "student"
  text: string
  start: number // seconds
  end: number // seconds
  // What changes on screen when this turn starts.
  select?: string // option letter the student taps
  probe?: boolean // examiner's follow-up goes into the "Examiner asked" strip
  question?: number // switch the question pane to questions[question]
}

export type ReplayScript = {
  product: "clat" | "workspace"
  durationSec: number
  timerStartSec: number // value shown at frame 0
  countDown: boolean
  totalQuestions: number
  passage?: { label: string; chapter: string; section: string; text: string }
  questions: { number: number; text: string; options: string[]; difficulty?: string }[]
  turns: Turn[]
}

export const workspaceScript: ReplayScript = {
  product: "workspace",
  durationSec: 21,
  timerStartSec: 8 * 60 + 41,
  countDown: true,
  totalQuestions: 3,
  questions: [
    {
      number: 2,
      text: "Which explanation best captures why the author thinks Frau Frieda's dreams function as a stratagem for surviving?",
      options: [
        "The author suggests the dreams are a myth used to intimidate outsiders.",
        "The author believes the dreams offer literal predictions that help the community avoid danger.",
        "The author argues the dreams serve as a psychological tool that guides actions, helping the community endure hardships.",
        "The author states the dreams are purely fictional and have no impact on survival.",
      ],
    },
  ],
  turns: [
    {
      speaker: "examiner",
      text: "Question 2: Which explanation best captures why the author thinks Frau Frieda's dreams function as a stratagem for surviving? Take a look at the options on your screen.",
      start: 0.4,
      end: 7.2,
    },
    {
      speaker: "student",
      text: "C. I think her dreams were her way of getting by. She lived off the families she dreamed for, so dreaming was how she survived.",
      start: 8.0,
      end: 13.2,
      select: "C",
    },
    {
      speaker: "examiner",
      text: "How do her dreams affect the people around her, and what does that suggest about how prophecy works in the story?",
      start: 14.0,
      end: 18.6,
      probe: true,
    },
  ],
}

export const clatScript: ReplayScript = {
  product: "clat",
  durationSec: 24,
  timerStartSec: 2 * 60 + 14,
  countDown: false,
  totalQuestions: 10,
  passage: {
    label: "Passage 1 of 2",
    chapter: "Constitutional Law",
    section: "Fundamental Rights",
    text:
      "Article 14 of the Constitution of India guarantees to every person equality before the law and equal protection of the laws within the territory of India. The phrase 'equality before the law' is a negative concept that ensures the absence of any special privilege in favour of any individual, while 'equal protection of the laws' is a positive concept that requires the State to treat similarly situated persons in a similar manner.\n\nHowever, Article 14 does not mandate absolute equality. The Supreme Court, in State of West Bengal v Anwar Ali Sarkar (AIR 1952 SC 75), established the 'reasonable classification' test. Under this test, a classification made by the State is permissible if it satisfies two conditions: first, the classification must be based on an intelligible differentia, that is, there must be a distinguishable difference between those grouped together and those left out; second, the differentia must have a rational nexus to the object sought to be achieved by the statute in question.\n\nSubsequently, the Supreme Court in E.P. Royappa v State of Tamil Nadu (1974) expanded the scope of Article 14 beyond the classification test.",
  },
  questions: [
    {
      number: 1,
      difficulty: "foundation",
      text: "Which of the following best describes the two-fold test established in Anwar Ali Sarkar for permissible classification under Article 14?",
      options: [
        "The classification must be based on economic criteria, and it must have received judicial approval before implementation.",
        "The classification must be based on an intelligible differentia, and the differentia must have a rational nexus to the object of the legislation.",
        "The classification must be approved by Parliament, and it must apply uniformly across all States.",
        "The classification must benefit the weaker sections of society, and it must not violate any Directive Principles.",
      ],
    },
    {
      number: 2,
      difficulty: "foundation",
      text: "Applying the principles discussed in the passage, which of the following arguments would be strongest for Rahul in challenging the regulation?",
      options: [
        "The regulation violates Article 14 because the Municipal Corporation does not have the authority to impose hygiene certifications on food vendors.",
        "The regulation violates Article 14 because Rs. 25,000 is an unreasonably high fee and constitutes an indirect tax on street vendors.",
        "The regulation violates Article 14 because the classification between street vendors and restaurants lacks a rational nexus to the object of ensuring hygiene near schools, since both serve food to the same population.",
        "The regulation violates Article 14 because Rahul has been operating for twelve years and has acquired a right to carry on his business without additional costs.",
      ],
    },
  ],
  turns: [
    {
      speaker: "examiner",
      text: "Question 1: Which of the following best describes the two-fold test established in Anwar Ali Sarkar for permissible classification under Article 14? Take a look at the options on your screen.",
      start: 0.4,
      end: 7.6,
    },
    {
      speaker: "student",
      text: "B. The group has to be based on an intelligible differentia, a real difference between who is in and who is left out, and that difference has to have a rational nexus with what the law is trying to achieve.",
      start: 8.4,
      end: 15.6,
      select: "B",
    },
    {
      speaker: "examiner",
      text: "We'll move on. Question 2: Applying the principles discussed in the passage, which of the following arguments would be strongest for Rahul in challenging the regulation?",
      start: 16.4,
      end: 22.4,
      question: 1,
    },
  ],
}
