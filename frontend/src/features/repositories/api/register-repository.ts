import type {
  RegisterRepositoryRequest,
  RepositoryResponse,
} from '@/features/repositories/types/repository'
import { apiRequest } from '@/lib/api-client'

export function registerRepository(
  body: RegisterRepositoryRequest,
): Promise<RepositoryResponse> {
  return apiRequest<RepositoryResponse>('/repositories', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
}