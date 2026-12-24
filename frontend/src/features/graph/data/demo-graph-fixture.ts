import type { GraphDataset } from '@/features/graph/types/graph'

/**
 * Local demonstration fixture for the graph interface.
 * This is not analysis output and is not loaded from the backend.
 */
export const DEMO_GRAPH_FIXTURE_NOTICE =
  'Demonstration fixture only. This graph is local sample data, not a real repository analysis.'

export const DEMO_GRAPH_FIXTURE: GraphDataset = {
  nodes: [
    {
      id: 'file:webhooks/handler.ts',
      name: 'handler.ts',
      entityType: 'file',
      filePath: 'src/webhooks/handler.ts',
    },
    {
      id: 'file:ledger/core.ts',
      name: 'core.ts',
      entityType: 'file',
      filePath: 'src/ledger/core.ts',
    },
    {
      id: 'file:auth/service.ts',
      name: 'service.ts',
      entityType: 'file',
      filePath: 'src/auth/service.ts',
    },
    {
      id: 'module:webhooks',
      name: 'webhooks',
      entityType: 'module',
      filePath: 'src/webhooks/handler.ts',
    },
    {
      id: 'module:ledger',
      name: 'ledger',
      entityType: 'module',
      filePath: 'src/ledger/core.ts',
    },
    {
      id: 'module:auth',
      name: 'auth',
      entityType: 'module',
      filePath: 'src/auth/service.ts',
    },
    {
      id: 'class:LedgerStore',
      name: 'LedgerStore',
      entityType: 'class',
      filePath: 'src/ledger/core.ts',
      startLine: 12,
      endLine: 86,
    },
    {
      id: 'fn:retryWebhook',
      name: 'retryWebhook',
      entityType: 'function',
      filePath: 'src/webhooks/handler.ts',
      startLine: 18,
      endLine: 47,
    },
    {
      id: 'fn:verifySession',
      name: 'verifySession',
      entityType: 'function',
      filePath: 'src/auth/service.ts',
      startLine: 9,
      endLine: 28,
    },
    {
      id: 'method:LedgerStore.write',
      name: 'write',
      entityType: 'method',
      filePath: 'src/ledger/core.ts',
      startLine: 34,
      endLine: 58,
    },
    {
      id: 'method:LedgerStore.read',
      name: 'read',
      entityType: 'method',
      filePath: 'src/ledger/core.ts',
      startLine: 60,
      endLine: 79,
    },
  ],
  edges: [
    {
      id: 'e:webhooks-contains-handler',
      source: 'module:webhooks',
      target: 'file:webhooks/handler.ts',
      relationship: 'contains',
    },
    {
      id: 'e:ledger-contains-core',
      source: 'module:ledger',
      target: 'file:ledger/core.ts',
      relationship: 'contains',
    },
    {
      id: 'e:auth-contains-service',
      source: 'module:auth',
      target: 'file:auth/service.ts',
      relationship: 'contains',
    },
    {
      id: 'e:handler-contains-retry',
      source: 'file:webhooks/handler.ts',
      target: 'fn:retryWebhook',
      relationship: 'contains',
    },
    {
      id: 'e:core-contains-store',
      source: 'file:ledger/core.ts',
      target: 'class:LedgerStore',
      relationship: 'contains',
    },
    {
      id: 'e:store-contains-write',
      source: 'class:LedgerStore',
      target: 'method:LedgerStore.write',
      relationship: 'contains',
    },
    {
      id: 'e:store-contains-read',
      source: 'class:LedgerStore',
      target: 'method:LedgerStore.read',
      relationship: 'contains',
    },
    {
      id: 'e:service-contains-verify',
      source: 'file:auth/service.ts',
      target: 'fn:verifySession',
      relationship: 'contains',
    },
    {
      id: 'e:handler-imports-ledger',
      source: 'file:webhooks/handler.ts',
      target: 'file:ledger/core.ts',
      relationship: 'imports',
    },
    {
      id: 'e:handler-imports-auth',
      source: 'file:webhooks/handler.ts',
      target: 'file:auth/service.ts',
      relationship: 'imports',
    },
    {
      id: 'e:retry-calls-verify',
      source: 'fn:retryWebhook',
      target: 'fn:verifySession',
      relationship: 'calls',
    },
    {
      id: 'e:retry-calls-write',
      source: 'fn:retryWebhook',
      target: 'method:LedgerStore.write',
      relationship: 'calls',
    },
    {
      id: 'e:write-calls-read',
      source: 'method:LedgerStore.write',
      target: 'method:LedgerStore.read',
      relationship: 'calls',
    },
  ],
}
