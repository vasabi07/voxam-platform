"use client"

import { useEffect, useState } from "react"
import { MeshGradient } from "@paper-design/shaders-react"

interface MeshGradientBgProps {
  colors?: string[]
  speed?: number
  distortion?: number
  swirl?: number
  className?: string
  veilClassName?: string
}

export function MeshGradientBg({
  colors = ["#000000", "#1a0f00", "#3d2200", "#f59e0b"],
  speed = 0.3,
  distortion = 0.6,
  swirl = 0.5,
  className = "",
  veilClassName = "bg-black/30",
}: MeshGradientBgProps) {
  const [dimensions, setDimensions] = useState({ width: 1920, height: 1080 })
  const [mounted, setMounted] = useState(false)

  useEffect(() => {
    setMounted(true)
    const update = () =>
      setDimensions({
        width: window.innerWidth,
        height: window.innerHeight,
      })
    update()
    window.addEventListener("resize", update)
    return () => window.removeEventListener("resize", update)
  }, [])

  if (!mounted) return null

  return (
    <div className={`fixed inset-0 w-screen h-screen ${className}`}>
      <MeshGradient
        width={dimensions.width}
        height={dimensions.height}
        colors={colors}
        distortion={distortion}
        swirl={swirl}
        grainMixer={0}
        grainOverlay={0}
        speed={speed}
      />
      <div className={`absolute inset-0 pointer-events-none ${veilClassName}`} />
    </div>
  )
}
