import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { cleanup, render, screen, waitFor } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import type { ReactNode } from 'react'
import { MemoryRouter } from 'react-router'
import { afterEach, describe, expect, it, vi } from 'vitest'

import { RepositoryPillForm } from '@/features/repositories/components/repository-pill-form'
import { repositoryQueryKey } from '@/features/repositories/api/repository-queries'
import * as registerApi from '@/features/repositories/api/register-repository'
import { RepositoryRegistrationProvider } from '@/features/repositories/context/repository-registration-context'
import { ApiError } from '@/lib/api-client'

const REMOTE_URL = 'https://github.com/example/bugle-app.git'
const REPOSITORY_ID = '11111111-1111-4111-8111-111111111111'

function renderForm() {
  const queryClient = new QueryClient({
    defaultOptions: {
      queries: { retry: false },
      mutations: { retry: false },
    },
  })

  function Wrapper({ children }: { children: ReactNode }) {
    return (
      <QueryClientProvider client={queryClient}>
        <MemoryRouter>
          <RepositoryRegistrationProvider>{children}</RepositoryRegistrationProvider>
        </MemoryRouter>
      </QueryClientProvider>
    )
  }

  return { queryClient, ...render(<RepositoryPillForm />, { wrapper: Wrapper }) }
}

describe('RepositoryPillForm', () => {
  afterEach(() => {
    cleanup()
    vi.restoreAllMocks()
  })

  it('submits a repository URL from the keyboard', async () => {
    const registerSpy = vi.spyOn(registerApi, 'registerRepository').mockResolvedValue({
      id: REPOSITORY_ID,
      name: 'bugle-app',
      remote_url: REMOTE_URL,
      default_branch: null,
      status: 'pending',
      created_at: '2026-01-01T00:00:00+00:00',
    })

    const user = userEvent.setup()
    renderForm()

    const input = screen.getByPlaceholderText('Paste GitHub repository URL')
    await user.click(input)
    await user.keyboard(`${REMOTE_URL}{Enter}`)

    await waitFor(() => {
      expect(registerSpy).toHaveBeenCalledWith({ remote_url: REMOTE_URL })
    })
  })

  it('shows a client-side validation error for an empty URL', async () => {
    const registerSpy = vi.spyOn(registerApi, 'registerRepository')
    const user = userEvent.setup()
    renderForm()

    await user.click(screen.getByRole('button', { name: /analyze repository/i }))

    expect(screen.getByRole('status')).toHaveTextContent('Enter a repository URL')
    expect(registerSpy).not.toHaveBeenCalled()
  })

  it('shows loading, success, and preview data from the backend response', async () => {
    let resolveRegistration:
      | ((value: Awaited<ReturnType<typeof registerApi.registerRepository>>) => void)
      | undefined

    const registerSpy = vi
      .spyOn(registerApi, 'registerRepository')
      .mockImplementation(
        () =>
          new Promise((resolve) => {
            resolveRegistration = resolve
          }),
      )

    const user = userEvent.setup()
    renderForm()

    await user.type(screen.getByTestId('repository-url-input'), REMOTE_URL)
    await user.click(screen.getByRole('button', { name: /analyze repository/i }))

    expect(screen.getByRole('button', { name: /registering/i })).toBeDisabled()
    expect(screen.getByTestId('repository-url-input')).toBeDisabled()

    resolveRegistration?.({
      id: REPOSITORY_ID,
      name: 'bugle-app',
      remote_url: REMOTE_URL,
      default_branch: null,
      status: 'pending',
      created_at: '2026-01-01T00:00:00+00:00',
    })

    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent('Registered bugle-app (pending)')
    })

    expect(registerSpy).toHaveBeenCalledWith({
      remote_url: REMOTE_URL,
    })
  })

  it('links to the registered repository workspace and seeds its query cache', async () => {
    const registered = {
      id: REPOSITORY_ID,
      name: 'bugle-app',
      remote_url: REMOTE_URL,
      default_branch: null,
      status: 'pending' as const,
      created_at: '2026-01-01T00:00:00Z',
    }
    vi.spyOn(registerApi, 'registerRepository').mockResolvedValue(registered)

    const user = userEvent.setup()
    const { queryClient } = renderForm()

    await user.type(screen.getByTestId('repository-url-input'), REMOTE_URL)
    await user.click(screen.getByRole('button', { name: /analyze repository/i }))

    expect(await screen.findByRole('link', { name: 'Open workspace' })).toHaveAttribute(
      'href',
      `/repositories/${REPOSITORY_ID}`,
    )
    expect(queryClient.getQueryData(repositoryQueryKey(REPOSITORY_ID))).toEqual(registered)
  })

  it('shows duplicate repository errors from HTTP 409', async () => {
    vi.spyOn(registerApi, 'registerRepository').mockRejectedValue(
      new ApiError('A repository with remote URL is already registered.', 409),
    )

    const user = userEvent.setup()
    renderForm()

    await user.type(screen.getByTestId('repository-url-input'), REMOTE_URL)
    await user.click(screen.getByRole('button', { name: /analyze repository/i }))

    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent('already registered')
    })
  })

  it('shows validation errors from HTTP 422', async () => {
    vi.spyOn(registerApi, 'registerRepository').mockRejectedValue(
      new ApiError('Field required', 422),
    )

    const user = userEvent.setup()
    renderForm()

    await user.type(screen.getByTestId('repository-url-input'), REMOTE_URL)
    await user.click(screen.getByRole('button', { name: /analyze repository/i }))

    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent('Field required')
    })
  })

  it('shows a friendly message for unexpected server failures', async () => {
    vi.spyOn(registerApi, 'registerRepository').mockRejectedValue(
      new ApiError('Request failed with status 500', 500),
    )

    const user = userEvent.setup()
    renderForm()

    await user.type(screen.getByTestId('repository-url-input'), REMOTE_URL)
    await user.click(screen.getByRole('button', { name: /analyze repository/i }))

    await waitFor(() => {
      expect(screen.getByRole('status')).toHaveTextContent(
        'The server encountered an error. Please try again later.',
      )
    })
  })
})
