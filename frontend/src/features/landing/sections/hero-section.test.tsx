import { cleanup, render as rtlRender, screen } from '@testing-library/react'
import type { ReactElement } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { HeroSection } from '@/features/landing/sections/hero-section'
import type { RepositoryResponse } from '@/features/repositories/types/repository'

const lastRegistered: RepositoryResponse = {
  id: '11111111-1111-4111-8111-111111111111',
  name: 'payments-api',
  remote_url: 'https://github.com/acme/payments-api',
  default_branch: null,
  status: 'pending',
  created_at: '2026-01-01T00:00:00+00:00',
}

vi.mock('@/features/particles/components/particle-canvas', () => ({
  ParticleCanvas: () => <div data-testid="particle-canvas" />,
}))

vi.mock('@/features/repositories/context/repository-registration-context', () => ({
  useRepositoryRegistration: () => ({
    activeRepository: lastRegistered,
    isSubmitting: false,
    lastRegistered,
    submitError: null,
    lastSubmittedUrl: lastRegistered.remote_url,
    registerByUrl: () => undefined,
    clearSubmitError: () => undefined,
  }),
}))

function render(ui: ReactElement) {
  return rtlRender(ui, { wrapper: MemoryRouter })
}

describe('HeroSection scanning copy', () => {
  afterEach(() => {
    cleanup()
  })

  it('renders the editorial headline with a serif accent and repository CTA', () => {
    render(<HeroSection />)

    const heading = screen.getByRole('heading', { level: 1 })
    expect(heading).toHaveTextContent('Trace every bug to its source.')
    expect(heading.querySelector('em')).toHaveClass('font-display', 'italic')
    expect(screen.getByRole('link', { name: /analyze a repository/i })).toHaveAttribute(
      'href',
      '#analyze',
    )
    expect(screen.getByRole('link', { name: /see how it works/i })).toHaveAttribute(
      'href',
      '#how-it-works',
    )
  })

  it('shows a queued scanning panel after registration without claiming analysis started', () => {
    render(<HeroSection />)

    expect(screen.getByText('Repository queued')).toBeInTheDocument()
    expect(screen.getByText('acme / payments-api')).toBeInTheDocument()
    expect(
      screen.getByText(
        'The repository is registered and queued. Cloning and analysis have not started.',
      ),
    ).toBeInTheDocument()
    expect(screen.queryByText('Analyzing repository…')).not.toBeInTheDocument()
  })
})
