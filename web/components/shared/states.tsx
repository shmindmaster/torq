"use client"

import { AlertTriangleIcon, InboxIcon, RefreshCwIcon } from "lucide-react"
import type { UseQueryResult } from "@tanstack/react-query"

import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { cn } from "@/lib/utils"

export function EmptyPanel({ title, hint, icon, className, action }: { title: string; hint?: React.ReactNode; icon?: React.ReactNode; className?: string; action?: React.ReactNode }) {
  return (
    <div className={cn("flex flex-col items-center justify-center gap-2 rounded-lg border border-dashed px-6 py-12 text-center", className)}>
      <div className="text-muted-foreground">{icon ?? <InboxIcon className="size-6" />}</div>
      <div className="text-sm font-medium">{title}</div>
      {hint ? <div className="max-w-md text-sm text-muted-foreground">{hint}</div> : null}
      {action}
    </div>
  )
}

export function ErrorPanel({ error, onRetry, className }: { error: unknown; onRetry?: () => void; className?: string }) {
  const msg = error instanceof Error ? error.message : "Something went wrong."
  return (
    <div role="alert" className={cn("flex flex-col items-center justify-center gap-3 rounded-lg border border-red-500/30 bg-red-500/5 px-6 py-10 text-center", className)}>
      <AlertTriangleIcon className="size-6 text-red-600 dark:text-red-400" />
      <div className="text-sm font-medium">Could not load this</div>
      <div className="max-w-md text-sm text-muted-foreground">{msg}</div>
      {onRetry ? (
        <Button size="sm" variant="outline" onClick={onRetry}>
          <RefreshCwIcon data-icon="inline-start" />
          Retry
        </Button>
      ) : null}
    </div>
  )
}

export function SkeletonRows({ rows = 6, className }: { rows?: number; className?: string }) {
  return (
    <div className={cn("flex flex-col gap-2", className)} aria-busy="true" aria-label="Loading">
      {Array.from({ length: rows }).map((_, i) => (
        <Skeleton key={i} className="h-10 w-full" />
      ))}
    </div>
  )
}

export function SkeletonCards({ count = 4, className }: { count?: number; className?: string }) {
  return (
    <div className={cn("grid gap-4 sm:grid-cols-2 xl:grid-cols-4", className)} aria-busy="true" aria-label="Loading">
      {Array.from({ length: count }).map((_, i) => (
        <Skeleton key={i} className="h-36 w-full" />
      ))}
    </div>
  )
}

/** Renders loading, error (with retry) and the content for a TanStack query. */
export function Query<T>({ q, children, skeleton, isEmpty, empty }: {
  q: UseQueryResult<T, Error>
  children: (data: T) => React.ReactNode
  skeleton?: React.ReactNode
  isEmpty?: (data: T) => boolean
  empty?: React.ReactNode
}) {
  if (q.isPending) return <>{skeleton ?? <SkeletonRows />}</>
  if (q.isError) return <ErrorPanel error={q.error} onRetry={() => q.refetch()} />
  if (isEmpty?.(q.data)) return <>{empty ?? <EmptyPanel title="Nothing here yet" />}</>
  return <>{children(q.data)}</>
}
