import { BookOpen, ExternalLink } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { Card, CardDescription, CardHeader, CardTitle } from '@/components/ui/card'

export function DocsSection() {
  return (
    <section id="docs" className="border-t border-border/50 bg-background/25 py-16 sm:py-20">
      <div className="mx-auto max-w-6xl px-4 sm:px-6 lg:px-8">
        <Card className="border-border/60 bg-card/30 backdrop-blur-md">
          <CardHeader className="gap-4 sm:flex-row sm:items-center sm:justify-between">
            <div className="space-y-2">
              <CardTitle className="flex items-center gap-2 text-xl font-medium">
                <BookOpen className="size-5 text-primary" aria-hidden />
                Documentation
              </CardTitle>
              <CardDescription className="max-w-2xl text-sm leading-relaxed sm:text-base">
                Learn how Bugle models repositories, builds dependency graphs, and presents
                investigation findings with verifiable code evidence.
              </CardDescription>
            </div>
            <Button asChild variant="outline" className="h-10 shrink-0 border-border/70 bg-background/30">
              <a href="https://github.com" target="_blank" rel="noreferrer">
                View on GitHub
                <ExternalLink className="size-4" aria-hidden />
              </a>
            </Button>
          </CardHeader>
        </Card>
      </div>
    </section>
  )
}