import { CheckCircle2, Sparkles } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import { Button } from '@/components/ui/button'
import { AnalysisPreview } from '@/features/landing/components/analysis-preview'
import { RepositoryUrlForm } from '@/features/repositories/components/repository-url-form'

const TRUST_ITEMS = [
  'Tree-sitter parsing',
  'Dependency-aware investigation',
  'Evidence-backed findings',
] as const

export function HeroSection() {
  return (
    <section
      id="product"
      className="relative mx-auto grid max-w-6xl gap-12 px-4 pb-20 pt-14 sm:px-6 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.05fr)] lg:items-center lg:gap-10 lg:px-8 lg:pb-28 lg:pt-20"
    >
      <div className="space-y-8">
        <Badge
          variant="outline"
          className="h-7 gap-1.5 border-primary/25 bg-primary/5 px-3 text-xs text-primary"
        >
          <Sparkles className="size-3.5" aria-hidden />
          Private beta · AI code investigation
        </Badge>

        <div className="space-y-5">
          <h1 className="text-balance text-4xl font-semibold leading-[1.05] tracking-tight text-foreground sm:text-5xl lg:text-[3.35rem]">
            Find and fix bugs
            <br />
            <span className="font-display text-[1.08em] font-normal italic text-primary">
              in your codebase.
            </span>
          </h1>
          <p className="max-w-xl text-pretty text-base leading-relaxed text-muted-foreground sm:text-lg">
            Bugle connects to your GitHub repository, maps structure and dependencies with
            Tree-sitter, then investigates potential defects with AI—surfacing code-level evidence
            you can trust.
          </p>
        </div>

        <div className="space-y-4">
          <RepositoryUrlForm id="analyze" className="max-w-xl" />
          <div className="flex flex-wrap items-center gap-3">
            <Button asChild variant="outline" className="h-10 border-border/70 bg-background/30">
              <a href="#how-it-works">Explore how it works</a>
            </Button>
          </div>
        </div>

        <ul className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:gap-x-5 sm:gap-y-2">
          {TRUST_ITEMS.map((item) => (
            <li
              key={item}
              className="inline-flex items-center gap-2 text-sm text-muted-foreground"
            >
              <CheckCircle2 className="size-4 text-primary" aria-hidden />
              {item}
            </li>
          ))}
        </ul>
      </div>

      <div className="relative lg:justify-self-end">
        <div
          aria-hidden
          className="absolute -inset-6 -z-10 rounded-[2rem] bg-primary/5 blur-2xl"
        />
        <AnalysisPreview className="w-full max-w-xl lg:max-w-none" />
      </div>
    </section>
  )
}