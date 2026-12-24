import { X } from 'lucide-react'

import { ENTITY_TYPE_LABELS } from '@/features/graph/lib/entity-type-meta'
import type { GraphRelationship, NodeInspection } from '@/features/graph/types/graph'

type NodeInspectorProps = {
  inspection: NodeInspection
  onClose: () => void
  onSelectRelated: (nodeId: string) => void
}

function RelationshipList({
  title,
  items,
  onSelectRelated,
}: {
  title: string
  items: GraphRelationship[]
  onSelectRelated: (nodeId: string) => void
}) {
  return (
    <section>
      <h3 className="text-xs font-medium tracking-wide text-[#E8F5F1]/45 uppercase">{title}</h3>
      {items.length === 0 ? (
        <p className="mt-2 text-sm text-[#E8F5F1]/50">None in the current view.</p>
      ) : (
        <ul className="mt-2 space-y-1.5">
          {items.map((item) => (
            <li key={item.edgeId}>
              <button
                type="button"
                onClick={() => onSelectRelated(item.node.id)}
                className="flex w-full items-center justify-between rounded-lg border border-[#16866B]/20 bg-black/20 px-3 py-2 text-left text-sm text-[#E8F5F1] hover:border-[#00D9A5]/40"
              >
                <span className="truncate">{item.node.name}</span>
                <span className="ml-3 shrink-0 text-xs text-[#00D9A5]/80">{item.relationship}</span>
              </button>
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}

export function NodeInspector({ inspection, onClose, onSelectRelated }: NodeInspectorProps) {
  const { node, incoming, outgoing } = inspection
  const lineRange =
    node.startLine !== undefined && node.endLine !== undefined
      ? `${node.startLine}–${node.endLine}`
      : 'Not available'

  return (
    <aside
      aria-label="Node inspector"
      className="flex h-full w-full flex-col rounded-2xl border border-[#16866B]/25 bg-[#041411]/95 p-4 lg:w-80"
    >
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-[0.7rem] font-medium tracking-[0.16em] text-[#00D9A5]/80 uppercase">
            Inspector
          </p>
          <h2 className="mt-1 truncate text-lg font-semibold text-[#E8F5F1]">{node.name}</h2>
        </div>
        <button
          type="button"
          onClick={onClose}
          aria-label="Close inspector"
          className="rounded-lg p-1.5 text-[#E8F5F1]/60 hover:bg-white/5 hover:text-[#E8F5F1] focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#00D9A5]"
        >
          <X className="size-4" aria-hidden />
        </button>
      </div>

      <dl className="mt-4 space-y-3 text-sm">
        <div>
          <dt className="text-xs tracking-wide text-[#E8F5F1]/45 uppercase">Entity type</dt>
          <dd className="mt-1 text-[#E8F5F1]">{ENTITY_TYPE_LABELS[node.entityType]}</dd>
        </div>
        <div>
          <dt className="text-xs tracking-wide text-[#E8F5F1]/45 uppercase">File path</dt>
          <dd className="mt-1 break-all font-mono text-[#E8F5F1]">{node.filePath}</dd>
        </div>
        <div>
          <dt className="text-xs tracking-wide text-[#E8F5F1]/45 uppercase">Line range</dt>
          <dd className="mt-1 text-[#E8F5F1]">{lineRange}</dd>
        </div>
      </dl>

      <div className="mt-5 space-y-4 overflow-y-auto">
        <RelationshipList
          title="Incoming relationships"
          items={incoming}
          onSelectRelated={onSelectRelated}
        />
        <RelationshipList
          title="Outgoing relationships"
          items={outgoing}
          onSelectRelated={onSelectRelated}
        />
      </div>
    </aside>
  )
}
