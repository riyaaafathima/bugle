import type {
  GraphDataset,
  GraphEdge,
  GraphEntityType,
  GraphNode,
  NodeInspection,
} from '@/features/graph/types/graph'

export type PreparedGraph = {
  nodes: GraphNode[]
  edges: GraphEdge[]
  droppedEdgeIds: string[]
}

export function prepareGraph(
  dataset: GraphDataset,
  visibleTypes: ReadonlySet<GraphEntityType>,
): PreparedGraph {
  const nodes = dataset.nodes.filter((node) => visibleTypes.has(node.entityType))
  const visibleIds = new Set(nodes.map((node) => node.id))
  const knownIds = new Set(dataset.nodes.map((node) => node.id))
  const edges: GraphEdge[] = []
  const droppedEdgeIds: string[] = []

  for (const edge of dataset.edges) {
    const endpointsExist = knownIds.has(edge.source) && knownIds.has(edge.target)
    const endpointsVisible = visibleIds.has(edge.source) && visibleIds.has(edge.target)

    if (!endpointsExist || !endpointsVisible) {
      droppedEdgeIds.push(edge.id)
      continue
    }

    edges.push(edge)
  }

  return { nodes, edges, droppedEdgeIds }
}

export function inspectNode(
  dataset: GraphDataset,
  nodeId: string,
  visibleTypes?: ReadonlySet<GraphEntityType>,
): NodeInspection | null {
  const prepared = visibleTypes
    ? prepareGraph(dataset, visibleTypes)
    : prepareGraph(dataset, new Set(dataset.nodes.map((node) => node.entityType)))
  const node = prepared.nodes.find((item) => item.id === nodeId)
  if (!node) {
    return null
  }

  const nodesById = new Map(prepared.nodes.map((item) => [item.id, item]))

  return {
    node,
    incoming: prepared.edges
      .filter((edge) => edge.target === nodeId)
      .flatMap((edge) => {
        const related = nodesById.get(edge.source)
        return related
          ? [{ edgeId: edge.id, relationship: edge.relationship, node: related }]
          : []
      }),
    outgoing: prepared.edges
      .filter((edge) => edge.source === nodeId)
      .flatMap((edge) => {
        const related = nodesById.get(edge.target)
        return related
          ? [{ edgeId: edge.id, relationship: edge.relationship, node: related }]
          : []
      }),
  }
}

export function layoutGraphNodes(nodes: GraphNode[]): Array<GraphNode & { x: number; y: number }> {
  const columns: Record<GraphEntityType, number> = {
    module: 0,
    file: 1,
    class: 2,
    function: 3,
    method: 4,
  }
  const counts: Record<GraphEntityType, number> = {
    module: 0,
    file: 0,
    class: 0,
    function: 0,
    method: 0,
  }

  return nodes.map((node) => {
    const column = columns[node.entityType]
    const row = counts[node.entityType]
    counts[node.entityType] += 1
    return {
      ...node,
      x: column * 240,
      y: row * 110,
    }
  })
}
