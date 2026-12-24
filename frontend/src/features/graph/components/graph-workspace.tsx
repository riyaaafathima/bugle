import { Share2 } from 'lucide-react'
import { useMemo, useState } from 'react'

import { WorkspaceEmptyState } from '@/features/workspace/components/workspace-empty-state'
import { GraphCanvas } from '@/features/graph/components/graph-canvas'
import { GraphFilters } from '@/features/graph/components/graph-filters'
import { NodeInspector } from '@/features/graph/components/node-inspector'
import {
  DEMO_GRAPH_FIXTURE,
  DEMO_GRAPH_FIXTURE_NOTICE,
} from '@/features/graph/data/demo-graph-fixture'
import { inspectNode, prepareGraph } from '@/features/graph/lib/prepare-graph'
import {
  GRAPH_ENTITY_TYPES,
  type GraphDataset,
  type GraphEntityType,
} from '@/features/graph/types/graph'

type GraphWorkspaceProps = {
  dataset?: GraphDataset
}

export function GraphWorkspace({ dataset = DEMO_GRAPH_FIXTURE }: GraphWorkspaceProps) {
  const [visibleTypes, setVisibleTypes] = useState<Set<GraphEntityType>>(
    () => new Set(GRAPH_ENTITY_TYPES),
  )
  const [selectedNodeId, setSelectedNodeId] = useState<string | null>(null)

  const prepared = useMemo(
    () => prepareGraph(dataset, visibleTypes),
    [dataset, visibleTypes],
  )
  const inspection = selectedNodeId
    ? inspectNode(dataset, selectedNodeId, visibleTypes)
    : null

  function toggleType(entityType: GraphEntityType) {
    setVisibleTypes((current) => {
      const next = new Set(current)
      if (next.has(entityType)) {
        next.delete(entityType)
      } else {
        next.add(entityType)
      }
      return next
    })
    setSelectedNodeId((current) => {
      if (!current) {
        return current
      }
      const node = dataset.nodes.find((item) => item.id === current)
      const hidingSelectedType =
        Boolean(node) && visibleTypes.has(entityType) && node?.entityType === entityType
      return hidingSelectedType ? null : current
    })
  }

  if (dataset.nodes.length === 0) {
    return (
      <WorkspaceEmptyState
        icon={Share2}
        eyebrow="Graph"
        title="Dependency graph"
        description="No graph nodes are available to display. Graph construction has not produced any data for this view."
      />
    )
  }

  return (
    <div className="flex h-full min-h-[32rem] flex-col gap-4">
      <div className="flex flex-col gap-3 lg:flex-row lg:items-end lg:justify-between">
        <div>
          <p className="text-[0.7rem] font-medium tracking-[0.18em] text-[#00D9A5]/80 uppercase">
            Graph
          </p>
          <h1 className="mt-1 text-2xl font-semibold tracking-tight text-[#E8F5F1]">
            Dependency graph
          </h1>
          <p className="mt-2 max-w-2xl text-sm leading-relaxed text-[#E8F5F1]/60">
            {DEMO_GRAPH_FIXTURE_NOTICE}
          </p>
        </div>
        <GraphFilters visibleTypes={visibleTypes} onToggle={toggleType} />
      </div>

      {prepared.nodes.length === 0 ? (
        <div className="flex flex-1 items-center justify-center rounded-2xl border border-[#16866B]/25 bg-[#041411]/70 px-6 py-12 text-center">
          <p className="max-w-md text-sm text-[#E8F5F1]/65">
            No nodes match the current type filters. Turn a category back on to restore the graph.
          </p>
        </div>
      ) : (
        <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-[minmax(0,1fr)_auto]">
          <GraphCanvas
            nodes={prepared.nodes}
            edges={prepared.edges}
            selectedNodeId={inspection?.node.id ?? null}
            onSelectNode={setSelectedNodeId}
          />
          {inspection ? (
            <NodeInspector
              inspection={inspection}
              onClose={() => setSelectedNodeId(null)}
              onSelectRelated={setSelectedNodeId}
            />
          ) : null}
        </div>
      )}
    </div>
  )
}
