import { useEffect, useState } from 'react'

import {
  isScanPreviewEnabled,
  previewAnalysisStages,
} from '@/features/scanning/lib/scanning-preview'
import type { AnalysisStage } from '@/features/scanning/lib/analysis-stages'

const PREVIEW_TICK_MS = 400

export function useScanningPreview(): {
  enabled: boolean
  stages: AnalysisStage[] | null
} {
  const enabled = isScanPreviewEnabled()
  const [elapsed, setElapsed] = useState(() =>
    enabled && window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches
      ? 4200
      : 0,
  )

  useEffect(() => {
    if (!enabled) {
      return
    }

    if (window.matchMedia?.('(prefers-reduced-motion: reduce)')?.matches) {
      return
    }

    const timer = window.setInterval(() => {
      setElapsed((current) => current + PREVIEW_TICK_MS)
    }, PREVIEW_TICK_MS)

    return () => {
      window.clearInterval(timer)
    }
  }, [enabled])

  return {
    enabled,
    stages: enabled ? previewAnalysisStages(elapsed) : null,
  }
}
