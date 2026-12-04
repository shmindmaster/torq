"use client"

import * as React from "react"
import { PlayIcon, SendIcon } from "lucide-react"
import { toast } from "sonner"

import { ChartCard } from "@/components/analyze/tiles"
import { useApp } from "@/components/shell/providers"
import { EmptyPanel, Query } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useApiMutation, useApiQuery } from "@/lib/api/hooks"
import {
  drainSchema,
  scanQueueSchema,
  simulateSchema,
  webhookEventsSchema,
  type DrainResult,
  type ScanEntry,
  type SimulateResult,
  type WebhookEvent,
} from "@/lib/api/connections"
import { fmtDateTime, fmtInt, titleCase } from "@/lib/fmt"

function errMessage(e: unknown): string {
  return e instanceof Error ? e.message : "The request failed."
}

function scanRef(v: unknown): string {
  if (v === null || v === undefined || v === "") return "none"
  if (typeof v === "object") {
    const id = (v as Record<string, unknown>).id
    return id !== undefined && id !== null ? String(id) : JSON.stringify(v)
  }
  return String(v)
}

function EntryRow({ e }: { e: ScanEntry }) {
  const items = e.items ?? []
  const proposals = e.result?.proposals?.length
  const scanned = e.result?.scanned_items?.length
  return (
    <TableRow>
      <TableCell>
        <Mono>{String(e.id)}</Mono>
      </TableCell>
      <TableCell>
        <StatusBadge status={e.status} />
      </TableCell>
      <TableCell>
        <div className="flex max-w-[16rem] flex-wrap items-center gap-1">
          <span className="tabular-nums">{items.length}</span>
          <span className="truncate font-mono text-xs text-muted-foreground" title={items.join(", ")}>
            {items.slice(0, 3).join(", ")}
            {items.length > 3 ? ` +${items.length - 3}` : ""}
          </span>
        </div>
      </TableCell>
      <TableCell>{e.source ? titleCase(e.source) : "n/a"}</TableCell>
      <TableCell className="max-w-[18rem] truncate" title={e.reason ?? undefined}>
        {e.reason ?? "n/a"}
      </TableCell>
      <TableCell>{e.requested_by ?? "n/a"}</TableCell>
      <TableCell>{e.ref ? <Mono>{e.ref}</Mono> : "n/a"}</TableCell>
      <TableCell className="whitespace-nowrap">{fmtDateTime(e.created_at)}</TableCell>
      <TableCell className="whitespace-nowrap">{e.done_at ? fmtDateTime(e.done_at) : "Not run"}</TableCell>
      <TableCell className="tabular-nums">
        {proposals !== undefined || scanned !== undefined ? `${fmtInt(proposals ?? 0)} proposals from ${fmtInt(scanned ?? 0)} items` : "n/a"}
      </TableCell>
    </TableRow>
  )
}

function EventRow({ e }: { e: WebhookEvent }) {
  return (
    <TableRow>
      <TableCell className="whitespace-nowrap">{fmtDateTime(e.ts)}</TableCell>
      <TableCell>
        <Mono>{e.eventid === null || e.eventid === undefined ? "n/a" : String(e.eventid)}</Mono>
      </TableCell>
      <TableCell>{e.wonum ? <Mono>{e.wonum}</Mono> : "n/a"}</TableCell>
      <TableCell>{e.status ? titleCase(e.status) : "n/a"}</TableCell>
      <TableCell className="max-w-[24rem] truncate" title={e.outcome ?? undefined}>
        {e.outcome ?? "n/a"}
      </TableCell>
      <TableCell>
        <Mono>{scanRef(e.scan)}</Mono>
      </TableCell>
    </TableRow>
  )
}

