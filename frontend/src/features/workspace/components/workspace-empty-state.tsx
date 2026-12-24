import type { LucideIcon } from 'lucide-react'
import type { ReactNode } from 'react'

type WorkspaceEmptyStateProps = {
  icon: LucideIcon
  eyebrow: string
  title: string
  description: string
  children?: ReactNode
}

export function WorkspaceEmptyState({
  icon: Icon,
  eyebrow,
  title,
  description,
  children,
}: WorkspaceEmptyStateProps) {
  return (
    <section className="mx-auto flex w-full max-w-2xl flex-col items-start rounded-2xl border border-[#16866B]/25 bg-[#041411]/80 px-6 py-8 sm:px-8">
      <span className="grid size-10 place-items-center rounded-xl border border-[#16866B]/30 bg-[#00D9A5]/8 text-[#00D9A5]">
        <Icon className="size-5" aria-hidden />
      </span>
      <p className="mt-5 text-[0.7rem] font-medium tracking-[0.18em] text-[#00D9A5]/80 uppercase">
        {eyebrow}
      </p>
      <h1 className="mt-2 text-2xl font-semibold tracking-tight text-[#E8F5F1]">{title}</h1>
      <p className="mt-3 max-w-xl text-sm leading-relaxed text-[#E8F5F1]/65">{description}</p>
      {children}
    </section>
  )
}
