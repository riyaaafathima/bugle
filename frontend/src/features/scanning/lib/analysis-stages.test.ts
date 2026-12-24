import { afterEach, describe, expect, it, vi } from 'vitest'

import {
  queuedAnalysisStages,
  analysisStagesFromStatuses,
} from '@/features/scanning/lib/analysis-stages'
import {
  isScanPreviewEnabled,
  previewAnalysisStages,
} from '@/features/scanning/lib/scanning-preview'

describe('analysis stage helpers', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('keeps every production stage pending', () => {
    expect(queuedAnalysisStages().every((stage) => stage.status === 'pending')).toBe(
      true,
    )
  })

  it('never marks later stages complete before earlier ones in preview', () => {
    const mid = previewAnalysisStages(2800)
    expect(mid[0]?.status).toBe('complete')
    expect(mid[1]?.status).toBe('complete')
    expect(mid[2]?.status).toBe('active')
    expect(mid[3]?.status).toBe('pending')
    expect(mid[4]?.status).toBe('pending')
  })

  it('does not enable scan preview without the explicit query flag', () => {
    expect(isScanPreviewEnabled()).toBe(false)
  })

  it('enables scan preview only when the development query flag is present', () => {
    vi.stubGlobal('location', new URL('http://localhost:5173/?scan-preview'))
    expect(isScanPreviewEnabled()).toBe(true)
    vi.unstubAllGlobals()
  })

  it('accepts explicit status maps for future backend updates', () => {
    const stages = analysisStagesFromStatuses({
      fetch: 'complete',
      parse: 'active',
    })
    expect(stages[0]?.status).toBe('complete')
    expect(stages[1]?.status).toBe('active')
    expect(stages[2]?.status).toBe('pending')
  })
})
