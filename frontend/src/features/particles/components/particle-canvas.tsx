import { useEffect, useRef, useState, type RefObject } from 'react'

import {
  createParticleEngine,
  type ParticleEngine,
} from '@/features/particles/lib/create-particle-engine'
import { cn } from '@/lib/utils'

type ParticleCanvasProps = {
  className?: string
  scrollRootRef?: RefObject<HTMLElement | HTMLDivElement | null>
  scanActive?: boolean
}

function ParticleFallback({ className }: { className?: string }) {
  return (
    <div
      aria-hidden
      className={cn(
        'pointer-events-none relative overflow-hidden bg-[#000B09]',
        className,
      )}
    >
      <div className="absolute inset-[18%] rounded-full bg-[radial-gradient(circle_at_35%_30%,rgba(0,217,165,0.42),rgba(22,134,107,0.16)_42%,transparent_70%)] blur-md" />
      <div className="absolute inset-[28%] rounded-full border border-[#00D9A5]/20 shadow-[0_0_48px_rgba(0,217,165,0.14)]" />
    </div>
  )
}

export function ParticleCanvas({
  className,
  scrollRootRef,
  scanActive = false,
}: ParticleCanvasProps) {
  const containerRef = useRef<HTMLDivElement>(null)
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const engineRef = useRef<ParticleEngine | null>(null)
  const scanActiveRef = useRef(scanActive)
  const [webglFailed, setWebglFailed] = useState(false)

  useEffect(() => {
    scanActiveRef.current = scanActive
    engineRef.current?.setScanActive(scanActive)
  }, [scanActive])

  useEffect(() => {
    const container = containerRef.current
    const canvas = canvasRef.current
    if (!container || !canvas) {
      return
    }

    const engine = createParticleEngine(canvas, container, {
      getScrollRoot: () => scrollRootRef?.current ?? null,
    })
    if (!engine) {
      setWebglFailed(true)
      return
    }

    engineRef.current = engine
    engine.setScanActive(scanActiveRef.current)

    return () => {
      engineRef.current = null
      engine.dispose()
    }
  }, [scrollRootRef])

  if (webglFailed) {
    return <ParticleFallback className={className} />
  }

  return (
    <div
      ref={containerRef}
      aria-hidden
      className={cn(
        'pointer-events-none relative overflow-hidden bg-[#000B09]',
        className,
      )}
    >
      <canvas
        ref={canvasRef}
        className="pointer-events-none absolute inset-0 block size-full max-w-full"
      />
    </div>
  )
}
