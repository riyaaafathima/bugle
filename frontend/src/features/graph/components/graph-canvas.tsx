import {
  Background,
  BackgroundVariant,
  Controls,
  MiniMap,
  ReactFlow,
  ReactFlowProvider,
  useReactFlow,
  type Edge,
  type NodeMouseHandler,
} from '@xyflow/react'
import { useEffect, useMemo } from 'react'

import {
  GraphEntityNode,
  type GraphEntityFlowNode,
} from '@/features/graph/components/graph-entity-node'
import { layoutGraphNodes } from '@/features/graph/lib/prepare-graph'
import type { GraphEdge, GraphNode } from '@/features/graph/types/graph'

import '@xyflow/react/dist/style.css'

const NODE_TYPES = { entity: GraphEntityNode }

type GraphCanvasProps = {
  nodes: GraphNode[]
  edges: GraphEdge[]
  selectedNodeId: string | null
  onSelectNode: (nodeId: string | null) => void
}

function GraphCanvasInner({
  nodes,
  edges,
  selectedNodeId,
  onSelectNode,
}: GraphCanvasProps) {
  const { fitView } = useReactFlow()

  const flowNodes = useMemo<GraphEntityFlowNode[]>(
    () =>
      layoutGraphNodes(nodes).map((node) => ({
        id: node.id,
        type: 'entity',
        position: { x: node.x, y: node.y },
        data: { label: node.name, entityType: node.entityType },
        selected: node.id === selectedNodeId,
      })),
    [nodes, selectedNodeId],
  )

  const flowEdges = useMemo<Edge[]>(
    () =>
      edges.map((edge) => ({
        id: edge.id,
        source: edge.source,
        target: edge.target,
        label: edge.relationship,
        animated: edge.relationship === 'calls',
        style: { stroke: '#16866B', strokeWidth: 1.4 },
        labelStyle: { fill: '#E8F5F1', fontSize: 10, opacity: 0.7 },
        labelBgStyle: { fill: '#000B09', fillOpacity: 0.8 },
      })),
    [edges],
  )

  useEffect(() => {
    void fitView({ padding: 0.18, duration: 200 })
  }, [fitView, flowNodes.length, flowEdges.length])

  const handleNodeClick: NodeMouseHandler<GraphEntityFlowNode> = (_event, node) => {
    onSelectNode(node.id)
  }

  return (
    <ReactFlow
      nodes={flowNodes}
      edges={flowEdges}
      nodeTypes={NODE_TYPES}
      fitView
      minZoom={0.35}
      maxZoom={1.8}
      nodesConnectable={false}
      nodesDraggable={false}
      elementsSelectable
      panOnScroll
      zoomOnScroll
      proOptions={{ hideAttribution: true }}
      onNodeClick={handleNodeClick}
      onPaneClick={() => onSelectNode(null)}
      className="bg-[#000B09]"
    >
      <Background variant={BackgroundVariant.Dots} color="#16866B" gap={22} size={1} />
      <Controls
        showInteractive={false}
        className="!overflow-hidden !rounded-xl !border !border-[#16866B]/30 !bg-[#041411] !shadow-none [&>button]:!border-[#16866B]/20 [&>button]:!bg-[#041411] [&>button]:!fill-[#E8F5F1]"
      />
      <MiniMap
        pannable
        zoomable
        className="!hidden !overflow-hidden !rounded-xl !border !border-[#16866B]/30 !bg-[#041411] md:!block"
        maskColor="rgba(0, 11, 9, 0.72)"
        nodeColor={(node) => {
          const entityType = (node.data as GraphEntityFlowNode['data'] | undefined)?.entityType
          if (entityType === 'file' || entityType === 'function') {
            return '#00D9A5'
          }
          return entityType ? '#16866B' : '#075440'
        }}
      />
    </ReactFlow>
  )
}

export function GraphCanvas(props: GraphCanvasProps) {
  return (
    <div className="h-full min-h-[22rem] w-full overflow-hidden rounded-2xl border border-[#16866B]/25 bg-[#000B09]">
      <ReactFlowProvider>
        <GraphCanvasInner {...props} />
      </ReactFlowProvider>
    </div>
  )
}
