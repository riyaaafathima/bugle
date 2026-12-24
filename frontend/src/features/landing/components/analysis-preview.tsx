import { AlertTriangle, GitBranch, Loader2 } from 'lucide-react'

import { Badge } from '@/components/ui/badge'
import {
  DEMO_FINDINGS,
  DEMO_GRAPH_EDGES,
  DEMO_GRAPH_NODES,
  DEMO_REPOSITORY,
  type DemoFindingSeverity,
} from '@/features/landing/data/demo-analysis-preview'
import { useRepositoryRegistration } from '@/features/repositories/context/repository-registration-context'
import { formatRepositoryLabel } from '@/features/repositories/lib/format-repository-label'
import type { RepositoryStatus } from '@/features/repositories/types/repository'
import { cn } from '@/lib/utils'

const severityVariant: Record<
  DemoFindingSeverity,
  'destructive' | 'warning' | 'info'
> = {
  critical: 'destructive',
  medium: 'warning',
  info: 'info',
}

const severityLabel: Record<DemoFindingSeverity, string> = {
  critical: 'Critical',
  medium: 'Medium',
  info: 'Info',
}

function nodeById(id: string) {
  return DEMO_GRAPH_NODES.find((n) => n.id === id)!
}

const STATUS_LABELS: Record<RepositoryStatus, string> = {
  pending: 'Pending',
  cloning: 'Cloning',
  ready: 'Ready',
  failed: 'Failed',
}

