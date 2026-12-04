"use client"

import { StatusDot } from "@/components/shared/status-badge"
import { SystemBadge } from "@/components/shared/system-badge"
import { Badge } from "@/components/ui/badge"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import {
  CAPABILITY_KINDS,
  opsOf,
  type CapabilityKind,
  type Connector,
  type ConnectorHealth,
} from "@/lib/api/connections"
import { fmtDuration, relTime } from "@/lib/fmt"
import { cn } from "@/lib/utils"

export type LastTest = { operation: string; ok: boolean; latency_ms: number | null; at: string }

export function HealthCell({ health }: { health: ConnectorHealth | undefined }) {
  if (!health) {
    return (
      <span className="inline-flex items-center gap-2 text-muted-foreground">
        <StatusDot tone="neutral" />
        Not checked
      </span>
    )
  }
  const healthy = health.healthy === true
  return (
    <div className="min-w-0">
      <span className="inline-flex items-center gap-2">
        <StatusDot tone={health.healthy === null || health.healthy === undefined ? "neutral" : healthy ? "success" : "danger"} />
        <span className="font-medium">{health.healthy === null || health.healthy === undefined ? "Unknown" : healthy ? "Healthy" : "Unhealthy"}</span>
        <span className="tabular-nums text-muted-foreground">{fmtDuration(health.latency_ms)}</span>
      </span>
      {health.last_error?.message ? (
        <div className="mt-0.5 max-w-[18rem] truncate text-xs text-red-600 dark:text-red-400" title={health.last_error.message}>
          Last error: {health.last_error.message}
        </div>
      ) : health.detail ? (
        <div className="mt-0.5 max-w-[18rem] truncate text-xs text-muted-foreground" title={health.detail}>
          {health.detail}
        </div>
      ) : null}
    </div>
  )
}

function OpBadges({ connector, kind }: { connector: Connector; kind: CapabilityKind }) {
  const ops = opsOf(connector, kind)
  if (ops.length === 0) return <span className="text-muted-foreground">0</span>
  return (
    <div className="flex max-w-[22rem] flex-col gap-1">
      <span className="text-base font-semibold tabular-nums">{ops.length}</span>
      <div className="flex flex-wrap gap-1">
        {ops.map((o) => (
          <Tooltip key={o.name}>
            <TooltipTrigger asChild>
              <Badge variant="outline" className="font-mono text-[11px] font-normal">
                {o.name}
              </Badge>
            </TooltipTrigger>
            <TooltipContent>{o.summary ?? o.name}</TooltipContent>
          </Tooltip>
        ))}
      </div>
    </div>
  )
}

export function CapabilityMatrix({
  connectors,
  health,
  lastTests,
  onOpen,
}: {
  connectors: Connector[]
  health: Record<string, ConnectorHealth>
  lastTests: Record<string, LastTest>
  onOpen: (name: string) => void
}) {
  return (
    <div className="overflow-x-auto rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Connector</TableHead>
            <TableHead>Health</TableHead>
            {CAPABILITY_KINDS.map((k) => (
              <TableHead key={k.key}>{k.label}</TableHead>
            ))}
            <TableHead>Last test call</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {connectors.map((c) => {
            const last = lastTests[c.name]
            return (
              <TableRow key={c.name} className="cursor-pointer align-top" onClick={() => onOpen(c.name)}>
                <TableCell>
                  <button
                    type="button"
                    onClick={(e) => {
                      e.stopPropagation()
                      onOpen(c.name)
                    }}
                    className="flex flex-col items-start gap-1 rounded text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                  >
                    <span className="inline-flex items-center gap-2">
                      <span className="font-mono text-[0.8125rem] font-medium text-primary">{c.name}</span>
                      <SystemBadge system={c.system} />
                    </span>
                    {c.description ? <span className="max-w-[20rem] text-xs text-muted-foreground">{c.description}</span> : null}
                    {c.auth_mode ? <span className="text-xs text-muted-foreground">Auth: {c.auth_mode}</span> : null}
                  </button>
                </TableCell>
                <TableCell>
                  <HealthCell health={health[c.name]} />
                </TableCell>
                {CAPABILITY_KINDS.map((k) => (
                  <TableCell key={k.key}>
                    <OpBadges connector={c} kind={k.key} />
                  </TableCell>
                ))}
                <TableCell>
                  {last ? (
                    <div className="text-sm">
                      <span className="inline-flex items-center gap-2">
                        <StatusDot tone={last.ok ? "success" : "danger"} />
                        <span className={cn("font-mono text-[0.8125rem]")}>{last.operation}</span>
                      </span>
                      <div className="text-xs text-muted-foreground">
                        {last.ok ? "Passed" : "Failed"}, {fmtDuration(last.latency_ms)}, {relTime(last.at)}
                      </div>
                    </div>
                  ) : (
                    <span className="text-muted-foreground">None this session</span>
                  )}
                </TableCell>
              </TableRow>
            )
          })}
        </TableBody>
      </Table>
    </div>
  )
}
