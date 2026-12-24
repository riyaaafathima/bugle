import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, beforeEach, describe, expect, it, type MockInstance, vi } from 'vitest'

import { AppRoutes } from '@/app/routes'
import * as getRepositoryApi from '@/features/repositories/api/get-repository'
import { repositoryQueryKey } from '@/features/repositories/api/repository-queries'
import { RepositoryRegistrationProvider } from '@/features/repositories/context/repository-registration-context'
import type { RepositoryResponse } from '@/features/repositories/types/repository'
import { ApiError } from '@/lib/api-client'

vi.mock('@/features/particles/components/particle-canvas', () => ({
  ParticleCanvas: () => <div data-testid="particle-canvas" />,
}))

const REPOSITORY_ID = '11111111-1111-4111-8111-111111111111'

const REPOSITORY: RepositoryResponse = {
  id: REPOSITORY_ID,
  name: 'payments-api',
  remote_url: 'https://github.com/acme/payments-api.git',
  default_branch: 'main',
  status: 'pending',
  created_at: '2026-01-01T00:00:00Z',
}

function createQueryClient() {
  return new QueryClient({
    defaultOptions: {
      queries: { retry: false, retryDelay: 0, staleTime: 30_000 },
      mutations: { retry: false },
    },
  })
}

function renderRoute(path: string, queryClient = createQueryClient()) {
  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>
        <MemoryRouter initialEntries={[path]}>
          <RepositoryRegistrationProvider>{children}</RepositoryRegistrationProvider>
        </MemoryRouter>
      </QueryClientProvider>
    )
  }

  return render(<AppRoutes />, { wrapper: Wrapper })
}

describe('App routes', () => {
  let getRepositorySpy: MockInstance<typeof getRepositoryApi.getRepository>

  beforeEach(() => {
    getRepositorySpy = vi.spyOn(getRepositoryApi, 'getRepository').mockResolvedValue(REPOSITORY)
  })

  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('renders the landing page at /', () => {
    renderRoute('/')

    expect(screen.getByRole('heading', { level: 1 })).toHaveTextContent(
      'Trace every bug to its source.',
    )
    expect(screen.getByPlaceholderText('Paste GitHub repository URL')).toBeInTheDocument()
  })

  it('renders the repository overview workspace', async () => {
    renderRoute(`/repositories/${REPOSITORY_ID}`)

    expect(await screen.findByRole('heading', { name: 'Repository overview' })).toBeInTheDocument()
    expect(screen.getByText(/Cloning and analysis have not started/)).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: 'Repository workspace' })).toBeInTheDocument()
    expect(screen.getByRole('navigation', { name: 'Repository workspace tabs' })).toBeInTheDocument()
  })

  it('renders nested graph, findings, and report routes', async () => {
    renderRoute(`/repositories/${REPOSITORY_ID}/graph`)
    expect(await screen.findByRole('heading', { name: 'Dependency graph' })).toBeInTheDocument()
    expect(screen.getByText(/Demonstration fixture only/)).toBeInTheDocument()
    cleanup()

    renderRoute(`/repositories/${REPOSITORY_ID}/findings`)
    expect(
      await screen.findByRole('heading', { name: 'Investigation findings' }),
    ).toBeInTheDocument()
    expect(screen.getByText(/there are no findings to review/)).toBeInTheDocument()
    cleanup()

    renderRoute(`/repositories/${REPOSITORY_ID}/report`)
    expect(await screen.findByRole('heading', { name: 'Debugging report' })).toBeInTheDocument()
    expect(screen.getByText(/No report has been generated/)).toBeInTheDocument()
  })

  it('navigates between workspace tabs', async () => {
    const user = userEvent.setup()
    renderRoute(`/repositories/${REPOSITORY_ID}`)
    await screen.findByRole('heading', { name: 'Repository overview' })

    const workspaceNav = () => screen.getByRole('navigation', { name: 'Repository workspace' })

    await user.click(workspaceNav().querySelector('a[href$="/graph"]')!)
    expect(screen.getByRole('heading', { name: 'Dependency graph' })).toBeInTheDocument()

    await user.click(workspaceNav().querySelector('a[href$="/findings"]')!)
    expect(screen.getByRole('heading', { name: 'Investigation findings' })).toBeInTheDocument()

    await user.click(workspaceNav().querySelector('a[href$="/report"]')!)
    expect(screen.getByRole('heading', { name: 'Debugging report' })).toBeInTheDocument()

    await user.click(
      workspaceNav().querySelector(`a[href="/repositories/${REPOSITORY_ID}"]`)!,
    )
    expect(screen.getByRole('heading', { name: 'Repository overview' })).toBeInTheDocument()
    expect(getRepositorySpy).toHaveBeenCalledTimes(1)
  })

  it('shows a not-found page for unknown routes', () => {
    renderRoute('/missing-page')

    expect(screen.getByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to landing' })).toHaveAttribute('href', '/')
  })

  it('shows a not-found page for unknown nested workspace routes', async () => {
    renderRoute(`/repositories/${REPOSITORY_ID}/unknown`)

    expect(await screen.findByRole('heading', { name: 'Page not found' })).toBeInTheDocument()
  })
})

