"use client"

import { useRouter } from "next/navigation"

import { StockBadge } from "@/components/records/bits"
import { OpenRecord } from "@/components/records/open-record"
import { DataGrid, gridColumns } from "@/components/shared/data-grid"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { CriticalityBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { Badge } from "@/components/ui/badge"
import { useApiQuery } from "@/lib/api/hooks"
import { overviewSchema, stockRank, worstStockStatus } from "@/lib/api/records"
import { fmtInt, fmtUsd, titleCase } from "@/lib/fmt"
import { cn } from "@/lib/utils"

type Row = {
  itemnum: string
  description: string
  criticality: string
  unitCost: number | null
  onHand: number
  reserved: number
  available: number
  inTransit: number
  storerooms: number
  status: string
  flags: string[]
}

const LEVEL_LABEL: Record<string, string> = { short: "Short", low: "Low", eo: "E&O", excess: "Excess", ok: "OK" }

const h = gridColumns<Row>()

const columns = h.columns([
  h.accessor((r) => r.itemnum, { id: "item", header: "Item", cell: ({ row }) => <Mono className="font-medium text-primary">{row.original.itemnum}</Mono> }),
  h.accessor((r) => r.description, { id: "description", header: "Description", cell: ({ row }) => <span className="block max-w-[26rem] truncate">{row.original.description || "n/a"}</span> }),
  h.accessor((r) => r.criticality, { id: "criticality", header: "Crit.", cell: ({ row }) => (row.original.criticality ? <CriticalityBadge value={row.original.criticality} /> : "n/a") }),
  h.accessor((r) => r.onHand, { id: "onhand", header: "On hand", cell: ({ row }) => <span className="tabular-nums">{fmtInt(row.original.onHand)}</span> }),
  h.accessor((r) => r.reserved, { id: "reserved", header: "Reserved", cell: ({ row }) => <span className="tabular-nums">{fmtInt(row.original.reserved)}</span> }),
  h.accessor((r) => r.available, {
    id: "available",
    header: "Available",
    cell: ({ row }) => <span className={cn("tabular-nums", row.original.available < 0 && "font-medium text-red-600 dark:text-red-400")}>{fmtInt(row.original.available)}</span>,
  }),
  h.accessor((r) => r.inTransit, { id: "transit", header: "In transit", cell: ({ row }) => <span className="tabular-nums">{fmtInt(row.original.inTransit)}</span> }),
  h.accessor((r) => r.storerooms, { id: "storerooms", header: "Storerooms", cell: ({ row }) => <span className="tabular-nums">{row.original.storerooms}</span> }),
  h.accessor((r) => (r.unitCost ?? 0) * r.onHand, {
    id: "value",
    header: "Stock value",
    cell: ({ row }) => <span className="tabular-nums">{row.original.unitCost === null ? "n/a" : fmtUsd(row.original.unitCost * row.original.onHand)}</span>,
  }),
  h.accessor((r) => stockRank(r.status), { id: "status", header: "Level", cell: ({ row }) => <StockBadge value={row.original.status} /> }),
  h.display({
    id: "flags",
    header: "Flags",
    cell: ({ row }) => (
      <span className="inline-flex flex-wrap gap-1">
        {row.original.flags.map((f) => (
          <Badge key={f} variant="outline">
            {titleCase(f.toLowerCase())}
          </Badge>
        ))}
      </span>
    ),
  }),
])

export function InventoryList() {
  const router = useRouter()
  const q = useApiQuery("/overview", overviewSchema, { refetchInterval: 20_000 })
  return (
    <Page
      title="Inventory"
      description="Every stocked item with its balance across storerooms, from the live Maximo read. Open an item for balances by storeroom and bin, status and merge history."
      actions={<OpenRecord basePath="/records/inventory" placeholder="SEAL-3300" label="Open inventory item by number" />}
    >
      <Query
        q={q}
        isEmpty={(d) => d.rows.length === 0}
        empty={<EmptyPanel title="No inventory items" hint="The overview returned no stocked items." />}
      >
        {(d) => {
          const rows: Row[] = d.rows.map((r) => {
            const cells = Object.values(r.cells)
            const sum = (k: "curbal" | "reserved" | "available" | "in_transit") => cells.reduce((a, c) => a + (c[k] ?? 0), 0)
            return {
              itemnum: r.itemnum,
              description: r.description ?? "",
              criticality: r.criticality ?? "",
              unitCost: r.unit_cost ?? null,
              onHand: sum("curbal"),
              reserved: sum("reserved"),
              available: sum("available"),
              inTransit: sum("in_transit"),
              storerooms: cells.length,
              status: worstStockStatus(cells.map((c) => c.status)),
              flags: r.flags ?? [],
            }
          })
          return (
            <DataGrid
              data={rows}
              columns={columns}
              getRowId={(r) => r.itemnum}
              urlKey="inv"
              searchPlaceholder="Search items"
              searchText={(r) => `${r.itemnum} ${r.description} ${r.flags.join(" ")}`}
              facets={[
                { id: "level", label: "Level", value: (r) => r.status, display: (v) => LEVEL_LABEL[v] ?? v },
                { id: "criticality", label: "Criticality", value: (r) => r.criticality },
                { id: "flag", label: "Flag", value: (r) => r.flags[0], display: (v) => titleCase(v.toLowerCase()) },
              ]}
              initialSort={[{ id: "status", desc: false }]}
              onRowClick={(r) => router.push(`/records/inventory/${encodeURIComponent(r.itemnum)}`)}
              pageSize={25}
            />
          )
        }}
      </Query>
    </Page>
  )
}
