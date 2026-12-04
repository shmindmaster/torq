"use client"

import * as React from "react"
import Link from "next/link"
import { useRouter, useSearchParams } from "next/navigation"
import { LockIcon, XIcon } from "lucide-react"

import { CodePre } from "@/components/audit/code-pre"
import { DiffView } from "@/components/audit/diff-view"
import { EventIcon } from "@/components/audit/event-icon"
import { DataGrid, gridColumns, type Facet } from "@/components/shared/data-grid"
import { Page } from "@/components/shared/page-header"
import { Query, SkeletonRows } from "@/components/shared/states"
import { StatusBadge, StatusDot } from "@/components/shared/status-badge"
import { Mono, SystemBadge } from "@/components/shared/system-badge"
import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import { Label } from "@/components/ui/label"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { fmtDateTime } from "@/lib/fmt"
import { auditPath, auditSchema, describeEvent, eventMeta, type AuditEvent } from "@/lib/api/audit"
import { useApiQuery } from "@/lib/api/hooks"

type Row = AuditEvent & { _i: number }

const h = gridColumns<Row>()

const columns = h.columns([
  h.accessor((r) => r.ts ?? "", {
    id: "time",
    header: "Time",
    cell: ({ row }) => (
      <span className="whitespace-nowrap tabular-nums" title={row.original.ts ?? undefined}>
        {fmtDateTime(row.original.ts)}
      </span>
    ),
  }),
  h.accessor((r) => r.actor ?? "system", {
    id: "actor",
    header: "Actor",
    cell: ({ row }) => <span className="whitespace-nowrap font-medium">{row.original.actor ?? "system"}</span>,
  }),
  h.accessor((r) => r.role ?? "", {
    id: "role",
    header: "Role",
    cell: ({ row }) => <span className="whitespace-nowrap text-muted-foreground">{row.original.role ?? ""}</span>,
  }),
  h.accessor((r) => r.event, {
    id: "event",
    header: "Event",
    cell: ({ row }) => {
      const m = eventMeta(row.original.event)
      return (
        <span className="inline-flex items-center gap-2 whitespace-nowrap">
          <StatusDot tone={m.tone} />
          {m.label}
        </span>
      )
    },
  }),
  h.accessor((r) => r.proposal ?? "", {
    id: "proposal",
    header: "Proposal",
    cell: ({ row }) =>
      row.original.proposal ? (
        <Link href={`/proposals/${row.original.proposal}`} className="text-primary hover:underline" onClick={(e) => e.stopPropagation()}>
          <Mono>{row.original.proposal}</Mono>
        </Link>
      ) : (
        <span className="text-muted-foreground">n/a</span>
      ),
  }),
  h.accessor((r) => r.decision ?? "", {
    id: "decision",
    header: "Decision",
    cell: ({ row }) =>
      row.original.decision ? (
        <StatusBadge status={row.original.decision === "approve" ? "approved" : row.original.decision === "reject" ? "rejected" : row.original.decision} />
      ) : (
        <span className="text-muted-foreground">n/a</span>
      ),
  }),
  h.display({
    id: "reason",
    header: "Reason or detail",
    cell: ({ row }) => {
      const e = row.original
      const text = e.reason || (e.event === "http" ? `${e.system ?? ""} ${e.method ?? ""} ${e.path ?? ""} ${e.status ?? ""}` : describeEvent(e))
      return <span className="line-clamp-2 max-w-md text-muted-foreground">{text}</span>
    },
  }),
])

const facets: Facet<Row>[] = [
  { id: "event", label: "Event", value: (r) => r.event, display: (v) => eventMeta(v).label },
  { id: "actor", label: "Actor", value: (r) => r.actor ?? "system" },
  { id: "role", label: "Role", value: (r) => r.role },
]

function searchText(r: Row) {
  return [r.actor, r.role, r.event, r.proposal, r.decision, r.reason, r.path].filter(Boolean).join(" ")
}

function eventKey(e: AuditEvent) {
  return [e.ts, e.run, e.event, e.actor, e.proposal, e.path, e.method].join("|")
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="text-sm font-medium">{children}</dd>
    </div>
  )
}

function asText(v: unknown): string {
  if (v === undefined || v === null) return ""
  if (typeof v === "string") {
    const t = v.trim()
    if (t.startsWith("{") || t.startsWith("[")) {
      try {
        return JSON.stringify(JSON.parse(t), null, 2)
      } catch {
        return v
      }
    }
    return v
  }
  return JSON.stringify(v, null, 2)
}

const SPECIAL = ["request", "response", "before", "after"]

