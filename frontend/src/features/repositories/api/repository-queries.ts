import { queryOptions } from '@tanstack/react-query'

import { getRepository } from '@/features/repositories/api/get-repository'
import { ApiError } from '@/lib/api-client'

export function repositoryQueryKey(repositoryId: string) {
  return ['repositories', 'detail', repositoryId] as const
}

function isClientError(error: unknown): boolean {
  return error instanceof ApiError && (error.status === 404 || error.status === 422)
}

export function repositoryQueryOptions(repositoryId: string) {
  return queryOptions({
    queryKey: repositoryQueryKey(repositoryId),
    queryFn: ({ signal }) => getRepository(repositoryId, signal),
    retry: (failureCount, error) => !isClientError(error) && failureCount < 1,
  })
}
