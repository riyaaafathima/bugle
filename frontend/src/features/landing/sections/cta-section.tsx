import { ArrowRight } from 'lucide-react'

import { Button } from '@/components/ui/button'

export function CtaSection() {
  return (
    <section className="pb-24 pt-4 sm:pb-28">
      <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
        <div className="relative overflow-hidden rounded-2xl border border-primary/15 bg-card/40 px-6 py-10 sm:px-10 sm:py-12">
          <div
            aria-hidden
            className="pointer-events-none absolute inset-0 bg-[radial-gradient(ellipse_60%_80%_at_0%_0%,oklch(0.9_0.22_128_/0.12),transparent_55%)]"
          />
          <div className="relative grid gap-8 lg:grid-cols-[minmax(0,1fr)_minmax(0,1.1fr)] lg:items-center">
            <div className="space-y-3">
              <h2 className="text-balance text-3xl font-semibold tracking-tight sm:text-4xl">
                Ship with confidence in your next release
              </h2>
              <p className="max-w-xl text-pretty text-base leading-relaxed text-muted-foreground">
                Point Bugle at a repository and get a structured investigation across dependencies,
                modules, and suspicious code paths—before issues reach production.
              </p>
              <Button asChild variant="outline" className="mt-1 h-10 border-border/70 bg-background/25">
                <a href="#docs">
                  Read the docs
                  <ArrowRight className="size-4" aria-hidden />
                </a>
              </Button>
            </div>
            <div className="flex justify-start lg:justify-end">
              <Button asChild className="h-11 px-5">
                <a href="#analyze">
                  Analyze a repository
                  <ArrowRight className="size-4" aria-hidden />
                </a>
              </Button>
            </div>
          </div>
        </div>
      </div>
    </section>
  )
}