describe('Repository workspace data', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('fetches the repository by ID and shows its name, status, and branch', async () => {
    const spy = vi.spyOn(getRepositoryApi, 'getRepository').mockResolvedValue({
      ...REPOSITORY,
      status: 'ready',
    })
    renderRoute(`/repositories/${REPOSITORY_ID}`)

    expect(await screen.findByRole('heading', { name: 'Repository overview' })).toBeInTheDocument()
    expect(spy).toHaveBeenCalledWith(REPOSITORY_ID, expect.any(AbortSignal))
    expect(screen.getAllByText('payments-api').length).toBeGreaterThan(0)
    expect(screen.getAllByText('Ready').length).toBeGreaterThan(0)
    expect(screen.getAllByText('main').length).toBeGreaterThan(0)
    expect(screen.getByRole('link', { name: REPOSITORY.remote_url })).toHaveAttribute(
      'href',
      REPOSITORY.remote_url,
    )
  })

  it('shows a loading state instead of an unknown repository while fetching', () => {
    vi.spyOn(getRepositoryApi, 'getRepository').mockReturnValue(new Promise(() => undefined))
    renderRoute(`/repositories/${REPOSITORY_ID}`)

    expect(screen.getByRole('heading', { name: 'Loading repository' })).toBeInTheDocument()
    expect(screen.getByText('Loading repository…')).toBeInTheDocument()
    expect(screen.queryByText(/unknown repository/i)).not.toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Repository overview' })).not.toBeInTheDocument()
  })

  it('shows a not-found state for HTTP 404 without retrying', async () => {
    const spy = vi
      .spyOn(getRepositoryApi, 'getRepository')
      .mockRejectedValue(new ApiError(`Repository ${REPOSITORY_ID} was not found.`, 404))
    renderRoute(`/repositories/${REPOSITORY_ID}`)

    expect(await screen.findByRole('heading', { name: 'Repository not found' })).toBeInTheDocument()
    expect(spy).toHaveBeenCalledTimes(1)
    expect(screen.getByRole('link', { name: 'Register a repository' })).toHaveAttribute('href', '/')
  })

  it('shows an invalid-link state without calling the API for a malformed ID', () => {
    const spy = vi.spyOn(getRepositoryApi, 'getRepository')
    renderRoute('/repositories/not-a-uuid')

    expect(screen.getByRole('heading', { name: 'Invalid repository link' })).toBeInTheDocument()
    expect(spy).not.toHaveBeenCalled()
  })

  it('shows an invalid-link state when the backend rejects the ID with HTTP 422', async () => {
    vi.spyOn(getRepositoryApi, 'getRepository').mockRejectedValue(
      new ApiError('Input should be a valid UUID', 422),
    )
    renderRoute(`/repositories/${REPOSITORY_ID}`)

    expect(
      await screen.findByRole('heading', { name: 'Invalid repository link' }),
    ).toBeInTheDocument()
  })

  it('shows an error state with retry for other API failures', async () => {
    const spy = vi
      .spyOn(getRepositoryApi, 'getRepository')
      .mockRejectedValue(new ApiError('Network error: unable to reach the backend'))
    const user = userEvent.setup()
    renderRoute(`/repositories/${REPOSITORY_ID}`)

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Network error: unable to reach the backend',
    )
    expect(screen.getByRole('heading', { name: 'Could not load repository' })).toBeInTheDocument()
    expect(spy).toHaveBeenCalledTimes(2)

    spy.mockResolvedValue(REPOSITORY)
    await user.click(screen.getByRole('button', { name: 'Try again' }))

    expect(await screen.findByRole('heading', { name: 'Repository overview' })).toBeInTheDocument()
    expect(spy).toHaveBeenCalledTimes(3)
  })

  it('shows a generic message for server errors', async () => {
    vi.spyOn(getRepositoryApi, 'getRepository').mockRejectedValue(
      new ApiError('Request failed with status 500', 500),
    )
    renderRoute(`/repositories/${REPOSITORY_ID}`)

    expect(await screen.findByRole('alert')).toHaveTextContent(
      'The server encountered an error. Please try again later.',
    )
  })

  it('reuses fresh registration data without a duplicate request', () => {
    const spy = vi.spyOn(getRepositoryApi, 'getRepository')
    const queryClient = new QueryClient({
      defaultOptions: { queries: { retry: false, staleTime: 30_000 } },
    })
    queryClient.setQueryData(repositoryQueryKey(REPOSITORY_ID), REPOSITORY)

    renderRoute(`/repositories/${REPOSITORY_ID}`, queryClient)

    expect(screen.getByRole('heading', { name: 'Repository overview' })).toBeInTheDocument()
    expect(spy).not.toHaveBeenCalled()
  })
})
