import { Bug } from 'lucide-react'
import { Link } from 'react-router'

import { cn } from '@/lib/utils'

type BugleLogoProps = {
  className?: string
  showWordmark?: boolean
}

export function BugleLogo({ className, showWordmark = true }: BugleLogoProps) {
  return (
    <Link
      to="/"
      className={cn('group inline-flex items-center gap-2.5 rounded-lg outline-none', className)}
      aria-label="Bugle home"
    >
      <span className="grid size-8 place-items-center rounded-lg text-[#00D9A5] transition-colors group-hover:text-[#1BE3B2]">
        <Bug className="size-5" strokeWidth={2.25} aria-hidden />
      </span>
      {showWordmark && (
        <span className="text-[1.05rem] font-semibold tracking-tight text-[#E8F5F1]">Bugle</span>
      )}
    </Link>
  )
}