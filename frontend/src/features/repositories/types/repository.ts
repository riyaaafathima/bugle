export const REPOSITORY_STATUSES = ['pending', 'cloning', 'ready', 'failed'] as const

export type RepositoryStatus = (typeof REPOSITORY_STATUSES)[number]

export type RegisterRepositoryRequest = {
  remote_url: string
  name?: string | null
}

export type RepositoryResponse = {
  id: string
  name: string
  remote_url: string
  default_branch: string | null
  status: RepositoryStatus
  created_at: string
}