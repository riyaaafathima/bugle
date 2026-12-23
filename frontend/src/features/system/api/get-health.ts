import { queryOptions, useQuery } from '@tanstack/react-query'

import { apiRequest } from '@/lib/api-client'

export type HealthResponse = {
  status: string
  app_name: string
}

export function getHealth(signal?: AbortSignal): Promise<HealthResponse> {
  return apiRequest<HealthResponse>('/health', { signal })
}

export const healthQueryOptions = queryOptions({
  queryKey: ['system', 'health'],
  queryFn: ({ signal }) => getHealth(signal),
  retry: false,
})

export function useHealth() {
  return useQuery(healthQueryOptions)
}
