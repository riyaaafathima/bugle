import { GitPullRequest, Menu, X } from 'lucide-react'
import { useState } from 'react'

import { Button } from '@/components/ui/button'
import { BackendConnectionStatus } from '@/features/system/components/backend-connection-status'
import { BugleLogo } from '@/features/landing/components/bugle-logo'
import { cn } from '@/lib/utils'

const NAV_LINKS = [
  { href: '#product', label: 'Product' },
  { href: '#how-it-works', label: 'How it works' },
  { href: '#features', label: 'Features' },
  { href: '#docs', label: 'Documentation' },
] as const

export function Navbar() {
  const [mobileOpen, setMobileOpen] = useState(false)

  return (
    <header className="sticky top-0 z-50 border-b border-border/60 bg-background/55 backdrop-blur-xl supports-[backdrop-filter]:bg-background/40">
      <div className="mx-auto flex max-w-6xl items-center gap-4 px-4 py-3 sm:px-6 lg:px-8">
        <BugleLogo />

        <nav
          aria-label="Primary"
          className="ml-2 hidden items-center gap-1 md:flex"
        >
          {NAV_LINKS.map((link) => (
            <a
              key={link.href}
              href={link.href}
              className="rounded-md px-3 py-1.5 text-sm text-muted-foreground transition-colors hover:bg-muted/60 hover:text-foreground"
            >
              {link.label}
            </a>
          ))}
          <a
            href="https://github.com"
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-1.5 rounded-md px-3 py-1.5 text-sm text-muted-foreground transition-colors hover:bg-muted/60 hover:text-foreground"
          >
            <GitPullRequest className="size-3.5" aria-hidden />
            GitHub
          </a>
        </nav>

        <div className="ml-auto hidden items-center gap-3 md:flex">
          <BackendConnectionStatus />
          <Button asChild size="sm" className="h-9 px-4">
            <a href="#analyze">Start analyzing</a>
          </Button>
        </div>

        <Button
          variant="ghost"
          size="icon-sm"
          className="ml-auto md:hidden"
          aria-expanded={mobileOpen}
          aria-controls="mobile-nav"
          aria-label={mobileOpen ? 'Close menu' : 'Open menu'}
          onClick={() => setMobileOpen((open) => !open)}
        >
          {mobileOpen ? <X /> : <Menu />}
        </Button>
      </div>

      <div
        id="mobile-nav"
        className={cn(
          'border-t border-border/50 bg-background/90 backdrop-blur-xl md:hidden',
          mobileOpen ? 'block' : 'hidden',
        )}
      >
        <nav aria-label="Mobile primary" className="mx-auto flex max-w-6xl flex-col gap-1 px-4 py-3">
          {NAV_LINKS.map((link) => (
            <a
              key={link.href}
              href={link.href}
              className="rounded-md px-3 py-2 text-sm text-muted-foreground hover:bg-muted/60 hover:text-foreground"
              onClick={() => setMobileOpen(false)}
            >
              {link.label}
            </a>
          ))}
          <a
            href="https://github.com"
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-2 rounded-md px-3 py-2 text-sm text-muted-foreground hover:bg-muted/60 hover:text-foreground"
          >
            <GitPullRequest className="size-4" aria-hidden />
            GitHub
          </a>
          <div className="flex flex-col gap-3 border-t border-border/50 pt-3">
            <BackendConnectionStatus className="w-fit" />
            <Button asChild className="h-10 w-full">
              <a href="#analyze" onClick={() => setMobileOpen(false)}>
                Start analyzing
              </a>
            </Button>
          </div>
        </nav>
      </div>
    </header>
  )
}