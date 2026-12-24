import { describe, expect, it } from 'vitest'

import { formatRepositoryLabel } from '@/features/repositories/lib/format-repository-label'

describe('formatRepositoryLabel', () => {
  it('parses owner and repository from a GitHub URL', () => {
    expect(
      formatRepositoryLabel('https://github.com/acme/payments-api.git', 'payments-api'),
    ).toEqual({
      owner: 'acme',
      repo: 'payments-api',
    })
  })

  it('falls back to the registered name when the URL path is missing', () => {
    expect(formatRepositoryLabel('not-a-valid-url', 'fallback-name')).toEqual({
      owner: 'repository',
      repo: 'fallback-name',
    })
  })
})