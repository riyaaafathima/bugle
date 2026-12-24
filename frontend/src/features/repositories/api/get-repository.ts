import type { RepositoryResponse } from '@/features/repositories/types/repository'
import { apiRequest } from '@/lib/api-client'

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export function isRepositoryId(value: string): boolean {
  return UUID_PATTERN.test(value)
}

export function getRepository(
  repositoryId: string,
  signal?: AbortSignal,
): Promise<RepositoryResponse> {
  return apiRequest<RepositoryResponse>(`/repositories/${encodeURIComponent(repositoryId)}`, {
    signal,
  })
}
