export const ANALYSIS_STAGE_IDS = [
  'fetch',
  'parse',
  'graph',
  'investigate',
  'findings',
] as const

export type AnalysisStageId = (typeof ANALYSIS_STAGE_IDS)[number]

export type AnalysisStageStatus = 'pending' | 'active' | 'complete'

export type AnalysisStage = {
  id: AnalysisStageId
  label: string
  status: AnalysisStageStatus
}

export const ANALYSIS_STAGE_LABELS: Record<AnalysisStageId, string> = {
  fetch: 'Fetching repository',
  parse: 'Parsing source files (Tree-sitter)',
  graph: 'Building dependency graph',
  investigate: 'Investigating potential issues',
  findings: 'Generating findings',
}

export function queuedAnalysisStages(): AnalysisStage[] {
  return ANALYSIS_STAGE_IDS.map((id) => ({
    id,
    label: ANALYSIS_STAGE_LABELS[id],
    status: 'pending',
  }))
}

export function analysisStagesFromStatuses(
  statuses: Partial<Record<AnalysisStageId, AnalysisStageStatus>>,
): AnalysisStage[] {
  return ANALYSIS_STAGE_IDS.map((id) => ({
    id,
    label: ANALYSIS_STAGE_LABELS[id],
    status: statuses[id] ?? 'pending',
  }))
}
