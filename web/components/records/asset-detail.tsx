"use client"

import { MxStatus, useRouteId } from "@/components/records/bits"
import { defineTable, fmtQty, RecLink, RecordPage, type RecordSpec } from "@/components/records/record-view"
import { CriticalityBadge } from "@/components/shared/status-badge"
import { useApiQuery } from "@/lib/api/hooks"
import { assetRecordSchema, eamPath, type AssetRecord } from "@/lib/api/records"
import { fmtDate } from "@/lib/fmt"
import { cn } from "@/lib/utils"

type Wo = NonNullable<AssetRecord["work_orders"]>[number]
type Part = NonNullable<AssetRecord["spare_parts"]>[number]

function build(r: AssetRecord): RecordSpec {
  const wos = r.work_orders ?? []
  const parts = r.spare_parts ?? []
  const atRisk = parts.filter((p) => (p.available_site ?? 0) < (p.qty_required ?? 0)).length

  return {
    kind: "Asset",
    title: r.num,
    subtitle: r.description,
    status: <CriticalityBadge value={r.criticality} />,
    crumbs: [{ label: "Assets", href: "/records/assets" }, { label: r.num }],
    header: [
      { label: "Description", value: r.description, wide: true },
      { label: "Unit", value: r.unit },
      { label: "Site", value: r.site },
      { label: "Criticality", value: r.criticality ? `Class ${r.criticality}` : null },
      { label: "Work orders", value: <span className="text-lg font-semibold tabular-nums">{wos.length}</span> },
      { label: "Spare parts", value: <span className="text-lg font-semibold tabular-nums">{parts.length}</span> },
      { label: "Parts short at site", value: <span className={cn("text-lg font-semibold tabular-nums", atRisk > 0 && "text-red-600 dark:text-red-400")}>{atRisk}</span> },
    ],
    tabs: [
      {
        id: "work-orders",
        label: "Work orders",
        count: wos.length,
        sections: [
          {
            type: "table",
            table: defineTable<Wo>({
              rows: wos,
              empty: "No work orders are recorded for this asset.",
              rowKey: (w) => `${w.wonum}-${w.site ?? ""}`,
              columns: [
                { id: "wo", header: "Work order", cell: (w) => <RecLink href={`/records/work-orders/${encodeURIComponent(w.wonum)}`}>{w.wonum}</RecLink> },
                { id: "description", header: "Description", className: "whitespace-normal", cell: (w) => w.description || "n/a" },
                { id: "status", header: "Status", cell: (w) => <MxStatus code={w.status} /> },
                { id: "priority", header: "Priority", cell: (w) => (w.priority === null || w.priority === undefined ? "n/a" : String(w.priority)) },
                { id: "site", header: "Site", cell: (w) => w.site ?? "n/a" },
                { id: "due", header: "Target completion", cell: (w) => (w.target_completion ? fmtDate(w.target_completion) : "n/a") },
              ],
            }),
          },
        ],
      },
      {
        id: "spares",
        label: "Spare parts",
        count: parts.length,
        sections: [
          {
            type: "table",
            note: r.spare_parts_basis ?? "Items reserved or requested on this asset's work orders.",
            table: defineTable<Part>({
              rows: parts,
              empty: "No spare parts are reserved on this asset's work orders.",
              rowKey: (p) => p.item,
              columns: [
                { id: "item", header: "Item", cell: (p) => <RecLink href={`/records/inventory/${encodeURIComponent(p.item)}`}>{p.item}</RecLink> },
                { id: "description", header: "Description", className: "whitespace-normal", cell: (p) => p.description || "n/a" },
                { id: "status", header: "Item status", cell: (p) => (p.item_status ? <MxStatus code={p.item_status} /> : "n/a") },
                { id: "abc", header: "ABC", cell: (p) => p.abc ?? "n/a" },
                {
                  id: "wos",
                  header: "Work orders",
                  cell: (p) => (
                    <span className="inline-flex flex-wrap gap-x-2">
                      {(p.work_orders ?? []).map((w) => (
                        <RecLink key={w} href={`/records/work-orders/${encodeURIComponent(w)}`}>
                          {w}
                        </RecLink>
                      ))}
                    </span>
                  ),
                },
                { id: "required", header: "Required", align: "right", cell: (p) => fmtQty(p.qty_required) },
                { id: "onhand", header: "On hand (site)", align: "right", cell: (p) => fmtQty(p.on_hand_site) },
                {
                  id: "avail-site",
                  header: "Available (site)",
                  align: "right",
                  cell: (p) => <span className={cn((p.available_site ?? 0) < (p.qty_required ?? 0) && "font-medium text-red-600 dark:text-red-400")}>{fmtQty(p.available_site)}</span>,
                },
                { id: "avail-net", header: "Available (network)", align: "right", cell: (p) => fmtQty(p.available_network) },
              ],
            }),
          },
        ],
      },
    ],
  }
}

export function AssetDetail() {
  const tag = useRouteId()
  const q = useApiQuery(eamPath("asset", tag), assetRecordSchema)
  return <RecordPage q={q} kind="asset" id={tag} listHref="/records/assets" listLabel="Assets" build={build} />
}
