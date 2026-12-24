export function formatRepositoryLabel(
  remoteUrl: string,
  name: string,
): { owner: string; repo: string } {
  try {
    const path = new URL(remoteUrl).pathname.replace(/^\//, '').replace(/\.git$/, '')
    const segments = path.split('/').filter(Boolean)
    if (segments.length >= 2) {
      return {
        owner: segments[0]!,
        repo: segments[segments.length - 1]!,
      }
    }
  } catch {
    // Fall back to the registered name when the URL is not parseable.
  }

  return { owner: 'repository', repo: name }
}