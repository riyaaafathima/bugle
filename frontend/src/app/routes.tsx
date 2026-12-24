import { Route, Routes } from 'react-router'

import { LandingPage } from '@/features/landing/landing-page'
import { WorkspaceLayout } from '@/features/workspace/layouts/workspace-layout'
import { NotFoundPage } from '@/features/workspace/pages/not-found-page'
import { RepositoryFindingsPage } from '@/features/workspace/pages/repository-findings-page'
import { RepositoryGraphPage } from '@/features/workspace/pages/repository-graph-page'
import { RepositoryOverviewPage } from '@/features/workspace/pages/repository-overview-page'
import { RepositoryReportPage } from '@/features/workspace/pages/repository-report-page'

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/repositories/:repositoryId" element={<WorkspaceLayout />}>
        <Route index element={<RepositoryOverviewPage />} />
        <Route path="graph" element={<RepositoryGraphPage />} />
        <Route path="findings" element={<RepositoryFindingsPage />} />
        <Route path="report" element={<RepositoryReportPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
      <Route path="*" element={<NotFoundPage />} />
    </Routes>
  )
}