export function AnalysisPreview({ className }: { className?: string }) {
  const { activeRepository } = useRepositoryRegistration()
  const isLiveRepository = activeRepository !== null
  const headerLabel = isLiveRepository
    ? formatRepositoryLabel(activeRepository.remote_url, activeRepository.name)
    : { owner: DEMO_REPOSITORY.owner, repo: DEMO_REPOSITORY.name }
  const branchLabel = isLiveRepository
    ? activeRepository.default_branch ?? 'default branch not set'
    : DEMO_REPOSITORY.branch
  const statusLabel = isLiveRepository
    ? STATUS_LABELS[activeRepository.status]
    : DEMO_REPOSITORY.progressLabel

  return (
    <div
      className={cn(
        'relative isolate overflow-hidden rounded-2xl border border-white/10 bg-card/45 p-4 shadow-[0_24px_80px_-24px_oklch(0_0_0_/0.85)] backdrop-blur-xl sm:p-5',
        className,
      )}
      aria-label={
        isLiveRepository
          ? `Registered repository ${headerLabel.owner}/${headerLabel.repo}`
          : 'Product preview (demonstration data)'
      }
      data-demo={isLiveRepository ? 'false' : 'true'}
    >
      <div
        aria-hidden
        className="pointer-events-none absolute -right-16 -top-20 size-56 rounded-full bg-primary/10 blur-3xl"
      />
      <div
        aria-hidden
        className="pointer-events-none absolute -bottom-24 -left-10 size-48 rounded-full bg-brand-teal/10 blur-3xl"
      />

      <header className="relative flex flex-wrap items-start justify-between gap-3 border-b border-border/50 pb-4">
        <div className="min-w-0 space-y-1">
          <p className="text-xs font-medium uppercase tracking-[0.14em] text-muted-foreground">
            Repository analysis
          </p>
          <p className="truncate font-mono text-sm text-foreground">
            {headerLabel.owner}/{headerLabel.repo}
          </p>
          <p className="flex items-center gap-1.5 text-xs text-muted-foreground">
            <GitBranch className="size-3.5" aria-hidden />
            {branchLabel}
          </p>
          {isLiveRepository ? (
            <p className="truncate font-mono text-[0.7rem] text-muted-foreground/90">
              {activeRepository.remote_url}
            </p>
          ) : null}
        </div>
        <Badge
          variant={isLiveRepository && activeRepository.status === 'failed' ? 'destructive' : 'info'}
          className="gap-1.5 pr-2.5"
        >
          {!isLiveRepository ||
          activeRepository.status === 'pending' ||
          activeRepository.status === 'cloning' ? (
            <Loader2 className="size-3 animate-spin motion-reduce:animate-none" aria-hidden />
          ) : null}
          {statusLabel}
        </Badge>
      </header>

      <div className="relative mt-4 grid gap-4 lg:grid-cols-[1.1fr_0.9fr]">
        <div className="rounded-xl border border-border/50 bg-background/35 p-3">
          <p className="mb-2 text-xs font-medium text-muted-foreground">Dependency graph</p>
          <svg
            viewBox="0 0 100 110"
            className="h-auto w-full text-muted-foreground"
            role="img"
            aria-label="Dependency graph with highlighted webhook module"
          >
            <defs>
              <linearGradient id="demo-edge" x1="0" y1="0" x2="1" y2="0">
                <stop offset="0%" stopColor="oklch(0.72 0.02 150 / 0.35)" />
                <stop offset="100%" stopColor="oklch(0.9 0.22 128 / 0.55)" />
              </linearGradient>
            </defs>
            {DEMO_GRAPH_EDGES.map((edge) => {
              const from = nodeById(edge.from)
              const to = nodeById(edge.to)
              return (
                <line
                  key={`${edge.from}-${edge.to}`}
                  x1={from.x}
                  y1={from.y}
                  x2={to.x}
                  y2={to.y}
                  stroke="url(#demo-edge)"
                  strokeWidth="0.6"
                  strokeOpacity="0.9"
                />
              )
            })}
            {DEMO_GRAPH_NODES.map((node) => (
              <g key={node.id}>
                <circle
                  cx={node.x}
                  cy={node.y}
                  r={node.highlighted ? 4.8 : 3.6}
                  className={cn(
                    node.highlighted
                      ? 'fill-primary/25 stroke-primary'
                      : 'fill-background/80 stroke-border',
                  )}
                  strokeWidth="0.7"
                />
                {node.highlighted && (
                  <circle
                    cx={node.x}
                    cy={node.y}
                    r="7.5"
                    className="fill-none stroke-primary/35"
                    strokeWidth="0.5"
                  />
                )}
                <text
                  x={node.x}
                  y={node.y + (node.highlighted ? 9 : 8)}
                  textAnchor="middle"
                  className="fill-muted-foreground text-[3.2px] font-mono"
                >
                  {node.label}
                </text>
              </g>
            ))}
          </svg>
        </div>

        <div className="space-y-2">
          <p className="text-xs font-medium text-muted-foreground">Findings</p>
          <ul className="space-y-2">
            {DEMO_FINDINGS.map((finding) => (
              <li
                key={finding.id}
                className={cn(
                  'rounded-lg border border-border/50 bg-background/40 px-3 py-2.5 transition-colors',
                  finding.severity === 'critical' && 'border-destructive/25 bg-destructive/5',
                )}
              >
                <div className="flex items-start justify-between gap-2">
                  <p className="text-sm leading-snug text-foreground">{finding.title}</p>
                  <Badge variant={severityVariant[finding.severity]} className="shrink-0">
                    {severityLabel[finding.severity]}
                  </Badge>
                </div>
                <p className="mt-1 font-mono text-[0.72rem] text-muted-foreground">
                  {finding.file}
                </p>
              </li>
            ))}
          </ul>
        </div>
      </div>

      <footer className="relative mt-4 flex flex-wrap items-center gap-2 border-t border-border/50 pt-3">
        <AlertTriangle className="size-3.5 text-warning" aria-hidden />
        <p className="text-xs text-muted-foreground">
          {isLiveRepository
            ? `Repository registered (${activeRepository.id}). Dependency graph and findings below remain demonstration data until analysis is implemented.`
            : 'Preview uses static demonstration data. Connect a repository to run a live analysis.'}
        </p>
      </footer>
    </div>
  )
}