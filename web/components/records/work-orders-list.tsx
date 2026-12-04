"use client"

import { useRouter } from "next/navigation"

import { OpenRecord } from "@/components/records/open-record"
import { DataGrid, gridColumns } from "@/components/shared/data-grid"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { CriticalityBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { ReadinessBadge, READINESS_LABEL } from "@/components/workspace/readiness"
import { useApiQuery } from "@/lib/api/hooks"
import { qs } from "@/lib/api/core"
import { plannerSchema, type PlannerWorkOrder } from "@/lib/api/personas"
import { PERSONAS } from "@/lib/domain"
import { fmtDate } from "@/lib/fmt"
import { cn } from "@/lib/utils"

const PLANNER = PERSONAS.find((p) => p.id === "planner")?.person ?? "Dana Whitfield"
const h = gridColumns<PlannerWorkOrder>()

const columns = h.columns([
  h.accessor((r) => r.wonum, { id: "wonum", header: "Work order", cell: ({ row }) => <Mono className="font-medium text-primary">{row.original.wonum}</Mono> }),
  h.accessor((r) => r.description ?? "", { id: "description", header: "Description", cell: ({ row }) => <span className="block max-w-[28rem] truncate">{row.original.description || "n/a"}</span> }),
  h.accessor((r) => r.asset?.tag ?? "", {
    id: "asset",
    header: "Asset",
    cell: ({ row }) => {
      const a = row.original.asset
      return a?.tag ? (
        <span className="inline-flex items-center gap-2">
          <Mono>{a.tag}</Mono>
          <CriticalityBadge value={a.criticality} />
          <span className="text-muted-foreground">{a.description}</span>
        </span>
      ) : (
        "n/a"
      )
    },
  }),
  h.accessor((r) => r.crew ?? "", { id: "crew", header: "Crew", cell: ({ row }) => row.original.crew || "n/a" }),
  h.accessor((r) => r.due_date ?? "", { id: "due", header: "Due", cell: ({ row }) => (row.original.due_date ? fmtDate(row.original.due_date) : "n/a") }),
  h.accessor((r) => r.days_to_due ?? 9999, {
    id: "days",
    header: "Days to due",
    cell: ({ row }) => {
      const d = row.original.days_to_due
      return d === null || d === undefined ? "n/a" : <span className={cn("tabular-nums", d <= 2 && "font-medium text-red-600 dark:text-red-400")}>{d}</span>
    },
  }),
  h.accessor((r) => r.readiness, { id: "readiness", header: "Material readiness", cell: ({ row }) => <ReadinessBadge value={row.original.readiness} /> }),
  h.accessor((r) => r.parts?.length ?? 0, { id: "parts", header: "Parts", cell: ({ row }) => <span className="tabular-nums">{row.original.parts?.length ?? 0}</span> }),
])

export function WorkOrdersList() {
  const router = useRouter()
  const q = useApiQuery(`/personas/planner${qs({ person: PLANNER, days: 90 })}`, plannerSchema, { refetchInterval: 15_000 })
  return (
    <Page
      title="Work orders"
      description="Maintenance work orders in the next 90 days at the planner's plant, from the planner workspace. Open any other work order by its number."
      actions={<OpenRecord basePath="/records/work-orders" placeholder="WO-20418" label="Open work order by number" />}
    >
      <Query
        q={q}
        isEmpty={(d) => d.work_orders.length === 0}
        empty={<EmptyPanel title="No work orders in the next 90 days" hint="The planner workspace returned no active work orders for this window." />}
      >
        {(d) => (
          <DataGrid
            data={d.work_orders}
            columns={columns}
            getRowId={(r) => r.wonum}
            urlKey="wo"
            searchPlaceholder="Search work orders"
            searchText={(r) => `${r.wonum} ${r.description ?? ""} ${r.asset?.tag ?? ""} ${r.asset?.description ?? ""} ${r.crew ?? ""}`}
            facets={[
              { id: "readiness", label: "Readiness", value: (r) => r.readiness, display: (v) => READINESS_LABEL[v] ?? v },
              { id: "crew", label: "Crew", value: (r) => r.crew },
              { id: "criticality", label: "Criticality", value: (r) => r.asset?.criticality },
            ]}
            initialSort={[{ id: "due", desc: false }]}
            onRowClick={(r) => router.push(`/records/work-orders/${encodeURIComponent(r.wonum)}`)}
            emptyMessage="No work orders match these filters."
          />
        )}
      </Query>
    </Page>
  )
}
