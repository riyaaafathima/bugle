import { Handle, Position, type Node, type NodeProps } from '@xyflow/react'

import {
  ENTITY_TYPE_LABELS,
  ENTITY_TYPE_STYLES,
} from '@/features/graph/lib/entity-type-meta'
import type { GraphEntityType } from '@/features/graph/types/graph'
import { cn } from '@/lib/utils'

export type GraphEntityNodeData = {
  label: string
  entityType: GraphEntityType
}

export type GraphEntityFlowNode = Node<GraphEntityNodeData, 'entity'>

export function GraphEntityNode({ data, selected }: NodeProps<GraphEntityFlowNode>) {
  const styles = ENTITY_TYPE_STYLES[data.entityType]

  return (
    <div
      className={cn(
        'min-w-[148px] rounded-xl border bg-[#041411]/95 px-3 py-2.5 text-left',
        styles.border,
        selected ? styles.glow : 'shadow-none',
        selected && 'ring-2 ring-[#00D9A5]/70',
      )}
    >
      <Handle
        type="target"
        position={Position.Left}
        className="!size-2 !border-[#000B09] !bg-[#16866B]"
      />
      <p
        className={cn(
          'inline-flex rounded-full px-2 py-0.5 text-[0.65rem] font-medium tracking-wide uppercase',
          styles.badge,
        )}
      >
        {ENTITY_TYPE_LABELS[data.entityType]}
      </p>
      <p className="mt-1.5 truncate text-sm font-medium text-[#E8F5F1]">{data.label}</p>
      <Handle
        type="source"
        position={Position.Right}
        className="!size-2 !border-[#000B09] !bg-[#00D9A5]"
      />
    </div>
  )
}
