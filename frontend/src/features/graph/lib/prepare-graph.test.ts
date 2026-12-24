import { describe, expect, it } from 'vitest'

import { DEMO_GRAPH_FIXTURE } from '@/features/graph/data/demo-graph-fixture'
import { inspectNode, prepareGraph } from '@/features/graph/lib/prepare-graph'
import { GRAPH_ENTITY_TYPES, type GraphDataset } from '@/features/graph/types/graph'

const ALL_TYPES = new Set(GRAPH_ENTITY_TYPES)

describe('prepareGraph', () => {
  it('keeps valid fixture nodes and edges', () => {
    const prepared = prepareGraph(DEMO_GRAPH_FIXTURE, ALL_TYPES)

    expect(prepared.nodes).toHaveLength(DEMO_GRAPH_FIXTURE.nodes.length)
    expect(prepared.edges).toHaveLength(DEMO_GRAPH_FIXTURE.edges.length)
    expect(prepared.droppedEdgeIds).toEqual([])
  })

  it('returns an empty graph when the dataset has no nodes', () => {
    const prepared = prepareGraph({ nodes: [], edges: [] }, ALL_TYPES)

    expect(prepared.nodes).toEqual([])
    expect(prepared.edges).toEqual([])
  })

  it('drops edges with missing or unknown node references', () => {
    const dataset: GraphDataset = {
      nodes: DEMO_GRAPH_FIXTURE.nodes.slice(0, 2),
      edges: [
        {
          id: 'valid',
          source: DEMO_GRAPH_FIXTURE.nodes[0]!.id,
          target: DEMO_GRAPH_FIXTURE.nodes[1]!.id,
          relationship: 'imports',
        },
        {
          id: 'missing-target',
          source: DEMO_GRAPH_FIXTURE.nodes[0]!.id,
          target: 'missing-node',
          relationship: 'calls',
        },
        {
          id: 'missing-source',
          source: '',
          target: DEMO_GRAPH_FIXTURE.nodes[1]!.id,
          relationship: 'contains',
        },
      ],
    }

    const prepared = prepareGraph(dataset, ALL_TYPES)

    expect(prepared.edges.map((edge) => edge.id)).toEqual(['valid'])
    expect(prepared.droppedEdgeIds).toEqual(['missing-target', 'missing-source'])
  })

  it('hides nodes and connected edges when a type filter is off', () => {
    const prepared = prepareGraph(
      DEMO_GRAPH_FIXTURE,
      new Set(GRAPH_ENTITY_TYPES.filter((type) => type !== 'method')),
    )

    expect(prepared.nodes.every((node) => node.entityType !== 'method')).toBe(true)
    expect(
      prepared.edges.every(
        (edge) =>
          prepared.nodes.some((node) => node.id === edge.source) &&
          prepared.nodes.some((node) => node.id === edge.target),
      ),
    ).toBe(true)
  })
})

describe('inspectNode', () => {
  it('returns incoming and outgoing relationships for a selected node', () => {
    const inspection = inspectNode(DEMO_GRAPH_FIXTURE, 'fn:retryWebhook')

    expect(inspection?.node.name).toBe('retryWebhook')
    expect(inspection?.incoming.map((item) => item.node.id)).toContain(
      'file:webhooks/handler.ts',
    )
    expect(inspection?.outgoing.map((item) => item.node.name)).toEqual(
      expect.arrayContaining(['verifySession', 'write']),
    )
  })

  it('returns null for an unknown node id', () => {
    expect(inspectNode(DEMO_GRAPH_FIXTURE, 'missing')).toBeNull()
  })
})
