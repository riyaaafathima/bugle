import { GRAPH_ENTITY_TYPES, type GraphEntityType } from '@/features/graph/types/graph'
import { ENTITY_TYPE_LABELS } from '@/features/graph/lib/entity-type-meta'
import { cn } from '@/lib/utils'

type GraphFiltersProps = {
  visibleTypes: ReadonlySet<GraphEntityType>
  onToggle: (entityType: GraphEntityType) => void
}

export function GraphFilters({ visibleTypes, onToggle }: GraphFiltersProps) {
  return (
    <fieldset className="flex flex-wrap items-center gap-2">
      <legend className="sr-only">Filter graph by entity type</legend>
      {GRAPH_ENTITY_TYPES.map((entityType) => {
        const checked = visibleTypes.has(entityType)
        return (
          <label
            key={entityType}
            className={cn(
              'inline-flex cursor-pointer items-center gap-2 rounded-full border px-3 py-1.5 text-xs transition-colors',
              checked
                ? 'border-[#00D9A5]/45 bg-[#00D9A5]/10 text-[#E8F5F1]'
                : 'border-[#16866B]/25 bg-transparent text-[#E8F5F1]/45',
            )}
          >
            <input
              type="checkbox"
              className="size-3.5 accent-[#00D9A5]"
              checked={checked}
              onChange={() => onToggle(entityType)}
            />
            {ENTITY_TYPE_LABELS[entityType]}
          </label>
        )
      })}
    </fieldset>
  )
}
