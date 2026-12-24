import { LayoutDashboard } from 'lucide-react'

import { WorkspaceEmptyState } from '@/features/workspace/components/workspace-empty-state'
import { useWorkspaceRepository } from '@/features/workspace/lib/use-workspace-repository'

export function RepositoryOverviewPage() {
  const view = useWorkspaceRepository()
  const repository = view.repository

  return (
    <WorkspaceEmptyState
      icon={LayoutDashboard}
      eyebrow="Overview"
      title="Repository overview"
      description="This workspace will summarize repository identity, clone status, and analysis progress. Cloning and analysis have not started, so no overview results are available yet."
    >
      <dl className="mt-6 grid w-full gap-3 text-sm sm:grid-cols-2">
        <div className="rounded-xl border border-[#16866B]/20 bg-black/20 px-4 py-3">
          <dt className="text-xs tracking-wide text-[#E8F5F1]/45 uppercase">Repository</dt>
          <dd className="mt-1 break-all font-mono text-[#E8F5F1]">{view.displayName}</dd>
        </div>
        <div className="rounded-xl border border-[#16866B]/20 bg-black/20 px-4 py-3">
          <dt className="text-xs tracking-wide text-[#E8F5F1]/45 uppercase">Status</dt>
          <dd className="mt-1 text-[#E8F5F1]">{view.statusLabel}</dd>
        </div>
        <div className="rounded-xl border border-[#16866B]/20 bg-black/20 px-4 py-3">
          <dt className="text-xs tracking-wide text-[#E8F5F1]/45 uppercase">Default branch</dt>
          <dd className="mt-1 text-[#E8F5F1]">{view.branchLabel}</dd>
        </div>
        {repository ? (
          <div className="rounded-xl border border-[#16866B]/20 bg-black/20 px-4 py-3">
            <dt className="text-xs tracking-wide text-[#E8F5F1]/45 uppercase">Remote</dt>
            <dd className="mt-1 break-all font-mono text-xs text-[#E8F5F1]/80">
              <a
                href={repository.remote_url}
                target="_blank"
                rel="noreferrer"
                className="hover:text-[#00D9A5]"
              >
                {repository.remote_url}
              </a>
            </dd>
          </div>
        ) : null}
      </dl>
    </WorkspaceEmptyState>
  )
}
