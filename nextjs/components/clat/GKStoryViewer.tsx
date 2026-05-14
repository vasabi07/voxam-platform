"use client"

import { useState, useCallback, useEffect, useRef } from "react"
import { ChevronLeft, ChevronRight } from "lucide-react"

// ---- Types ------------------------------------------------------------------

interface GKQuestion {
  question_id: string
  text: string
  options: string[]
  correct_answer: string
  bloom_level: string
  difficulty: string
}

export interface GKNugget {
  block_id: string
  title: string
  category: string
  content: string
  key_facts: string[]
  why_clat_relevant: string
  nugget_type: string
  source_urls: string[]
  card_url: string
  questions: GKQuestion[]
}

interface GKStoryViewerProps {
  nuggets: GKNugget[]
  date: string
  apiUrl: string
}

// ---- Category colors --------------------------------------------------------

const CATEGORY_COLORS: Record<string, string> = {
  "Legal Affairs": "#E8C547",
  "National Affairs": "#7dd3fc",
  "Economy & Finance": "#34d399",
  "International Affairs": "#c084fc",
  "Government Schemes": "#fb923c",
  "Science & Technology": "#60a5fa",
  "Environment": "#4ade80",
  "Sports": "#f87171",
  "Awards & Appointments": "#fbbf24",
}

function getCategoryColor(category: string): string {
  return CATEGORY_COLORS[category] || "#E8C547"
}

// ---- Main component ---------------------------------------------------------

export function GKStoryViewer({ nuggets, date, apiUrl }: GKStoryViewerProps) {
  const [storyIndex, setStoryIndex] = useState(0)
  // Each story has 2 or 3 slides: [card image, quiz, answer-reveal]
  // If no quiz question exists, it's just [card image]
  const [slideIndex, setSlideIndex] = useState(0)
  const [selectedOption, setSelectedOption] = useState<string | null>(null)
  const [showAnswer, setShowAnswer] = useState(false)
  const containerRef = useRef<HTMLDivElement>(null)

  const nugget = nuggets[storyIndex]
  const hasQuiz = nugget?.questions?.length > 0
  const quiz = hasQuiz ? nugget.questions[0] : null
  const totalSlides = hasQuiz ? (showAnswer ? 3 : 2) : 1
  const isLastStory = storyIndex >= nuggets.length - 1

  // Reset slide state when story changes
  useEffect(() => {
    setSlideIndex(0)
    setSelectedOption(null)
    setShowAnswer(false)
  }, [storyIndex])

  const goNext = useCallback(() => {
    if (slideIndex === 0 && hasQuiz) {
      // Card → Quiz
      setSlideIndex(1)
    } else if (slideIndex === 1 && showAnswer) {
      // Quiz (answered) → next story
      if (!isLastStory) {
        setStoryIndex((i) => i + 1)
      }
    } else if (slideIndex === 0 && !hasQuiz) {
      // No quiz → next story
      if (!isLastStory) {
        setStoryIndex((i) => i + 1)
      }
    }
  }, [slideIndex, hasQuiz, showAnswer, isLastStory])

  const goPrev = useCallback(() => {
    if (slideIndex > 0) {
      setSlideIndex((i) => i - 1)
      if (slideIndex === 1) {
        setSelectedOption(null)
        setShowAnswer(false)
      }
    } else if (storyIndex > 0) {
      setStoryIndex((i) => i - 1)
    }
  }, [slideIndex, storyIndex])

  const handleOptionSelect = (option: string) => {
    if (selectedOption) return // Already answered
    setSelectedOption(option)
    setShowAnswer(true)
  }

  // Keyboard navigation
  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === "ArrowRight" || e.key === " ") {
        e.preventDefault()
        goNext()
      } else if (e.key === "ArrowLeft") {
        e.preventDefault()
        goPrev()
      }
    }
    window.addEventListener("keydown", handler)
    return () => window.removeEventListener("keydown", handler)
  }, [goNext, goPrev])

  // Touch swipe
  const touchStartX = useRef(0)
  const handleTouchStart = (e: React.TouchEvent) => {
    touchStartX.current = e.touches[0].clientX
  }
  const handleTouchEnd = (e: React.TouchEvent) => {
    const diff = touchStartX.current - e.changedTouches[0].clientX
    if (Math.abs(diff) > 50) {
      if (diff > 0) goNext()
      else goPrev()
    }
  }

  if (!nugget) return null

  const categoryColor = getCategoryColor(nugget.category)
  const formattedDate = formatDisplayDate(date)

  return (
    <div
      ref={containerRef}
      className="relative flex h-full w-full flex-col items-center justify-center bg-[#0A0A0A]"
      onTouchStart={handleTouchStart}
      onTouchEnd={handleTouchEnd}
    >
      {/* Progress bars */}
      <div className="absolute top-0 left-0 right-0 z-20 flex gap-1 px-3 pt-3">
        {nuggets.map((_, i) => (
          <div
            key={i}
            className="h-[3px] flex-1 rounded-full overflow-hidden"
            style={{ backgroundColor: "rgba(255,255,255,0.2)" }}
          >
            <div
              className="h-full rounded-full transition-all duration-300"
              style={{
                backgroundColor: "#E8C547",
                width:
                  i < storyIndex
                    ? "100%"
                    : i === storyIndex
                    ? `${((slideIndex + 1) / (hasQuiz ? (showAnswer ? 3 : 2) : 1)) * 100}%`
                    : "0%",
              }}
            />
          </div>
        ))}
      </div>

      {/* Story counter */}
      <div
        className="absolute top-5 right-4 z-20 text-xs tracking-[0.15em] font-medium"
        style={{ color: "#BFBFBF", fontFamily: "'Inter', sans-serif" }}
      >
        {storyIndex + 1} / {nuggets.length}
      </div>

      {/* Tap zones */}
      <div
        className="absolute left-0 top-0 bottom-0 w-1/3 z-10 cursor-pointer"
        onClick={goPrev}
        aria-label="Previous"
      />
      <div
        className="absolute right-0 top-0 bottom-0 w-1/3 z-10 cursor-pointer"
        onClick={goNext}
        aria-label="Next"
      />

      {/* Slide content */}
      <div className="relative w-full max-w-[480px] mx-auto px-4 flex-1 flex items-center justify-center min-h-0">
        {slideIndex === 0 && (
          <CardSlide
            nugget={nugget}
            apiUrl={apiUrl}
            categoryColor={categoryColor}
          />
        )}

        {slideIndex === 1 && quiz && (
          <QuizSlide
            quiz={quiz}
            nugget={nugget}
            selectedOption={selectedOption}
            showAnswer={showAnswer}
            onSelect={handleOptionSelect}
            categoryColor={categoryColor}
          />
        )}
      </div>

      {/* Navigation hint */}
      <div className="absolute bottom-4 left-0 right-0 flex justify-center gap-2 z-20">
        <button
          onClick={goPrev}
          className="p-2 rounded-full text-[#BFBFBF] hover:text-white transition-colors"
          aria-label="Previous"
          disabled={storyIndex === 0 && slideIndex === 0}
        >
          <ChevronLeft size={20} />
        </button>
        <div className="flex items-center gap-1.5">
          {nuggets.map((_, i) => (
            <button
              key={i}
              onClick={() => setStoryIndex(i)}
              className="h-2 rounded-full transition-all duration-300"
              style={{
                width: i === storyIndex ? 20 : 8,
                backgroundColor:
                  i === storyIndex ? "#E8C547" : "rgba(255,255,255,0.25)",
              }}
              aria-label={`Story ${i + 1}`}
            />
          ))}
        </div>
        <button
          onClick={goNext}
          className="p-2 rounded-full text-[#BFBFBF] hover:text-white transition-colors"
          aria-label="Next"
          disabled={isLastStory && (slideIndex >= totalSlides - 1 || (!hasQuiz && slideIndex === 0))}
        >
          <ChevronRight size={20} />
        </button>
      </div>
    </div>
  )
}

