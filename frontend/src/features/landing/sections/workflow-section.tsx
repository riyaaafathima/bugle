import {
  Bot,
  GitBranchPlus,
  Network,
  ScanSearch,
  ShieldCheck,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

import { cn } from '@/lib/utils'

type WorkflowStep = {
  step: number
  title: string
  description: string
  icon: LucideIcon
}

const STEPS: WorkflowStep[] = [
  {
    step: 1,
    title: 'Connect your GitHub repository',
    description: 'Point Bugle at a repository URL and choose the branch you want analyzed.',
    icon: GitBranchPlus,
  },
  {
    step: 2,
    title: 'Parse source with Tree-sitter',
    description: 'Multi-language grammars extract functions, imports, and symbols across the tree.',
    icon: ScanSearch,
  },
  {
    step: 3,
    title: 'Build structure and dependencies',
    description: 'Construct module relationships and a navigable dependency graph for investigation.',
    icon: Network,
  },
  {
    step: 4,
    title: 'Investigate bugs with AI',
    description: 'Agents traverse the graph to probe suspicious paths and rank likely defects.',
    icon: Bot,
  },
  {
    step: 5,
    title: 'Review findings with evidence',
    description: 'Each finding links to the exact code spans, context, and severity metadata.',
    icon: ShieldCheck,
  },
]

export function WorkflowSection() {
  return (
    <section
      id="how-it-works"
      className="border-t border-border/50 bg-background/30 py-20 sm:py-24"
    >
      <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
        <div className="max-w-2xl space-y-3">
          <p className="text-sm font-medium uppercase tracking-[0.16em] text-primary">
            How it works
          </p>
          <h2 className="text-balance text-3xl font-semibold tracking-tight sm:text-4xl">
            From repository URL to evidence-backed findings
          </h2>
          <p className="text-pretty text-base leading-relaxed text-muted-foreground sm:text-lg">
            Bugle mirrors how experienced engineers investigate: understand structure first, follow
            dependencies, then validate hypotheses against real code.
          </p>
        </div>

        <ol className="relative mt-12 grid gap-5 lg:grid-cols-5">
          <div
            aria-hidden
            className="pointer-events-none absolute left-0 right-0 top-12 hidden h-px bg-gradient-to-r from-transparent via-primary/35 to-transparent lg:block"
          />
          {STEPS.map((item, index) => (
            <li key={item.step} className="relative">
              <article
                className={cn(
                  'flex h-full flex-col rounded-xl border border-border/60 bg-card/35 p-5 backdrop-blur-md transition-colors hover:border-primary/25 hover:bg-card/50',
                )}
              >
                <div className="mb-4 flex items-center justify-between gap-3">
                  <span className="inline-flex size-9 items-center justify-center rounded-lg border border-primary/20 bg-primary/10 text-primary">
                    <item.icon className="size-4" aria-hidden />
                  </span>
                  <span className="font-mono text-xs text-muted-foreground">
                    {String(item.step).padStart(2, '0')}
                  </span>
                </div>
                <h3 className="text-base font-medium leading-snug text-foreground">{item.title}</h3>
                <p className="mt-2 text-sm leading-relaxed text-muted-foreground">
                  {item.description}
                </p>
                {index < STEPS.length - 1 && (
                  <span
                    aria-hidden
                    className="absolute -right-3 top-1/2 hidden size-2 -translate-y-1/2 rounded-full bg-primary/70 lg:block"
                  />
                )}
              </article>
            </li>
          ))}
        </ol>
      </div>
    </section>
  )
}