function EventSheet({ row, http, proposal, onClose }: { row: Row | null; http: boolean; proposal: string; onClose: () => void }) {
  // The list omits request and response bodies. Fetch the full log only when a row is opened.
  const full = useApiQuery(auditPath({ proposal: proposal || undefined, limit: 500, http, full: true }), auditSchema, {
    enabled: !!row,
    staleTime: 30000,
  })
  const event: AuditEvent | null = React.useMemo(() => {
    if (!row) return null
    const key = eventKey(row)
    return full.data?.events.find((e) => eventKey(e) === key) ?? row
  }, [row, full.data])

  const meta = event ? eventMeta(event.event) : null
  const hasDiff = !!event && event.before !== undefined && event.after !== undefined
  const rest = event ? Object.fromEntries(Object.entries(event).filter(([k]) => !SPECIAL.includes(k) && k !== "_i")) : {}

  return (
    <Sheet open={!!row} onOpenChange={(o) => (!o ? onClose() : undefined)}>
      <SheetContent className="w-full overflow-y-auto sm:max-w-2xl">
        {event && meta ? (
          <>
            <SheetHeader>
              <div className="flex items-center gap-3">
                <EventIcon event={event} />
                <SheetTitle>{meta.label}</SheetTitle>
              </div>
              <SheetDescription>
                {event.actor ?? "System"} {describeEvent(event)}
                {event.proposal ? ` ${event.proposal}` : ""}
              </SheetDescription>
            </SheetHeader>
            <div className="flex flex-col gap-5 px-4 pb-6">
              <dl className="grid grid-cols-2 gap-x-6 gap-y-3">
                <Field label="Time">{fmtDateTime(event.ts)}</Field>
                <Field label="Run">{event.run ? <Mono>{event.run}</Mono> : "n/a"}</Field>
                <Field label="Actor">{event.actor ?? "system"}</Field>
                <Field label="Role">{event.role ?? "n/a"}</Field>
                <Field label="Proposal">
                  {event.proposal ? (
                    <Link href={`/proposals/${event.proposal}`} className="text-primary hover:underline">
                      <Mono>{event.proposal}</Mono>
                    </Link>
                  ) : (
                    "n/a"
                  )}
                </Field>
                <Field label="Decision">{event.decision ? <StatusBadge status={event.decision === "approve" ? "approved" : event.decision === "reject" ? "rejected" : event.decision} /> : "n/a"}</Field>
                {event.system ? <Field label="System"><SystemBadge system={event.system} /></Field> : null}
                {event.path ? <Field label="Call"><Mono>{[event.method, event.path, event.status].filter(Boolean).join(" ")}</Mono></Field> : null}
              </dl>
              {event.reason ? (
                <blockquote className="border-l-2 pl-3 text-sm text-muted-foreground">{event.reason}</blockquote>
              ) : null}

              {hasDiff ? <DiffView before={event.before} after={event.after} label="Before and after" /> : null}

              {!hasDiff && (event.request !== undefined || event.response !== undefined) ? (
                <div className="flex flex-col gap-3">
                  {event.request !== undefined ? <CodePre label="Request (secrets masked)" text={asText(event.request)} maxHeight="20rem" /> : null}
                  {event.response !== undefined ? <CodePre label="Response (secrets masked)" text={asText(event.response)} maxHeight="20rem" /> : null}
                </div>
              ) : null}
              {!hasDiff && event.request === undefined && event.response === undefined && full.isPending && event.event === "http" ? <SkeletonRows rows={2} /> : null}

              <CodePre label="Event record" text={JSON.stringify(rest, null, 2)} maxHeight="18rem" />
            </div>
          </>
        ) : null}
      </SheetContent>
    </Sheet>
  )
}

export function AuditView() {
  const router = useRouter()
  const params = useSearchParams()
  const proposal = params.get("proposal") ?? ""
  const [http, setHttp] = React.useState(false)
  const [selected, setSelected] = React.useState<Row | null>(null)

  const q = useApiQuery(auditPath({ proposal: proposal || undefined, limit: 500, http }), auditSchema, { refetchInterval: 15000 })

  const rows: Row[] = React.useMemo(() => [...(q.data?.events ?? [])].reverse().map((e, i) => ({ ...e, _i: i })), [q.data])

  function clearProposal() {
    const p = new URLSearchParams(params.toString())
    p.delete("proposal")
    const s = p.toString()
    router.replace(s ? `/audit?${s}` : "/audit", { scroll: false })
  }

  return (
    <Page
      title="Audit"
      description="Every decision, scan, execution and policy change, with who did it and why. Select a row to see the full event."
      actions={
        <span className="inline-flex items-center gap-1.5 rounded-md border bg-muted/50 px-2.5 py-1 text-sm text-muted-foreground">
          <LockIcon className="size-3.5" />
          Immutable, append-only log
        </span>
      }
    >
      {proposal ? (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted-foreground">Showing events for proposal</span>
          <Link href={`/proposals/${proposal}`} className="text-primary hover:underline">
            <Mono>{proposal}</Mono>
          </Link>
          <Button variant="ghost" size="sm" onClick={clearProposal}>
            Clear
            <XIcon data-icon="inline-end" />
          </Button>
        </div>
      ) : null}
      <Query q={q} skeleton={<SkeletonRows rows={10} />}>
        {() => (
          <DataGrid
            data={rows}
            columns={columns}
            getRowId={(r) => String(r._i)}
            onRowClick={(r) => setSelected(r)}
            searchText={searchText}
            searchPlaceholder="Search actor, event, proposal, reason"
            facets={facets}
            urlKey="a"
            pageSize={25}
            initialSort={[{ id: "time", desc: true }]}
            dense
            toolbarExtra={
              <div className="flex items-center gap-2">
                <Checkbox id="audit-http" checked={http} onCheckedChange={(v) => setHttp(v === true)} />
                <Label htmlFor="audit-http" className="text-sm font-normal">
                  Include HTTP-level events
                </Label>
              </div>
            }
            emptyMessage="No events match these filters."
          />
        )}
      </Query>
      <EventSheet row={selected} http={http} proposal={proposal} onClose={() => setSelected(null)} />
    </Page>
  )
}