export function QueuePanel({ webhook }: { webhook: { path?: string | null; header?: string | null } | null | undefined }) {
  const { actor } = useApp()
  const queue = useApiQuery("/connectors/scan-queue", scanQueueSchema, { refetchInterval: 10_000 })
  const events = useApiQuery("/connectors/webhook-events", webhookEventsSchema, { refetchInterval: 10_000 })
  const [wonum, setWonum] = React.useState("")

  const drain = useApiMutation<{ approver: string }, DrainResult>("/connectors/scan-queue/drain", drainSchema, ["/connectors", "/proposals"])
  const simulate = useApiMutation<{ wonum: string }, SimulateResult>("/connectors/webhook/simulate", simulateSchema, ["/connectors"])

  const queued = queue.data?.summary?.queued ?? 0

  return (
    <div className="grid gap-4 xl:grid-cols-2">
      <ChartCard className="xl:col-span-2" title="Scan queue" unit={queue.data?.summary ? `${fmtInt(queued)} queued, ${fmtInt(queue.data.summary.done)} done, ${fmtInt(queue.data.summary.failed)} failed` : undefined}>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <p className="max-w-3xl text-sm text-muted-foreground">
            Items queued by the Maximo webhook or by an MCP client wait here until a person runs the queue. Running it scans the items and writes proposals for review. It does not approve or execute anything.
          </p>
          <Button
            size="sm"
            disabled={drain.isPending || queued === 0}
            onClick={() =>
              drain.mutate(
                { approver: actor },
                {
                  onSuccess: (r) => toast.success(`Ran ${fmtInt(r.drained ?? 0)} queued ${(r.drained ?? 0) === 1 ? "scan" : "scans"}`),
                  onError: (e) => toast.error(errMessage(e)),
                }
              )
            }
          >
            <PlayIcon data-icon="inline-start" />
            {drain.isPending ? "Running" : "Run queued scans"}
          </Button>
        </div>
        <Query
          q={queue}
          isEmpty={(d) => (d.entries ?? []).length === 0}
          empty={<EmptyPanel className="py-8" title="The scan queue is empty" hint="Simulate a webhook below, or queue a scan from an MCP client." />}
        >
          {(d) => (
            <div className="overflow-x-auto rounded-lg border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Id</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Items</TableHead>
                    <TableHead>Source</TableHead>
                    <TableHead>Reason</TableHead>
                    <TableHead>Requested by</TableHead>
                    <TableHead>Reference</TableHead>
                    <TableHead>Queued</TableHead>
                    <TableHead>Run</TableHead>
                    <TableHead>Result</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(d.entries ?? []).map((e) => (
                    <EntryRow key={String(e.id)} e={e} />
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </Query>
      </ChartCard>

      <ChartCard title="Simulate a Maximo webhook">
        <p className="text-sm text-muted-foreground">
          Posts a work order event to the console as Maximo would{webhook?.path ? ` (${webhook.path}` : ""}
          {webhook?.path && webhook.header ? `, header ${webhook.header}` : ""}
          {webhook?.path ? ")" : ""}. The event queues a scan. It only works while Maximo is the mock.
        </p>
        <form
          className="flex flex-wrap items-end gap-2"
          onSubmit={(ev) => {
            ev.preventDefault()
            const w = wonum.trim()
            if (!w) return
            simulate.mutate(
              { wonum: w },
              {
                onSuccess: () => toast.success(`Webhook for ${w} queued a scan`),
                onError: (e) => toast.error(errMessage(e)),
              }
            )
          }}
        >
          <div className="min-w-48 flex-1">
            <label htmlFor="sim-wonum" className="mb-1 block text-xs font-medium text-muted-foreground">
              Work order number
            </label>
            <Input id="sim-wonum" value={wonum} onChange={(e) => setWonum(e.target.value)} className="font-mono" autoComplete="off" />
          </div>
          <Button type="submit" size="sm" disabled={simulate.isPending || wonum.trim() === ""}>
            <SendIcon data-icon="inline-start" />
            {simulate.isPending ? "Sending" : "Simulate webhook"}
          </Button>
        </form>
        {simulate.isError ? <p className="text-sm text-red-600 dark:text-red-400">{simulate.error.message}</p> : null}
      </ChartCard>

      <ChartCard title="Webhook event log" unit={events.data ? `${fmtInt(events.data.events.length)} events` : undefined}>
        <Query
          q={events}
          isEmpty={(d) => d.events.length === 0}
          empty={<EmptyPanel className="py-8" title="No webhook events yet" hint="Events appear here when Maximo posts a work order change." />}
        >
          {(d) => (
            <div className="max-h-96 overflow-auto rounded-lg border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Time</TableHead>
                    <TableHead>Event</TableHead>
                    <TableHead>Work order</TableHead>
                    <TableHead>Status</TableHead>
                    <TableHead>Outcome</TableHead>
                    <TableHead>Scan</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {d.events.map((e, i) => (
                    <EventRow key={`${String(e.eventid ?? "")}-${i}`} e={e} />
                  ))}
                </TableBody>
              </Table>
            </div>
          )}
        </Query>
      </ChartCard>
    </div>
  )
}
