import { Bug } from 'lucide-react'

import { cn } from '@/lib/utils'

type BugleLogoProps = {
  className?: string
  showWordmark?: boolean
}

export function BugleLogo({ className, showWordmark = true }: BugleLogoProps) {
  return (
    <a
      href="#"
      className={cn('group inline-flex items-center gap-2.5 rounded-lg outline-none', className)}
      aria-label="Bugle home"
    >
      <span className="grid size-9 place-items-center rounded-lg border border-primary/25 bg-primary/10 text-primary shadow-[0_0_24px_oklch(0.9_0.22_128_/0.15)] transition-colors group-hover:border-primary/40 group-hover:bg-primary/15">
        <Bug className="size-[1.125rem]" strokeWidth={2.25} aria-hidden />
      </span>
      {showWordmark && (
        <span className="text-lg font-semibold tracking-tight text-foreground">Bugle</span>
      )}
    </a>
  )
}