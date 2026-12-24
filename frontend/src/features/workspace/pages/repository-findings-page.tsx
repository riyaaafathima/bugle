import { Search } from 'lucide-react'

import { WorkspaceEmptyState } from '@/features/workspace/components/workspace-empty-state'

export function RepositoryFindingsPage() {
  return (
    <WorkspaceEmptyState
      icon={Search}
      eyebrow="Findings"
      title="Investigation findings"
      description="Evidence-backed findings will appear here after analysis runs. Investigation has not started, so there are no findings to review."
    />
  )
}