// ---- Card Slide (pre-rendered image from R2) --------------------------------

function CardSlide({
  nugget,
  apiUrl,
  categoryColor,
}: {
  nugget: GKNugget
  apiUrl: string
  categoryColor: string
}) {
  const [imgError, setImgError] = useState(false)
  const imgSrc = `${apiUrl}${nugget.card_url}`

  if (imgError) {
    // Fallback: render key info as text if image fails to load
    return (
      <div
        className="w-full rounded-xl overflow-hidden shadow-2xl"
        style={{ backgroundColor: "#F5F0E8" }}
      >
        <div
          className="px-5 py-3 border-b-[3px]"
          style={{
            backgroundColor: "#0A0A0A",
            borderColor: categoryColor,
          }}
        >
          <span
            className="text-xs font-bold tracking-[0.12em] uppercase"
            style={{ color: categoryColor }}
          >
            {nugget.category}
          </span>
        </div>
        <div className="p-6">
          <h2
            className="text-2xl font-bold leading-tight mb-4"
            style={{
              fontFamily: "Georgia, serif",
              color: "#0A0A0A",
            }}
          >
            {nugget.title}
          </h2>
          <ul className="space-y-2">
            {nugget.key_facts?.slice(0, 4).map((fact, i) => (
              <li
                key={i}
                className="flex gap-2 text-sm"
                style={{ color: "#0A0A0A" }}
              >
                <span style={{ color: categoryColor }}>•</span>
                <span>{fact}</span>
              </li>
            ))}
          </ul>
          {nugget.why_clat_relevant && (
            <div
              className="mt-4 p-3 rounded-lg border-l-4"
              style={{
                backgroundColor: "#0A0A0A",
                borderColor: categoryColor,
              }}
            >
              <p
                className="text-xs font-bold tracking-[0.1em] uppercase mb-1"
                style={{ color: categoryColor }}
              >
                WHY THIS MATTERS FOR CLAT
              </p>
              <p className="text-sm text-[#BFBFBF] leading-relaxed">
                {nugget.why_clat_relevant}
              </p>
            </div>
          )}
        </div>
      </div>
    )
  }

  return (
    <div className="w-full flex items-center justify-center">
      <img
        src={imgSrc}
        alt={nugget.title}
        className="w-full max-h-[75vh] rounded-xl shadow-2xl object-contain"
        onError={() => setImgError(true)}
        loading="eager"
        draggable={false}
      />
    </div>
  )
}

