import gsap from 'gsap'
import { Check, Loader2 } from 'lucide-react'
import { useLayoutEffect, useRef } from 'react'

import type { AnalysisStage } from '@/features/scanning/lib/analysis-stages'
import { cn } from '@/lib/utils'

type ScanningPanelProps = {
  open: boolean
  heading: string
  repositoryLabel: string
  stages: AnalysisStage[]
  description?: string
  className?: string
}

function prefersReducedMotion(): boolean {
  return window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches ?? false
}

function StageIcon({ status }: { status: AnalysisStage['status'] }) {
  if (status === 'complete') {
    return (
      <span className="grid size-5 place-items-center rounded-full bg-[#00D9A5] text-[#000B09]">
        <Check className="size-3" strokeWidth={2.5} aria-hidden />
      </span>
    )
  }

  if (status === 'active') {
    return (
      <span className="relative grid size-5 place-items-center">
        <span className="bugle-scan-pulse absolute size-5 rounded-full border border-[#00D9A5]/70" />
        <Loader2 className="size-3.5 animate-spin text-[#00D9A5]" aria-hidden />
      </span>
    )
  }

  return (
    <span className="grid size-5 place-items-center" aria-hidden>
      <span className="size-2.5 rounded-full border border-[#E8F5F1]/25" />
    </span>
  )
}

export function ScanningPanel({
  open,
  heading,
  repositoryLabel,
  stages,
  description,
  className,
}: ScanningPanelProps) {
  const panelRef = useRef<HTMLDivElement>(null)
  const wasOpenRef = useRef(false)

  useLayoutEffect(() => {
    const node = panelRef.current
    if (!node) {
      return
    }

    const reduce = prefersReducedMotion()
    gsap.killTweensOf(node)

    if (open) {
      wasOpenRef.current = true
      gsap.fromTo(
        node,
        { autoAlpha: 0, y: reduce ? 0 : 18, scale: reduce ? 1 : 0.98 },
        {
          autoAlpha: 1,
          y: 0,
          scale: 1,
          duration: reduce ? 0 : 0.7,
          ease: 'power2.out',
        },
      )
    } else if (wasOpenRef.current) {
      gsap.to(node, {
        autoAlpha: 0,
        y: reduce ? 0 : 10,
        duration: reduce ? 0 : 0.35,
        ease: 'power2.in',
      })
    } else {
      gsap.set(node, { autoAlpha: 0, y: 0, scale: 1 })
    }

    return () => {
      gsap.killTweensOf(node)
    }
  }, [open])

  return (
    <div
      ref={panelRef}
      role="status"
      aria-live="polite"
      aria-hidden={open ? undefined : true}
      inert={!open || undefined}
      className={cn(
        'w-full max-w-md max-h-[calc(100dvh-5.5rem)] overflow-y-auto overscroll-contain rounded-2xl border border-[#16866B]/40 bg-[#000B09]/82 p-5 shadow-[0_0_48px_rgba(0,217,165,0.12)] backdrop-blur-md sm:p-6',
        className,
        !open && 'pointer-events-none',
      )}
      style={{ visibility: 'hidden' }}
    >
      <p className="text-xs font-medium tracking-[0.14em] text-[#00D9A5] uppercase">
        {heading}
      </p>
      <p className="mt-2 truncate text-base font-medium text-[#E8F5F1] sm:text-lg">
        {repositoryLabel}
      </p>
      {description ? (
        <p className="mt-2 text-sm leading-relaxed text-[#E8F5F1]/65">{description}</p>
      ) : null}

      <ol className="mt-5 space-y-3">
        {stages.map((stage) => (
          <li
            key={stage.id}
            aria-current={stage.status === 'active' ? 'step' : undefined}
            className={cn(
              'flex items-center gap-3 text-sm',
              stage.status === 'pending' && 'text-[#E8F5F1]/40',
              stage.status === 'active' && 'text-[#E8F5F1]',
              stage.status === 'complete' && 'text-[#00D9A5]',
            )}
          >
            <StageIcon status={stage.status} />
            <span>{stage.label}</span>
          </li>
        ))}
      </ol>
    </div>
  )
}
