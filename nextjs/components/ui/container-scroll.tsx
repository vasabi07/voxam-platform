"use client"

import { useRef } from "react"
import { motion, useScroll, useTransform } from "motion/react"

interface ContainerScrollProps {
  titleComponent: React.ReactNode
  children: React.ReactNode
  className?: string
}

export function ContainerScroll({
  titleComponent,
  children,
  className = "",
}: ContainerScrollProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const { scrollYProgress } = useScroll({
    target: containerRef,
    offset: ["start end", "end start"],
  })

  const scaleDimensions = useTransform(scrollYProgress, [0.15, 0.55], [0.8, 1])
  const rotate = useTransform(scrollYProgress, [0.15, 0.55], [25, 0])
  const translateY = useTransform(scrollYProgress, [0.15, 0.55], [60, 0])
  const opacity = useTransform(scrollYProgress, [0.1, 0.25], [0, 1])

  return (
    <div
      className={`relative flex items-center justify-center ${className}`}
      ref={containerRef}
    >
      <div className="w-full" style={{ perspective: "1200px" }}>
        <div className="mb-10 md:mb-16">{titleComponent}</div>
        <motion.div
          style={{
            rotateX: rotate,
            scale: scaleDimensions,
            translateY: translateY,
            opacity: opacity,
          }}
          className="mx-auto w-full"
        >
          {children}
        </motion.div>
      </div>
    </div>
  )
}
