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
  { href: '#docs', label: 'Docs' },
] as const

const NAV_LINK_CLASS =
  'rounded-md px-3 py-1.5 text-sm text-[#E8F5F1]/60 transition-colors hover:text-[#E8F5F1] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#00D9A5]'

export function Navbar() {
  const [mobileOpen, setMobileOpen] = useState(false)

  return (
    <header className="sticky top-0 z-50 bg-[#000B09]/60 backdrop-blur-md supports-[backdrop-filter]:bg-[#000B09]/35">
      <div className="mx-auto flex h-16 max-w-6xl items-center gap-4 px-5 sm:px-8 lg:px-10">
        <BugleLogo />

        <nav aria-label="Primary" className="ml-auto hidden items-center gap-1 md:flex">
          {NAV_LINKS.map((link) => (
            <a key={link.href} href={link.href} className={NAV_LINK_CLASS}>
              {link.label}
            </a>
          ))}
        </nav>

        <div className="hidden items-center gap-3 md:flex">
          <BackendConnectionStatus className="hidden border-[#16866B]/30 bg-transparent text-xs xl:inline-flex" />
          <a
            href="#analyze"
            className="inline-flex h-9 items-center rounded-full border border-[#00D9A5]/45 px-4 text-sm font-medium text-[#E8F5F1] transition-colors hover:border-[#00D9A5] hover:bg-[#00D9A5]/10 focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#00D9A5]"
          >
            Get started
          </a>
        </div>

        <Button
          variant="ghost"
          size="icon-sm"
          className="ml-auto text-[#E8F5F1] md:hidden"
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
          'border-t border-[#16866B]/20 bg-[#000B09]/95 backdrop-blur-xl md:hidden',
          mobileOpen ? 'block' : 'hidden',
        )}
      >
        <nav aria-label="Mobile primary" className="mx-auto flex max-w-6xl flex-col gap-1 px-5 py-3">
          {NAV_LINKS.map((link) => (
            <a
              key={link.href}
              href={link.href}
              className="rounded-md px-3 py-2 text-sm text-[#E8F5F1]/70 hover:text-[#E8F5F1]"
              onClick={() => setMobileOpen(false)}
            >
              {link.label}
            </a>
          ))}
          <a
            href="https://github.com"
            target="_blank"
            rel="noreferrer"
            className="inline-flex items-center gap-2 rounded-md px-3 py-2 text-sm text-[#E8F5F1]/70 hover:text-[#E8F5F1]"
          >
            <GitPullRequest className="size-4" aria-hidden />
            GitHub
          </a>
          <div className="flex flex-col gap-3 border-t border-[#16866B]/20 pt-3">
            <BackendConnectionStatus className="w-fit border-[#16866B]/30 bg-transparent" />
            <a
              href="#analyze"
              onClick={() => setMobileOpen(false)}
              className="inline-flex h-11 items-center justify-center rounded-full bg-[#00D9A5] text-sm font-medium text-[#000B09]"
            >
              Get started
            </a>
          </div>
        </nav>
      </div>
    </header>
  )
}
