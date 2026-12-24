import {
  ANALYSIS_STAGE_IDS,
  analysisStagesFromStatuses,
  type AnalysisStage,
  type AnalysisStageId,
  type AnalysisStageStatus,
} from '@/features/scanning/lib/analysis-stages'

export const SCAN_PREVIEW_QUERY_PARAM = 'scan-preview'
const PREVIEW_STEP_MS = 1400

export function isScanPreviewEnabled(): boolean {
  if (!import.meta.env.DEV) {
    return false
  }
  if (typeof window === 'undefined') {
    return false
  }
  return new URLSearchParams(window.location.search).has(SCAN_PREVIEW_QUERY_PARAM)
}

export function previewAnalysisStages(elapsedMs: number): AnalysisStage[] {
  const step = Math.min(
    ANALYSIS_STAGE_IDS.length,
    Math.floor(Math.max(0, elapsedMs) / PREVIEW_STEP_MS),
  )
  const statuses: Partial<Record<AnalysisStageId, AnalysisStageStatus>> = {}

  ANALYSIS_STAGE_IDS.forEach((id, index) => {
    if (index < step) {
      statuses[id] = 'complete'
      return
    }
    if (index === step) {
      statuses[id] = 'active'
    }
  })

  return analysisStagesFromStatuses(statuses)
}
