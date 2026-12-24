import { afterEach, describe, expect, it, vi } from 'vitest'

import { getRepository, isRepositoryId } from '@/features/repositories/api/get-repository'
import { ApiError } from '@/lib/api-client'

const REPOSITORY_ID = '11111111-1111-4111-8111-111111111111'

describe('getRepository', () => {
  afterEach(() => {
    vi.unstubAllGlobals()
  })

  it('calls GET /repositories/{id} and returns the typed response', async () => {
    const body = {
      id: REPOSITORY_ID,
      name: 'payments-api',
      remote_url: 'https://github.com/acme/payments-api.git',
      default_branch: null,
      status: 'pending',
      created_at: '2026-01-01T00:00:00Z',
    }
    const fetchMock = vi.fn().mockResolvedValue(
      new Response(JSON.stringify(body), {
        status: 200,
        headers: { 'Content-Type': 'application/json' },
      }),
    )
    vi.stubGlobal('fetch', fetchMock)

    await expect(getRepository(REPOSITORY_ID)).resolves.toEqual(body)
    expect(fetchMock).toHaveBeenCalledWith(
      expect.stringMatching(new RegExp(`/repositories/${REPOSITORY_ID}$`)),
      expect.objectContaining({ signal: undefined }),
    )
  })

  it('surfaces HTTP 404 as an ApiError with the backend detail', async () => {
    vi.stubGlobal(
      'fetch',
      vi.fn().mockResolvedValue(
        new Response(JSON.stringify({ detail: 'Repository x was not found.' }), {
          status: 404,
        }),
      ),
    )

    const error = await getRepository(REPOSITORY_ID).catch((caught: unknown) => caught)

    expect(error).toBeInstanceOf(ApiError)
    expect(error).toMatchObject({ status: 404, message: 'Repository x was not found.' })
  })
})

describe('isRepositoryId', () => {
  it.each([REPOSITORY_ID, REPOSITORY_ID.toUpperCase()])('accepts %s', (value) => {
    expect(isRepositoryId(value)).toBe(true)
  })

  it.each(['', 'not-a-uuid', '123', `${REPOSITORY_ID}0`])('rejects %s', (value) => {
    expect(isRepositoryId(value)).toBe(false)
  })
})
