"use client"

import { useRouter } from "next/navigation"

import { DataGrid, gridColumns } from "@/components/shared/data-grid"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { CriticalityBadge, StatusBadge } from "@/components/shared/status-badge"
import { DocNumber, Mono } from "@/components/shared/system-badge"
import { Badge } from "@/components/ui/badge"
import { runsSchema, type RunSummary } from "@/lib/api/analyze"
import { qs } from "@/lib/api/core"
import { useApiQuery } from "@/lib/api/hooks"
import { PROPOSAL_TYPES } from "@/lib/domain"
import { fmtDateTime, fmtDuration, fmtInt, fmtUsd, titleCase } from "@/lib/fmt"

export function runDurationMs(r: Pick<RunSummary, "started_at" | "finished_at">): number | null {
  if (!r.started_at || !r.finished_at) return null
  const a = new Date(r.started_at).getTime()
  const b = new Date(r.finished_at).getTime()
  return Number.isNaN(a) || Number.isNaN(b) ? null : Math.max(0, b - a)
}

const h = gridColumns<RunSummary>()
const columns = h.columns([
  h.accessor((r) => r.id, { id: "id", header: "Run", cell: ({ row }) => <Mono className="font-medium text-primary">{row.original.id}</Mono> }),
  h.accessor((r) => r.started_at ?? "", { id: "started", header: "Started", cell: ({ row }) => fmtDateTime(row.original.started_at) }),
  h.accessor((r) => r.proposal ?? "", { id: "proposal", header: "Proposal", cell: ({ row }) => <Mono>{row.original.proposal || "n/a"}</Mono> }),
  h.accessor((r) => r.type ?? "", {
    id: "type",
    header: "Type",
    cell: ({ row }) => (row.original.type ? (PROPOSAL_TYPES[row.original.type]?.label ?? titleCase(row.original.type)) : "n/a"),
  }),
  h.accessor((r) => r.item ?? "", { id: "item", header: "Item", cell: ({ row }) => <Mono>{row.original.item || "n/a"}</Mono> }),
  h.accessor((r) => r.plants ?? "", { id: "plants", header: "Plants", cell: ({ row }) => row.original.plants || "n/a" }),
  h.accessor((r) => r.criticality ?? "", { id: "criticality", header: "Crit.", cell: ({ row }) => <CriticalityBadge value={row.original.criticality} /> }),
  h.accessor((r) => r.status ?? "", {
    id: "status",
    header: "Status",
    cell: ({ row }) => (
      <span className="inline-flex items-center gap-1.5">
        <StatusBadge status={row.original.status} />
        {row.original.dry_run ? <Badge variant="outline">Dry run</Badge> : null}
        {row.original.compensated ? <Badge variant="outline">Reversed</Badge> : null}
      </span>
    ),
  }),
  h.accessor((r) => r.documents?.length ?? 0, {
    id: "documents",
    header: "Documents",
    cell: ({ row }) => {
      const docs = row.original.documents ?? []
      const first = docs[0]
      if (!first) return <span className="text-muted-foreground">none</span>
      return (
        <span className="inline-flex items-center gap-2">
          <DocNumber system={first.system} type={first.type} number={first.number} />
          {docs.length > 1 ? <span className="text-xs text-muted-foreground">+{docs.length - 1}</span> : null}
        </span>
      )
    },
  }),
  h.accessor((r) => r.value ?? 0, { id: "value", header: "Value", cell: ({ row }) => <span className="tabular-nums">{fmtUsd(row.original.value)}</span> }),
  h.accessor((r) => r.http?.calls ?? 0, {
    id: "calls",
    header: "Calls",
    cell: ({ row }) => {
      const c = row.original.http
      return (
        <span className="tabular-nums">
          {fmtInt(c?.calls ?? 0)}
          {(c?.errors ?? 0) > 0 ? <span className="ml-1 text-red-600 dark:text-red-400">({c?.errors} failed)</span> : null}
        </span>
      )
    },
  }),
  h.accessor((r) => runDurationMs(r) ?? -1, {
    id: "duration",
    header: "Duration",
    cell: ({ row }) => <span className="tabular-nums">{fmtDuration(runDurationMs(row.original))}</span>,
  }),
  h.accessor((r) => r.actor ?? "", { id: "actor", header: "Actor", cell: ({ row }) => row.original.actor || "n/a" }),
])

export function RunsView() {
  const router = useRouter()
  const q = useApiQuery(`/analyze/runs${qs({ limit: 500 })}`, runsSchema, { refetchInterval: 15_000 })
  return (
    <Page
      wide
      title="Runs"
      description="Every execution the agent has made, real and dry run. Open a run to see its steps, the documents it posted, the reconciliation checks and the calls behind it."
    >
      <Query
        q={q}
        isEmpty={(d) => d.runs.length === 0}
        empty={<EmptyPanel title="No runs yet" hint="Runs appear here after the first proposal is executed or dry-run." />}
      >
        {(d) => (
          <DataGrid
            data={d.runs}
            columns={columns}
            getRowId={(r) => r.id}
            urlKey="runs"
            pageSize={20}
            searchPlaceholder="Search by run, proposal, item, document or actor"
            searchText={(r) =>
              `${r.id} ${r.proposal ?? ""} ${r.item ?? ""} ${r.actor ?? ""} ${r.key ?? ""} ${(r.documents ?? []).map((x) => String(x.number ?? "")).join(" ")}`
            }
            facets={[
              { id: "status", label: "Status", value: (r) => r.status, display: titleCase },
              { id: "type", label: "Type", value: (r) => r.type, display: (v) => PROPOSAL_TYPES[v]?.label ?? titleCase(v) },
              { id: "plant", label: "Plant", value: (r) => r.plants },
              { id: "mode", label: "Mode", value: (r) => (r.dry_run ? "dry" : "real"), display: (v) => (v === "dry" ? "Dry run" : "Real run") },
              { id: "actor", label: "Actor", value: (r) => r.actor },
            ]}
            initialSort={[{ id: "started", desc: true }]}
            onRowClick={(r) => router.push(`/analyze/runs/${encodeURIComponent(r.id)}`)}
            emptyMessage="No runs match these filters."
            dense
          />
        )}
      </Query>
    </Page>
  )
}
