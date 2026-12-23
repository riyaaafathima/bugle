/** Static demo content for the landing page product preview — not live API data. */

export type DemoFindingSeverity = 'critical' | 'medium' | 'info'

export type DemoFinding = {
  id: string
  title: string
  file: string
  severity: DemoFindingSeverity
}

export type DemoGraphNode = {
  id: string
  label: string
  x: number
  y: number
  highlighted?: boolean
}

export type DemoGraphEdge = {
  from: string
  to: string
}

export const DEMO_REPOSITORY = {
  owner: 'acme',
  name: 'payments-api',
  branch: 'main',
  status: 'analyzing' as const,
  progressLabel: 'Investigating findings…',
  languages: ['TypeScript', 'Python', 'Go'],
}

export const DEMO_GRAPH_NODES: DemoGraphNode[] = [
  { id: 'api', label: 'api/router', x: 50, y: 28 },
  { id: 'auth', label: 'auth/service', x: 22, y: 58 },
  { id: 'ledger', label: 'ledger/core', x: 50, y: 72 },
  { id: 'webhook', label: 'webhooks/handler', x: 78, y: 58, highlighted: true },
  { id: 'db', label: 'storage/pg', x: 50, y: 95 },
]

export const DEMO_GRAPH_EDGES: DemoGraphEdge[] = [
  { from: 'api', to: 'auth' },
  { from: 'api', to: 'webhook' },
  { from: 'auth', to: 'ledger' },
  { from: 'webhook', to: 'ledger' },
  { from: 'ledger', to: 'db' },
  { from: 'webhook', to: 'db' },
]

export const DEMO_FINDINGS: DemoFinding[] = [
  {
    id: 'f1',
    title: 'Unhandled rejection in webhook retry path',
    file: 'src/webhooks/handler.ts',
    severity: 'critical',
  },
  {
    id: 'f2',
    title: 'Race when persisting ledger entries',
    file: 'src/ledger/core.ts',
    severity: 'medium',
  },
  {
    id: 'f3',
    title: 'Missing timeout on upstream auth client',
    file: 'src/auth/service.ts',
    severity: 'info',
  },
]