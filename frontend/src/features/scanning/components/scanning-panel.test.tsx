import { cleanup, render, screen } from '@testing-library/react'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { ScanningPanel } from '@/features/scanning/components/scanning-panel'
import { analysisStagesFromStatuses } from '@/features/scanning/lib/analysis-stages'

vi.mock('gsap', () => ({
  default: {
    killTweensOf: vi.fn(),
    fromTo: vi.fn(),
    to: vi.fn(),
    set: vi.fn(),
  },
}))

describe('ScanningPanel', () => {
  afterEach(() => {
    cleanup()
    vi.clearAllMocks()
  })

  it('renders queued stages without claiming analysis has started', () => {
    render(
      <ScanningPanel
        open
        heading="Repository queued"
        repositoryLabel="acme / payments-api"
        description="The repository is registered. Analysis has not started yet."
        stages={analysisStagesFromStatuses({})}
      />,
    )

    expect(screen.getByText('Repository queued')).toBeInTheDocument()
    expect(screen.getByText('acme / payments-api')).toBeInTheDocument()
    expect(screen.getByText('Fetching repository')).toBeInTheDocument()
    expect(screen.queryByText('Analyzing repository…')).not.toBeInTheDocument()
  })

  it('marks the active stage for assistive technology', () => {
    render(
      <ScanningPanel
        open
        heading="Analyzing repository…"
        repositoryLabel="bugle-app"
        stages={analysisStagesFromStatuses({
          fetch: 'complete',
          parse: 'active',
        })}
      />,
    )

    expect(
      screen.getByText('Parsing source files (Tree-sitter)').closest('li'),
    ).toHaveAttribute('aria-current', 'step')
  })

  it('keeps pending stages muted and completed stages marked', () => {
    render(
      <ScanningPanel
        open
        heading="Analyzing repository…"
        repositoryLabel="acme / payments-api"
        stages={analysisStagesFromStatuses({
          fetch: 'complete',
          parse: 'active',
        })}
      />,
    )

    expect(screen.getByText('Fetching repository').closest('li')).toHaveClass(
      'text-[#00D9A5]',
    )
    expect(screen.getByText('Building dependency graph').closest('li')).toHaveClass(
      'text-[#E8F5F1]/40',
    )
  })

  it('hides the panel from assistive technology when closed', () => {
    const { container } = render(
      <ScanningPanel
        open={false}
        heading="Repository queued"
        repositoryLabel="acme / payments-api"
        stages={analysisStagesFromStatuses({})}
      />,
    )

    expect(container.firstChild).toHaveAttribute('aria-hidden', 'true')
    expect(container.firstChild).toHaveClass('pointer-events-none')
  })

  it('does not tween the panel into view on first closed mount', async () => {
    const gsap = await import('gsap')
    render(
      <ScanningPanel
        open={false}
        heading="Repository queued"
        repositoryLabel="acme / payments-api"
        stages={analysisStagesFromStatuses({})}
      />,
    )

    expect(gsap.default.set).toHaveBeenCalled()
    expect(gsap.default.fromTo).not.toHaveBeenCalled()
    expect(gsap.default.to).not.toHaveBeenCalled()
  })
})