// ---- Quiz Slide -------------------------------------------------------------

function QuizSlide({
  quiz,
  nugget,
  selectedOption,
  showAnswer,
  onSelect,
  categoryColor,
}: {
  quiz: GKQuestion
  nugget: GKNugget
  selectedOption: string | null
  showAnswer: boolean
  onSelect: (option: string) => void
  categoryColor: string
}) {
  const options = quiz.options || []

  return (
    <div className="w-full space-y-5">
      {/* Category tag */}
      <div className="flex items-center gap-2">
        <div
          className="h-1 w-6 rounded-full"
          style={{ backgroundColor: categoryColor }}
        />
        <span
          className="text-xs font-bold tracking-[0.15em] uppercase"
          style={{ color: categoryColor, fontFamily: "'Inter', sans-serif" }}
        >
          QUICK QUIZ
        </span>
      </div>

      {/* Question */}
      <h3
        className="text-lg font-semibold leading-snug text-white"
        style={{ fontFamily: "Georgia, serif" }}
      >
        {quiz.text}
      </h3>

      {/* Options */}
      <div className="space-y-3">
        {options.map((option, i) => {
          const letter = String.fromCharCode(65 + i) // A, B, C, D
          const isSelected = selectedOption === option
          const isCorrect = option === quiz.correct_answer
          const answered = showAnswer

          let borderColor = "rgba(255,255,255,0.12)"
          let bgColor = "rgba(255,255,255,0.04)"
          let textColor = "#e8e6df"
          let letterBg = "rgba(255,255,255,0.08)"
          let letterColor = "#BFBFBF"

          if (answered) {
            if (isCorrect) {
              borderColor = "#34d399"
              bgColor = "rgba(52, 211, 153, 0.12)"
              textColor = "#34d399"
              letterBg = "#34d399"
              letterColor = "#0A0A0A"
            } else if (isSelected && !isCorrect) {
              borderColor = "#f87171"
              bgColor = "rgba(248, 113, 113, 0.12)"
              textColor = "#f87171"
              letterBg = "#f87171"
              letterColor = "#0A0A0A"
            } else {
              textColor = "#5a5a55"
              borderColor = "rgba(255,255,255,0.06)"
              bgColor = "transparent"
            }
          }

          return (
            <button
              key={i}
              onClick={() => onSelect(option)}
              disabled={answered}
              className="w-full flex items-center gap-3 px-4 py-3.5 rounded-xl text-left transition-all duration-200"
              style={{
                border: `1.5px solid ${borderColor}`,
                backgroundColor: bgColor,
                cursor: answered ? "default" : "pointer",
              }}
            >
              <span
                className="flex-shrink-0 w-8 h-8 flex items-center justify-center rounded-lg text-sm font-bold"
                style={{
                  backgroundColor: letterBg,
                  color: letterColor,
                  fontFamily: "'Inter', sans-serif",
                }}
              >
                {letter}
              </span>
              <span
                className="text-sm leading-snug"
                style={{
                  color: textColor,
                  fontFamily: "'Inter', sans-serif",
                }}
              >
                {option}
              </span>
              {answered && isCorrect && (
                <span className="ml-auto text-xs font-bold text-[#34d399]">
                  ✓
                </span>
              )}
              {answered && isSelected && !isCorrect && (
                <span className="ml-auto text-xs font-bold text-[#f87171]">
                  ✗
                </span>
              )}
            </button>
          )
        })}
      </div>

      {/* Answer explanation */}
      {showAnswer && (
        <div
          className="rounded-xl p-4 border-l-4 animate-in fade-in slide-in-from-bottom-2 duration-300"
          style={{
            backgroundColor: "rgba(255,255,255,0.04)",
            borderColor: categoryColor,
          }}
        >
          <p
            className="text-xs font-bold tracking-[0.1em] uppercase mb-2"
            style={{ color: categoryColor, fontFamily: "'Inter', sans-serif" }}
          >
            {selectedOption === quiz.correct_answer
              ? "CORRECT!"
              : `ANSWER: ${quiz.correct_answer}`}
          </p>
          <p
            className="text-sm leading-relaxed text-[#BFBFBF]"
            style={{ fontFamily: "'Inter', sans-serif" }}
          >
            {nugget.why_clat_relevant}
          </p>
        </div>
      )}

      {/* Tap to continue hint */}
      {showAnswer && (
        <p className="text-center text-xs text-[#5a5a55] animate-pulse">
          Tap → for next story
        </p>
      )}
    </div>
  )
}

// ---- Helpers ----------------------------------------------------------------

function formatDisplayDate(dateStr: string): string {
  const d = new Date(dateStr + "T00:00:00")
  const months = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December",
  ]
  return `${d.getDate()} ${months[d.getMonth()]} ${d.getFullYear()}`
}
