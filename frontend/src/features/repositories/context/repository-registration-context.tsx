import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import {
  createContext,
  type ReactNode,
  useCallback,
  useContext,
  useMemo,
  useState,
} from 'react'

import { repositoryQueryKey } from '@/features/repositories/api/repository-queries'
import { registerRepository } from '@/features/repositories/api/register-repository'
import type { RepositoryResponse } from '@/features/repositories/types/repository'
import { ApiError } from '@/lib/api-client'

export const activeRepositoryQueryKey = ['repositories', 'active'] as const

type RepositoryRegistrationContextValue = {
  activeRepository: RepositoryResponse | null
  isSubmitting: boolean
  lastRegistered: RepositoryResponse | null
  submitError: string | null
  submitErrorStatus: number | undefined
  lastSubmittedUrl: string | null
  registerByUrl: (remoteUrl: string) => void
  clearSubmitError: () => void
}

const RepositoryRegistrationContext =
  createContext<RepositoryRegistrationContextValue | null>(null)

function getSubmitErrorMessage(error: unknown): { message: string; status?: number } {
  if (error instanceof ApiError) {
    return { message: error.message, status: error.status }
  }
  if (error instanceof Error) {
    return { message: error.message }
  }
  return { message: 'Something went wrong. Please try again.' }
}

export function RepositoryRegistrationProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const [lastSubmittedUrl, setLastSubmittedUrl] = useState<string | null>(null)

  const { data: activeRepository = null } = useQuery<RepositoryResponse | null>({
    queryKey: activeRepositoryQueryKey,
    queryFn: () => null,
    enabled: false,
    initialData: null,
    staleTime: Number.POSITIVE_INFINITY,
    gcTime: Number.POSITIVE_INFINITY,
  })

  const {
    mutate,
    isPending: isSubmitting,
    error: mutationError,
    data: lastRegistered,
    reset: resetMutation,
  } = useMutation({
    mutationFn: (remoteUrl: string) => registerRepository({ remote_url: remoteUrl }),
    onSuccess: (repository) => {
      queryClient.setQueryData(activeRepositoryQueryKey, repository)
      queryClient.setQueryData(repositoryQueryKey(repository.id), repository)
    },
  })

  const submitErrorInfo = mutationError ? getSubmitErrorMessage(mutationError) : null

  const registerByUrl = useCallback(
    (remoteUrl: string) => {
      const trimmed = remoteUrl.trim()
      setLastSubmittedUrl(trimmed)
      resetMutation()
      mutate(trimmed)
    },
    [mutate, resetMutation],
  )

  const clearSubmitError = useCallback(() => {
    resetMutation()
  }, [resetMutation])

  const value = useMemo(
    (): RepositoryRegistrationContextValue => ({
      activeRepository,
      isSubmitting,
      lastRegistered: lastRegistered ?? null,
      submitError: submitErrorInfo?.message ?? null,
      submitErrorStatus: submitErrorInfo?.status,
      lastSubmittedUrl,
      registerByUrl,
      clearSubmitError,
    }),
    [
      activeRepository,
      isSubmitting,
      lastRegistered,
      submitErrorInfo,
      lastSubmittedUrl,
      registerByUrl,
      clearSubmitError,
    ],
  )

  return (
    <RepositoryRegistrationContext.Provider value={value}>
      {children}
    </RepositoryRegistrationContext.Provider>
  )
}

export function useRepositoryRegistration(): RepositoryRegistrationContextValue {
  const context = useContext(RepositoryRegistrationContext)
  if (context === null) {
    throw new Error('useRepositoryRegistration must be used within RepositoryRegistrationProvider')
  }
  return context
}