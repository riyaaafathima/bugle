import {
  Braces,
  FileSearch,
  GitFork,
  Layers3,
  Sparkles,
} from 'lucide-react'
import type { LucideIcon } from 'lucide-react'

import { Card, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

type Feature = {
  title: string
  description: string
  icon: LucideIcon
}

const FEATURES: Feature[] = [
  {
    title: 'Multi-language parsing',
    description:
      'Tree-sitter grammars extract symbols consistently across TypeScript, Python, Go, and more.',
    icon: Braces,
  },
  {
    title: 'Dependency graph analysis',
    description:
      'Traverse imports and call paths to see how modules interact before bugs are investigated.',
    icon: GitFork,
  },
  {
    title: 'AI-powered investigation',
    description:
      'Agents reason over graph context to surface likely failure modes—not generic lint noise.',
    icon: Sparkles,
  },
  {
    title: 'Code-level evidence',
    description:
      'Every finding ties back to concrete spans, files, and relationships in your repository.',
    icon: FileSearch,
  },
  {
    title: 'Repository structure view',
    description:
      'Explore packages, services, and boundaries with a visualization built for navigation.',
    icon: Layers3,
  },
]

export function FeaturesSection() {
  return (
    <section id="features" className="py-20 sm:py-24">
      <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
        <div className="max-w-2xl space-y-3">
          <p className="text-sm font-medium uppercase tracking-[0.16em] text-primary">Features</p>
          <h2 className="text-balance text-3xl font-semibold tracking-tight sm:text-4xl">
            Built for deep repository understanding
          </h2>
          <p className="text-pretty text-base leading-relaxed text-muted-foreground sm:text-lg">
            Bugle combines static analysis structure with AI investigation—so findings stay
            grounded in how your code actually runs together.
          </p>
        </div>

        <ul className="mt-12 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
          {FEATURES.map((feature) => (
            <li key={feature.title} className={feature.title.includes('structure') ? 'lg:col-span-2' : undefined}>
              <Card className="h-full border-border/60 bg-card/35 backdrop-blur-md transition-colors hover:border-primary/20 hover:bg-card/45">
                <CardHeader>
                  <div className="mb-2 inline-flex size-9 items-center justify-center rounded-lg border border-border/70 bg-background/40 text-primary">
                    <feature.icon className="size-4" aria-hidden />
                  </div>
                  <CardTitle className="text-lg font-medium">{feature.title}</CardTitle>
                  <CardDescription className="text-sm leading-relaxed">
                    {feature.description}
                  </CardDescription>
                </CardHeader>
              </Card>
            </li>
          ))}
        </ul>
      </div>
    </section>
  )
}