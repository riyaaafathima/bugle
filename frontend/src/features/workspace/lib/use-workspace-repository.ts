import { useQuery } from '@tanstack/react-query'
import { useParams } from 'react-router'

import { isRepositoryId } from '@/features/repositories/api/get-repository'
import { repositoryQueryOptions } from '@/features/repositories/api/repository-queries'
import type { RepositoryResponse, RepositoryStatus } from '@/features/repositories/types/repository'
import { ApiError } from '@/lib/api-client'

export type WorkspaceRepositoryState = 'loading' | 'ready' | 'not-found' | 'invalid-id' | 'error'

export type WorkspaceRepositoryView = {
  repositoryId: string
  state: WorkspaceRepositoryState
  repository: RepositoryResponse | null
  displayName: string
  branchLabel: string
  statusLabel: string
  errorMessage: string | null
  retry: () => void
}

const STATUS_LABELS: Record<RepositoryStatus, string> = {
  pending: 'Queued',
  cloning: 'Cloning',
  ready: 'Ready',
  failed: 'Failed',
}

const STATE_HEADERS: Record<
  Exclude<WorkspaceRepositoryState, 'ready'>,
  Pick<WorkspaceRepositoryView, 'displayName' | 'branchLabel' | 'statusLabel'>
> = {
  loading: {
    displayName: 'Loading repository…',
    branchLabel: 'Fetching repository details',
    statusLabel: 'Loading',
  },
  'not-found': {
    displayName: 'Repository not found',
    branchLabel: 'Branch unavailable',
    statusLabel: 'Not found',
  },
  'invalid-id': {
    displayName: 'Invalid repository link',
    branchLabel: 'Branch unavailable',
    statusLabel: 'Invalid ID',
  },
  error: {
    displayName: 'Repository unavailable',
    branchLabel: 'Branch unavailable',
    statusLabel: 'Error',
  },
}

function resolveErrorState(error: unknown): {
  state: Exclude<WorkspaceRepositoryState, 'ready' | 'loading'>
  message: string
} {
  if (error instanceof ApiError) {
    if (error.status === 404) {
      return { state: 'not-found', message: error.message }
    }
    if (error.status === 422) {
      return { state: 'invalid-id', message: 'The repository ID in this link is not valid.' }
    }
    if (error.status !== undefined && error.status >= 500) {
      return {
        state: 'error',
        message: 'The server encountered an error. Please try again later.',
      }
    }
    return { state: 'error', message: error.message }
  }
  return { state: 'error', message: 'Something went wrong while loading this repository.' }
}

export function useWorkspaceRepository(): WorkspaceRepositoryView {
  const { repositoryId = '' } = useParams()
  const validId = isRepositoryId(repositoryId)
  const query = useQuery({ ...repositoryQueryOptions(repositoryId), enabled: validId })
  const retry = () => {
    void query.refetch()
  }

  if (!validId) {
    return {
      repositoryId,
      state: 'invalid-id',
      repository: null,
      ...STATE_HEADERS['invalid-id'],
      errorMessage: 'The repository ID in this link is not valid.',
      retry,
    }
  }

  if (query.data) {
    return {
      repositoryId,
      state: 'ready',
      repository: query.data,
      displayName: query.data.name,
      branchLabel: query.data.default_branch ?? 'Default branch not set',
      statusLabel: STATUS_LABELS[query.data.status],
      errorMessage: null,
      retry,
    }
  }

  if (query.isError) {
    const { state, message } = resolveErrorState(query.error)
    return {
      repositoryId,
      state,
      repository: null,
      ...STATE_HEADERS[state],
      errorMessage: message,
      retry,
    }
  }

  return {
    repositoryId,
    state: 'loading',
    repository: null,
    ...STATE_HEADERS.loading,
    errorMessage: null,
    retry,
  }
}
