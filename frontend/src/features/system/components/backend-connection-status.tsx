import { RefreshCw } from 'lucide-react'

import { Button } from '@/components/ui/button'
import { useHealth } from '@/features/system/api/get-health'
import { ApiError } from '@/lib/api-client'
import { cn } from '@/lib/utils'

type BackendConnectionStatusProps = {
  className?: string
}

export function BackendConnectionStatus({ className }: BackendConnectionStatusProps) {
  const { data, error, isPending, isError, isFetching, refetch } = useHealth()

  const label = isPending
    ? 'Checking backend…'
    : isError
      ? 'Backend unreachable'
      : `Connected to ${data.app_name}`
  const detail = error instanceof ApiError ? error.message : undefined

  return (
    <div
      role="status"
      aria-live="polite"
      title={detail}
      className={cn(
        'inline-flex items-center gap-2 rounded-full border bg-card px-3 py-1 text-sm backdrop-blur-md',
        className,
      )}
    >
      <span
        aria-hidden
        className={cn(
          'size-2 rounded-full',
          isPending && 'animate-pulse bg-muted-foreground',
          isError && 'bg-destructive',
          !isPending && !isError && 'bg-success shadow-[0_0_8px] shadow-success',
        )}
      />
      <span className={cn(isError ? 'text-destructive' : 'text-muted-foreground')}>
        {label}
      </span>
      {isError && (
        <Button
          variant="ghost"
          size="icon-xs"
          aria-label="Retry connection"
          disabled={isFetching}
          onClick={() => void refetch()}
        >
          <RefreshCw className={cn(isFetching && 'animate-spin')} />
        </Button>
      )}
    </div>
  )
}
