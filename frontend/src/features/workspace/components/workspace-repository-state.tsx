import { AlertTriangle, Link2Off, Loader2, SearchX } from 'lucide-react'
import { Link } from 'react-router'

import { Button } from '@/components/ui/button'
import { WorkspaceEmptyState } from '@/features/workspace/components/workspace-empty-state'
import type { WorkspaceRepositoryView } from '@/features/workspace/lib/use-workspace-repository'

const BACK_LINK_CLASS =
  'inline-flex h-10 items-center rounded-full bg-[#00D9A5] px-5 text-sm font-medium text-[#000B09] focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-[#00D9A5]'

function BackToLanding() {
  return (
    <Link to="/" className={BACK_LINK_CLASS}>
      Register a repository
    </Link>
  )
}

export function WorkspaceRepositoryState({ view }: { view: WorkspaceRepositoryView }) {
  switch (view.state) {
    case 'ready':
      return null
    case 'loading':
      return (
        <div role="status" aria-live="polite">
          <WorkspaceEmptyState
            icon={Loader2}
            eyebrow="Loading"
            title="Loading repository"
            description="Fetching repository details from the Bugle backend."
          />
        </div>
      )
    case 'not-found':
      return (
        <WorkspaceEmptyState
          icon={SearchX}
          eyebrow="404"
          title="Repository not found"
          description={`No repository with ID ${view.repositoryId} is registered. It may have been removed, or the link may be incorrect.`}
        >
          <div className="mt-6">
            <BackToLanding />
          </div>
        </WorkspaceEmptyState>
      )
    case 'invalid-id':
      return (
        <WorkspaceEmptyState
          icon={Link2Off}
          eyebrow="Invalid link"
          title="Invalid repository link"
          description={`"${view.repositoryId}" is not a valid repository ID. Repository links use the ID returned when the repository was registered.`}
        >
          <div className="mt-6">
            <BackToLanding />
          </div>
        </WorkspaceEmptyState>
      )
    case 'error':
      return (
        <div role="alert">
          <WorkspaceEmptyState
            icon={AlertTriangle}
            eyebrow="Error"
            title="Could not load repository"
            description={view.errorMessage ?? 'Something went wrong while loading this repository.'}
          >
            <div className="mt-6 flex flex-wrap items-center gap-3">
              <Button
                type="button"
                onClick={view.retry}
                className="h-10 rounded-full bg-[#00D9A5] px-5 text-[#000B09] hover:bg-[#00D9A5]/90"
              >
                Try again
              </Button>
              <Link to="/" className="text-sm text-[#E8F5F1]/60 hover:text-[#E8F5F1]">
                Back to landing
              </Link>
            </div>
          </WorkspaceEmptyState>
        </div>
      )
  }
}
