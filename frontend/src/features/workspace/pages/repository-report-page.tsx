import { FileText } from 'lucide-react'

import { WorkspaceEmptyState } from '@/features/workspace/components/workspace-empty-state'

export function RepositoryReportPage() {
  return (
    <WorkspaceEmptyState
      icon={FileText}
      eyebrow="Report"
      title="Debugging report"
      description="The debugging report will collect confirmed findings, affected paths, and supporting evidence. No report has been generated because analysis has not started."
    />
  )
}
