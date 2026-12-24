import { env } from '@/config/env'

type FastApiValidationError = {
  msg?: string
}

type FastApiErrorBody = {
  detail?: string | FastApiValidationError[]
}

export class ApiError extends Error {
  readonly status: number | undefined

  constructor(message: string, status?: number) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

export async function readApiErrorMessage(response: Response): Promise<string> {
  try {
    const body = (await response.json()) as FastApiErrorBody
    if (typeof body.detail === 'string' && body.detail.trim()) {
      return body.detail
    }
    if (Array.isArray(body.detail) && body.detail.length > 0) {
      return body.detail
        .map((entry) => entry.msg)
        .filter((message): message is string => Boolean(message))
        .join(' ')
    }
  } catch {
    // Ignore JSON parse errors and fall back to the status line.
  }

  return `Request failed with status ${response.status}`
}

export async function apiRequest<T>(path: string, init?: RequestInit): Promise<T> {
  if (!env.apiBaseUrl) {
    throw new ApiError('VITE_API_BASE_URL is not configured')
  }

  let response: Response
  try {
    response = await fetch(`${env.apiBaseUrl}${path}`, init)
  } catch (error) {
    if (error instanceof DOMException && error.name === 'AbortError') {
      throw error
    }
    throw new ApiError('Network error: unable to reach the backend')
  }

  if (!response.ok) {
    const message = await readApiErrorMessage(response)
    throw new ApiError(message, response.status)
  }

  return response.json() as Promise<T>
}
