"use client"

import { useState, useEffect } from "react"
import { cn } from "@/lib/utils"

interface Feature {
  step: string
  title?: string
  content: string
  image?: string
}

interface FeatureStepsProps {
  features: Feature[]
  className?: string
  title?: string
  autoPlayInterval?: number
  variant?: "dark" | "light"
}

export function FeatureSteps({
  features,
  className,
  title = "How It Works",
  autoPlayInterval = 4000,
  variant = "dark",
}: FeatureStepsProps) {
  const [currentFeature, setCurrentFeature] = useState(0)
  const [progress, setProgress] = useState(0)
  const light = variant === "light"

  useEffect(() => {
    const timer = setInterval(() => {
      if (progress < 100) {
        setProgress((prev) => prev + 100 / (autoPlayInterval / 100))
      } else {
        setCurrentFeature((prev) => (prev + 1) % features.length)
        setProgress(0)
      }
    }, 100)

    return () => clearInterval(timer)
  }, [progress, features.length, autoPlayInterval])

  return (
    <div className={cn("py-24 relative", className)}>
      <div className="container mx-auto px-6">
        <h2
          className="text-4xl md:text-5xl font-bold mb-16 text-center tracking-tight"
          style={{ fontFamily: "'Clash Display', sans-serif" }}
        >
          {title}
        </h2>

        <div className="max-w-2xl mx-auto space-y-6">
          {features.map((feature, index) => (
            <button
              key={index}
              className={cn(
                "flex items-start gap-5 md:gap-6 w-full text-left cursor-pointer transition-opacity duration-400",
                index === currentFeature ? "opacity-100" : "opacity-40"
              )}
              onClick={() => {
                setCurrentFeature(index)
                setProgress(0)
              }}
            >
              <div className="relative flex flex-col items-center">
                <div
                  className={cn(
                    "w-9 h-9 md:w-10 md:h-10 rounded-full flex items-center justify-center border-2 shrink-0 transition-colors duration-300",
                    index === currentFeature
                      ? light
                        ? "bg-primary border-primary text-primary-foreground"
                        : "bg-amber-500 border-amber-500 text-black"
                      : index < currentFeature
                        ? light
                          ? "bg-primary/20 border-primary/40 text-primary"
                          : "bg-amber-500/20 border-amber-500/40 text-amber-400"
                        : light
                          ? "bg-secondary border-border text-muted-foreground"
                          : "bg-white/5 border-white/20 text-white/40"
                  )}
                >
                  {index < currentFeature ? (
                    <span className="text-sm font-bold">&#10003;</span>
                  ) : (
                    <span className="text-sm font-semibold">{index + 1}</span>
                  )}
                </div>
              </div>

              <div className="flex-1 pt-1">
                <h3 className={cn(
                  "text-lg md:text-xl font-semibold",
                  light ? "text-foreground" : "text-white"
                )}>
                  {feature.title || feature.step}
                </h3>
                <p className={cn(
                  "text-sm md:text-base mt-1 leading-relaxed",
                  light ? "text-muted-foreground" : "text-white/50"
                )}>
                  {feature.content}
                </p>
                {index === currentFeature && (
                  <div className={cn(
                    "mt-3 h-0.5 rounded-full overflow-hidden",
                    light ? "bg-secondary" : "bg-white/10"
                  )}>
                    <div
                      className={cn(
                        "h-full rounded-full transition-[width] duration-100 ease-linear",
                        light ? "bg-primary/50" : "bg-amber-500/50"
                      )}
                      style={{ width: `${progress}%` }}
                    />
                  </div>
                )}
              </div>
            </button>
          ))}
        </div>
      </div>
    </div>
  )
}
