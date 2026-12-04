"use client"

import { Badge } from "@/components/ui/badge"
import { CoverageBadge, MxStatus, proposalTypeLabel, useRouteId } from "@/components/records/bits"
import { defineTable, fmtQty, RecLink, RecordPage, type RecordSpec } from "@/components/records/record-view"
import { CriticalityBadge, StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { useApiQuery } from "@/lib/api/hooks"
import { eamPath, workOrderRecordSchema, type WorkOrderRecord } from "@/lib/api/records"
import { fmtDate, fmtDateTime } from "@/lib/fmt"
import { cn } from "@/lib/utils"

type Material = NonNullable<WorkOrderRecord["materials"]>[number]
type Step = NonNullable<WorkOrderRecord["status_history"]>[number]
type Prop = NonNullable<WorkOrderRecord["proposals"]>[number]

function build(r: WorkOrderRecord): RecordSpec {
  const materials = r.materials ?? []
  const history = r.status_history ?? []
  const proposals = r.proposals ?? []
  const derived = history.some((h) => h.source === "derived")
  const short = materials.filter((m) => m.coverage === "short").length

  return {
    kind: "Work order",
    title: r.wonum,
    subtitle: r.description,
    status: <MxStatus code={r.status} label={r.status_label} />,
    crumbs: [{ label: "Work orders", href: "/records/work-orders" }, { label: r.wonum }],
    header: [
      {
        label: "Asset",
        value: r.asset?.num ? (
          <span className="inline-flex flex-wrap items-center gap-2">
            <RecLink href={`/records/assets/${encodeURIComponent(r.asset.num)}`}>{r.asset.num}</RecLink>
            <CriticalityBadge value={r.asset.criticality} />
            <span className="text-muted-foreground">{r.asset.description}</span>
          </span>
        ) : null,
        wide: true,
      },
      { label: "Site", value: r.site },
      { label: "Organization", value: r.org },
      { label: "Priority", value: r.priority !== null && r.priority !== undefined ? <Mono>{String(r.priority)}</Mono> : null },
      { label: "Work type", value: r.worktype },
      { label: "Target completion", value: r.target_completion ? fmtDate(r.target_completion) : null },
      { label: "Scheduled start", value: r.scheduled_start ? fmtDate(r.scheduled_start) : null },
      {
        label: "Reserved materials",
        value: materials.length ? `${materials.length} lines, ${short} short` : "None",
      },
    ],
    notices:
      short > 0
        ? [
            {
              tone: "warning",
              title: `${short} material ${short === 1 ? "line is" : "lines are"} short`,
              body: "Available stock at the storeroom is below the reservations. See the agent proposals tab for the moves that cover it.",
            },
          ]
        : [],
    tabs: [
      {
        id: "materials",
        label: "Materials",
        count: materials.length,
        sections: [
          {
            type: "table",
            note: "Planned materials of this work order with the live balance at the storeroom that supplies them.",
            table: defineTable<Material>({
              rows: materials,
              empty: "This work order reserves no materials.",
              rowKey: (m, i) => `${m.item}-${m.storeroom}-${i}`,
              columns: [
                { id: "item", header: "Item", cell: (m) => <RecLink href={`/records/inventory/${encodeURIComponent(m.item)}`}>{m.item}</RecLink> },
                { id: "description", header: "Description", cell: (m) => m.description || <span className="text-muted-foreground">n/a</span> },
                { id: "site", header: "Site", cell: (m) => m.site ?? "n/a" },
                { id: "storeroom", header: "Storeroom", cell: (m) => <Mono>{m.storeroom ?? "n/a"}</Mono> },
                { id: "needed", header: "Needed by", cell: (m) => (m.required_date ? fmtDate(m.required_date) : "n/a") },
                { id: "required", header: "Required", align: "right", cell: (m) => fmtQty(m.qty_required) },
                { id: "onhand", header: "On hand", align: "right", cell: (m) => fmtQty(m.on_hand) },
                { id: "reserved", header: "Reserved", align: "right", cell: (m) => fmtQty(m.reserved) },
                {
                  id: "available",
                  header: "Available",
                  align: "right",
                  cell: (m) => <span className={cn((m.available ?? 0) < 0 && "font-medium text-red-600 dark:text-red-400")}>{fmtQty(m.available)}</span>,
                },
                { id: "transit", header: "In transit", align: "right", cell: (m) => fmtQty(m.in_transit) },
                { id: "coverage", header: "Coverage", cell: (m) => <CoverageBadge value={m.coverage} /> },
                {
                  id: "shortfall",
                  header: "Shortfall",
                  align: "right",
                  cell: (m) => ((m.shortfall ?? 0) > 0 ? <span className="font-medium text-red-600 dark:text-red-400">{fmtQty(m.shortfall)}</span> : "0"),
                },
              ],
            }),
          },
        ],
      },
      {
        id: "history",
        label: "Status history",
        count: history.length,
        sections: [
          ...(derived
            ? [
                {
                  type: "notice" as const,
                  notice: {
                    title: "Derived history",
                    body: "Maximo returned only the current status for this work order, so the steps before it are derived from the standard lifecycle. Dates and users are not known for derived steps.",
                  },
                },
              ]
            : []),
          {
            type: "table",
            table: defineTable<Step>({
              rows: history,
              empty: "No status history.",
              rowKey: (h, i) => `${h.status}-${i}`,
              columns: [
                { id: "status", header: "Status", cell: (h) => <MxStatus code={h.status} label={h.label} /> },
                { id: "date", header: "Date", cell: (h) => (h.date ? fmtDateTime(h.date) : <span className="text-muted-foreground">n/a</span>) },
                { id: "by", header: "Changed by", cell: (h) => h.by || <span className="text-muted-foreground">n/a</span> },
                {
                  id: "source",
                  header: "Source",
                  cell: (h) => <Badge variant={h.source === "derived" ? "outline" : "secondary"}>{h.source === "derived" ? "Derived" : "Recorded"}</Badge>,
                },
                { id: "current", header: "", cell: (h) => (h.current ? <Badge variant="secondary">Current</Badge> : null) },
              ],
            }),
          },
        ],
      },
      {
        id: "proposals",
        label: "Agent proposals",
        count: proposals.length,
        sections: [
          {
            type: "table",
            note: "Proposals whose evidence or risk refers to this work order.",
            table: defineTable<Prop>({
              rows: proposals,
              empty: "The agent has no proposal that refers to this work order.",
              rowKey: (p) => p.id,
              columns: [
                { id: "id", header: "Proposal", cell: (p) => <RecLink href={`/proposals/${p.id}`}>{p.id}</RecLink> },
                { id: "type", header: "Type", cell: (p) => proposalTypeLabel(p.type) },
                { id: "item", header: "Item", cell: (p) => (p.item ? <RecLink href={`/records/inventory/${encodeURIComponent(p.item)}`}>{p.item}</RecLink> : "n/a") },
                { id: "status", header: "Status", cell: (p) => <StatusBadge status={p.status} /> },
                { id: "summary", header: "Summary", className: "whitespace-normal", cell: (p) => p.summary || "n/a" },
              ],
            }),
          },
        ],
      },
    ],
  }
}

export function WorkOrderDetail() {
  const wonum = useRouteId()
  const q = useApiQuery(eamPath("workorder", wonum), workOrderRecordSchema)
  return <RecordPage q={q} kind="workorder" id={wonum} listHref="/records/work-orders" listLabel="Work orders" build={build} />
}
