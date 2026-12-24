import { afterEach, describe, expect, it, vi } from 'vitest'

import { ApiError, apiRequest, readApiErrorMessage } from '@/lib/api-client'

describe('readApiErrorMessage', () => {
  it('returns FastAPI string detail', async () => {
    const response = new Response(JSON.stringify({ detail: 'Duplicate URL' }), {
      status: 409,
    })

    await expect(readApiErrorMessage(response)).resolves.toBe('Duplicate URL')
  })

  it('joins validation detail messages', async () => {
    const response = new Response(
      JSON.stringify({
        detail: [{ msg: 'Field required', loc: ['body', 'remote_url'] }],
      }),
      { status: 422 },
    )

    await expect(readApiErrorMessage(response)).resolves.toBe('Field required')
  })

  it('falls back when the body is not JSON', async () => {
    const response = new Response('not-json', { status: 500 })

    await expect(readApiErrorMessage(response)).resolves.toBe(
      'Request failed with status 500',
    )
  })
})

describe('apiRequest', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('throws ApiError with parsed backend message on failure', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: 'Already registered' }), {
          status: 409,
        }),
      ),
    )

    await expect(apiRequest('/repositories')).rejects.toMatchObject({
      name: 'ApiError',
      message: 'Already registered',
      status: 409,
    } satisfies Partial<ApiError>)
  })
})