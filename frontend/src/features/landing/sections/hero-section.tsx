import { useRef } from 'react'

import { AnalysisPreview } from '@/features/landing/components/analysis-preview'
import { HeroCopy } from '@/features/landing/components/hero-copy'
import { ParticleCanvas } from '@/features/particles/components/particle-canvas'
import { RepositoryPillForm } from '@/features/repositories/components/repository-pill-form'
import { useRepositoryRegistration } from '@/features/repositories/context/repository-registration-context'
import { formatRepositoryLabel } from '@/features/repositories/lib/format-repository-label'
import { ScanningPanel } from '@/features/scanning/components/scanning-panel'
import { queuedAnalysisStages } from '@/features/scanning/lib/analysis-stages'
import { useScanningPreview } from '@/features/scanning/lib/use-scanning-preview'

function scanRepositoryLabel(url: string | null, name?: string | null): string {
  if (!url && !name) {
    return 'GitHub repository'
  }
  const { owner, repo } = formatRepositoryLabel(url ?? '', name ?? url ?? 'repository')
  return `${owner} / ${repo}`
}

export function HeroSection() {
  const stageRef = useRef<HTMLDivElement>(null)
  const preview = useScanningPreview()
  const {
    isSubmitting,
    lastRegistered,
    submitError,
    lastSubmittedUrl,
  } = useRepositoryRegistration()

  const scanActive =
    preview.enabled || isSubmitting || (Boolean(lastRegistered) && !submitError)

  const stages = preview.stages ?? queuedAnalysisStages()
  const heading = preview.enabled
    ? 'Analyzing repository…'
    : isSubmitting
      ? 'Registering repository…'
      : 'Repository queued'
  const description = preview.enabled
    ? 'Development preview. Stage updates are simulated and are not from the backend.'
    : isSubmitting
      ? 'Saving the repository URL. Cloning and analysis have not started.'
      : 'The repository is registered and queued. Cloning and analysis have not started.'
  const repositoryLabel = preview.enabled
    ? 'acme / payments-api'
    : scanRepositoryLabel(
        lastRegistered?.remote_url ?? lastSubmittedUrl,
        lastRegistered?.name,
      )

  return (
    <section id="product" className="relative bg-[#000B09] text-[#E8F5F1]">
      <div ref={stageRef} className="bugle-particle-stage relative h-[220vh]">
        <div className="sticky top-0 h-dvh overflow-hidden">
          <ParticleCanvas
            className="absolute inset-0 size-full"
            scrollRootRef={stageRef}
            scanActive={scanActive}
          />

          <div className="bugle-hero-copy bugle-hero-editorial relative z-10 mx-auto flex h-full max-w-6xl flex-col px-5 sm:px-8 lg:px-10">
            <HeroCopy />
          </div>

          <div
            className="bugle-hero-form pointer-events-none absolute inset-0 z-20 flex items-center justify-center px-4"
            inert
            aria-hidden="true"
          >
            <RepositoryPillForm id="repository-url" className="pointer-events-auto" />
          </div>

          <div className="bugle-hero-scan pointer-events-none absolute inset-0 z-30 flex items-center justify-center overflow-y-auto px-4 py-6">
            <ScanningPanel
              className="pointer-events-auto"
              open={scanActive}
              heading={heading}
              repositoryLabel={repositoryLabel}
              description={description}
              stages={stages}
            />
          </div>
        </div>
        <div id="analyze" className="pointer-events-none absolute bottom-0 h-dvh w-px" />
      </div>

      <div className="relative z-10 mx-auto max-w-6xl px-4 pb-20 sm:px-6 lg:px-8">
        <AnalysisPreview className="w-full" />
      </div>
    </section>
  )
}
