export const WORKSPACE_NAV_ITEMS = [
  { to: '', label: 'Overview', end: true },
  { to: 'graph', label: 'Graph', end: false },
  { to: 'findings', label: 'Findings', end: false },
  { to: 'report', label: 'Report', end: false },
] as const

export function workspacePath(repositoryId: string, segment = ''): string {
  const base = `/repositories/${encodeURIComponent(repositoryId)}`
  return segment ? `${base}/${segment}` : base
}
