import { GitPullRequest } from 'lucide-react'

import { BugleLogo } from '@/features/landing/components/bugle-logo'

const COPYRIGHT_YEAR = 2026

const FOOTER_LINKS = [
  { href: '#product', label: 'Product' },
  { href: '#how-it-works', label: 'How it works' },
  { href: '#features', label: 'Features' },
  { href: '#docs', label: 'Documentation' },
] as const

export function Footer() {
  return (
    <footer className="border-t border-border/60 bg-background/40">
      <div className="mx-auto flex max-w-6xl flex-col gap-8 px-4 py-10 sm:px-6 lg:flex-row lg:items-start lg:justify-between lg:px-8">
        <div className="space-y-3">
          <BugleLogo />
          <p className="max-w-sm text-sm leading-relaxed text-muted-foreground">
            AI-powered repository analysis for teams who want evidence—not guesswork—when hunting
            bugs.
          </p>
        </div>

        <nav aria-label="Footer" className="grid grid-cols-2 gap-2 sm:grid-cols-4 sm:gap-6">
          {FOOTER_LINKS.map((link) => (
            <a
              key={link.href}
              href={link.href}
              className="text-sm text-muted-foreground transition-colors hover:text-foreground"
            >
              {link.label}
            </a>
          ))}
          <a
            href="https://github.com"
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 text-sm text-muted-foreground transition-colors hover:text-foreground"
          >
            <GitPullRequest className="size-3.5" aria-hidden />
            GitHub
          </a>
        </nav>
      </div>
      <div className="border-t border-border/50 py-4 text-center text-xs text-muted-foreground">
        © {COPYRIGHT_YEAR} Bugle. Built for developers who read the graph before the diff.
      </div>
    </footer>
  )
}