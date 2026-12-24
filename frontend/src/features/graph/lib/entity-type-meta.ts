import type { GraphEntityType } from '@/features/graph/types/graph'

export const ENTITY_TYPE_LABELS: Record<GraphEntityType, string> = {
  file: 'File',
  module: 'Module',
  class: 'Class',
  function: 'Function',
  method: 'Method',
}

export const ENTITY_TYPE_STYLES: Record<
  GraphEntityType,
  { badge: string; border: string; glow: string }
> = {
  file: {
    badge: 'bg-[#00D9A5]/15 text-[#00D9A5]',
    border: 'border-[#00D9A5]/45',
    glow: 'shadow-[0_0_18px_rgba(0,217,165,0.16)]',
  },
  module: {
    badge: 'bg-[#16866B]/25 text-[#7EE0C4]',
    border: 'border-[#16866B]/55',
    glow: 'shadow-[0_0_18px_rgba(22,134,107,0.18)]',
  },
  class: {
    badge: 'bg-[#3DDC97]/15 text-[#3DDC97]',
    border: 'border-[#3DDC97]/40',
    glow: 'shadow-[0_0_18px_rgba(61,220,151,0.14)]',
  },
  function: {
    badge: 'bg-[#7CFFCB]/12 text-[#B8FFE4]',
    border: 'border-[#7CFFCB]/35',
    glow: 'shadow-[0_0_18px_rgba(124,255,203,0.12)]',
  },
  method: {
    badge: 'bg-[#075440]/50 text-[#9BE7D2]',
    border: 'border-[#0E7A5F]/70',
    glow: 'shadow-[0_0_18px_rgba(7,84,64,0.28)]',
  },
}
