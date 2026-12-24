export const GRAPH_ENTITY_TYPES = [
  'file',
  'module',
  'class',
  'function',
  'method',
] as const

export type GraphEntityType = (typeof GRAPH_ENTITY_TYPES)[number]

export const GRAPH_RELATIONSHIP_TYPES = ['contains', 'imports', 'calls'] as const

export type GraphRelationshipType = (typeof GRAPH_RELATIONSHIP_TYPES)[number]

export type GraphNode = {
  id: string
  name: string
  entityType: GraphEntityType
  filePath: string
  startLine?: number
  endLine?: number
}

export type GraphEdge = {
  id: string
  source: string
  target: string
  relationship: GraphRelationshipType
}

export type GraphDataset = {
  nodes: GraphNode[]
  edges: GraphEdge[]
}

export type GraphRelationship = {
  edgeId: string
  relationship: GraphRelationshipType
  node: GraphNode
}

export type NodeInspection = {
  node: GraphNode
  incoming: GraphRelationship[]
  outgoing: GraphRelationship[]
}
