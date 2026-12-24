import { NavLink } from 'react-router'

import { WORKSPACE_NAV_ITEMS, workspacePath } from '@/features/workspace/lib/workspace-nav'
import { cn } from '@/lib/utils'

type WorkspaceNavProps = {
  repositoryId: string
  label?: string
  orientation?: 'horizontal' | 'vertical'
  onNavigate?: () => void
}

export function WorkspaceNav({
  repositoryId,
  label = 'Repository workspace',
  orientation = 'horizontal',
  onNavigate,
}: WorkspaceNavProps) {
  return (
    <nav
      aria-label={label}
      className={cn(
        orientation === 'vertical' ? 'flex flex-col gap-1' : 'flex items-center gap-1 overflow-x-auto',
      )}
    >
      {WORKSPACE_NAV_ITEMS.map((item) => (
        <NavLink
          key={item.label}
          to={workspacePath(repositoryId, item.to)}
          end={item.end}
          onClick={onNavigate}
          className={({ isActive }) =>
            cn(
              'rounded-lg px-3 py-2 text-sm whitespace-nowrap transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-[#00D9A5]',
              isActive
                ? 'bg-[#00D9A5]/12 text-[#00D9A5]'
                : 'text-[#E8F5F1]/60 hover:bg-white/4 hover:text-[#E8F5F1]',
            )
          }
        >
          {item.label}
        </NavLink>
      ))}
    </nav>
  )
}
