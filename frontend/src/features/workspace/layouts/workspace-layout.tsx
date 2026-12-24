import { GitBranch, Menu, X } from 'lucide-react'
import { useState } from 'react'
import { Link, Outlet } from 'react-router'

import { Button } from '@/components/ui/button'
import { BugleLogo } from '@/features/landing/components/bugle-logo'
import { WorkspaceNav } from '@/features/workspace/components/workspace-nav'
import { WorkspaceRepositoryState } from '@/features/workspace/components/workspace-repository-state'
import { useWorkspaceRepository } from '@/features/workspace/lib/use-workspace-repository'

export function WorkspaceLayout() {
  const [mobileOpen, setMobileOpen] = useState(false)
  const repository = useWorkspaceRepository()

  return (
    <div className="h-dvh overflow-hidden bg-[#000B09] text-[#E8F5F1]">
      <div className="flex h-full">
        <aside className="hidden w-60 shrink-0 flex-col border-r border-[#16866B]/20 bg-[#04110E] lg:flex">
          <div className="flex h-16 items-center px-5">
            <BugleLogo />
          </div>
          <div className="flex flex-1 flex-col gap-6 px-3 py-4">
            <WorkspaceNav
              repositoryId={repository.repositoryId}
              label="Repository workspace"
              orientation="vertical"
            />
            <Link
              to="/"
              className="mt-auto rounded-lg px-3 py-2 text-sm text-[#E8F5F1]/55 transition-colors hover:text-[#E8F5F1] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#00D9A5]"
            >
              Back to landing
            </Link>
          </div>
        </aside>

        <div className="flex min-w-0 flex-1 flex-col">
          <header className="sticky top-0 z-40 border-b border-[#16866B]/20 bg-[#000B09]/90 backdrop-blur-md">
            <div className="flex h-16 items-center gap-3 px-4 sm:px-6">
              <div className="lg:hidden">
                <BugleLogo />
              </div>

              <div className="min-w-0 flex-1">
                <p className="truncate text-sm font-medium text-[#E8F5F1]">{repository.displayName}</p>
                <p className="mt-0.5 flex items-center gap-1.5 truncate text-xs text-[#E8F5F1]/50">
                  <GitBranch className="size-3.5 shrink-0" aria-hidden />
                  {repository.branchLabel}
                </p>
              </div>

              <p
                role="status"
                className="hidden rounded-full border border-[#16866B]/35 px-3 py-1 text-xs text-[#E8F5F1]/70 sm:inline-flex"
              >
                {repository.statusLabel}
              </p>

              <Button
                variant="ghost"
                size="icon-sm"
                className="text-[#E8F5F1] lg:hidden"
                aria-expanded={mobileOpen}
                aria-controls="workspace-mobile-nav"
                aria-label={mobileOpen ? 'Close workspace menu' : 'Open workspace menu'}
                onClick={() => setMobileOpen((open) => !open)}
              >
                {mobileOpen ? <X /> : <Menu />}
              </Button>
            </div>

            <div className="border-t border-[#16866B]/15 px-3 py-2 lg:hidden">
              <p role="status" className="mb-2 px-1 text-xs text-[#E8F5F1]/60 sm:hidden">
                {repository.statusLabel}
              </p>
              <WorkspaceNav
                repositoryId={repository.repositoryId}
                label="Repository workspace tabs"
              />
            </div>

            {mobileOpen ? (
              <div
                id="workspace-mobile-nav"
                className="border-t border-[#16866B]/15 bg-[#04110E] px-3 py-3 lg:hidden"
              >
                <WorkspaceNav
                  repositoryId={repository.repositoryId}
                  label="Repository workspace menu"
                  orientation="vertical"
                  onNavigate={() => setMobileOpen(false)}
                />
                <Link
                  to="/"
                  onClick={() => setMobileOpen(false)}
                  className="mt-2 block rounded-lg px-3 py-2 text-sm text-[#E8F5F1]/60 hover:text-[#E8F5F1]"
                >
                  Back to landing
                </Link>
              </div>
            ) : null}
          </header>

          <main className="min-h-0 flex-1 overflow-auto px-4 py-6 sm:px-6 lg:px-8">
            {repository.state === 'ready' ? (
              <Outlet />
            ) : (
              <WorkspaceRepositoryState view={repository} />
            )}
          </main>
        </div>
      </div>
    </div>
  )
}
