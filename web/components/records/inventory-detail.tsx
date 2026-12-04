"use client"

import { Abbr } from "@/components/shared/abbr"
import { Badge } from "@/components/ui/badge"
import { MxStatus, useRouteId } from "@/components/records/bits"
import { defineTable, fmtQty, RecLink, RecordPage, type RecordNotice, type RecordSpec } from "@/components/records/record-view"
import { Mono } from "@/components/shared/system-badge"
import { useApiQuery } from "@/lib/api/hooks"
import { eamPath, inventoryRecordSchema, type InventoryRecord } from "@/lib/api/records"
import { fmtDate, fmtUsd } from "@/lib/fmt"
import { cn } from "@/lib/utils"

type Room = NonNullable<InventoryRecord["storerooms"]>[number]
type BinRow = { site: string; storeroom: string; binnum: string; lotnum: string; condition: string; curbal: number | null }
type Related = { item: string; relation: string }

function build(r: InventoryRecord): RecordSpec {
  const rooms = r.storerooms ?? []
  const bins: BinRow[] = rooms.flatMap((room) =>
    (room.bins ?? []).map((b) => ({
      site: room.site ?? "",
      storeroom: room.storeroom ?? "",
      binnum: b.binnum ?? "",
      lotnum: b.lotnum ?? "",
      condition: b.condition ?? "",
      curbal: b.curbal ?? null,
    }))
  )
  const survivorOf = r.survivor_of ?? []
  const dup = r.duplicate
  const related: Related[] = [
    ...(dup?.of ? [{ item: dup.of, relation: dup.state === "merged" ? "Survivor this item was merged into" : "Survivor this item is proposed to merge into" }] : []),
    ...survivorOf.map((i) => ({ item: i, relation: "Retired duplicate that merges into this item" })),
  ]
  const notices: RecordNotice[] = []
  if (dup?.of) {
    notices.push({
      tone: "warning",
      title: "Duplicate material",
      body: (
        <>
          This item is {dup.state === "merged" ? "merged into" : "proposed to merge into"} <RecLink href={`/records/inventory/${encodeURIComponent(dup.of)}`}>{dup.of}</RecLink>
          {dup.proposal ? (
            <>
              , proposal <RecLink href={`/proposals/${dup.proposal}`}>{dup.proposal}</RecLink>
              {dup.proposal_status ? ` (${dup.proposal_status})` : ""}
            </>
          ) : null}
          .
        </>
      ),
    })
  }
  if (survivorOf.length) {
    notices.push({
      title: "Survivor of a merge",
      body: (
        <>
          Duplicates {survivorOf.map((i, k) => (
            <span key={i}>
              {k > 0 ? ", " : ""}
              <RecLink href={`/records/inventory/${encodeURIComponent(i)}`}>{i}</RecLink>
            </span>
          ))}{" "}
          merge into this item.
        </>
      ),
    })
  }

  return {
    kind: "Inventory item",
    title: r.itemnum,
    subtitle: r.description,
    status: (
      <span className="inline-flex items-center gap-2">
        <MxStatus code={r.status} label={r.status_label} />
        {dup?.of ? <Badge variant="destructive">Duplicate</Badge> : null}
      </span>
    ),
    crumbs: [{ label: "Inventory", href: "/records/inventory" }, { label: r.itemnum }],
    header: [
      { label: <Abbr term="MPN">Manufacturer part number</Abbr>, value: r.mpn ? <Mono>{r.mpn}</Mono> : null },
      { label: "Manufacturer", value: r.manufacturer },
      { label: "Unit of issue", value: r.uom },
      { label: "Commodity", value: r.commodity ? `${r.commodity}${r.commodity_group ? ` (${r.commodity_group})` : ""}` : null },
      { label: "On hand", value: <span className="text-lg font-semibold tabular-nums">{fmtQty(r.totals?.curbal)}</span> },
      { label: "Reserved", value: <span className="text-lg font-semibold tabular-nums">{fmtQty(r.totals?.reserved)}</span> },
      {
        label: "Available",
        value: <span className={cn("text-lg font-semibold tabular-nums", (r.totals?.available ?? 0) < 0 && "text-red-600 dark:text-red-400")}>{fmtQty(r.totals?.available)}</span>,
      },
      { label: "Stock value", value: <span className="text-lg font-semibold tabular-nums">{fmtUsd(r.totals?.value, true)}</span> },
    ],
    notices,
    tabs: [
      {
        id: "balances",
        label: "Balances",
        count: rooms.length,
        sections: [
          {
            type: "table",
            note: (
              <>
                One row per storeroom. A Maximo storeroom corresponds to a SAP <Abbr term="LGORT">storage location</Abbr> inside a <Abbr term="WERKS">plant</Abbr>.
              </>
            ),
            table: defineTable<Room>({
              rows: rooms,
              empty: "No inventory record in any storeroom.",
              rowKey: (x, i) => `${x.site}-${x.storeroom}-${i}`,
              columns: [
                { id: "site", header: "Site", cell: (x) => x.site ?? "n/a" },
                { id: "storeroom", header: "Storeroom", cell: (x) => <Mono>{x.storeroom ?? "n/a"}</Mono> },
                { id: "status", header: "Status", cell: (x) => (x.status ? <MxStatus code={x.status} /> : "n/a") },
                { id: "abc", header: "ABC", cell: (x) => x.abc ?? "n/a" },
                { id: "curbal", header: "On hand", align: "right", cell: (x) => fmtQty(x.curbal) },
                { id: "reserved", header: "Reserved", align: "right", cell: (x) => fmtQty(x.reserved) },
                {
                  id: "available",
                  header: "Available",
                  align: "right",
                  cell: (x) => <span className={cn((x.available ?? 0) < 0 && "font-medium text-red-600 dark:text-red-400")}>{fmtQty(x.available)}</span>,
                },
                { id: "transit", header: "In transit", align: "right", cell: (x) => fmtQty(x.in_transit) },
                { id: "min", header: "Min", align: "right", cell: (x) => fmtQty(x.min) },
                { id: "max", header: "Max", align: "right", cell: (x) => fmtQty(x.max) },
                { id: "safety", header: "Safety", align: "right", cell: (x) => fmtQty(x.safety) },
                { id: "lead", header: "Lead (d)", align: "right", cell: (x) => (x.lead_days === null || x.lead_days === undefined ? "n/a" : String(x.lead_days)) },
                { id: "cost", header: "Avg cost", align: "right", cell: (x) => fmtUsd(x.avg_cost, true) },
                { id: "value", header: "Value", align: "right", cell: (x) => fmtUsd(x.value, true) },
                { id: "issue", header: "Last issue", cell: (x) => (x.last_issue ? fmtDate(x.last_issue) : "n/a") },
              ],
            }),
          },
        ],
      },
      {
        id: "bins",
        label: "Bins",
        count: bins.length,
        sections: [
          {
            type: "table",
            table: defineTable<BinRow>({
              rows: bins,
              empty: "No bin balances recorded.",
              rowKey: (b, i) => `${b.storeroom}-${b.binnum}-${i}`,
              columns: [
                { id: "site", header: "Site", cell: (b) => b.site || "n/a" },
                { id: "storeroom", header: "Storeroom", cell: (b) => <Mono>{b.storeroom}</Mono> },
                { id: "bin", header: "Bin", cell: (b) => <Mono>{b.binnum || "n/a"}</Mono> },
                { id: "lot", header: "Lot", cell: (b) => b.lotnum || "n/a" },
                { id: "condition", header: "Condition", cell: (b) => b.condition || "n/a" },
                { id: "balance", header: "Balance", align: "right", cell: (b) => fmtQty(b.curbal) },
              ],
            }),
          },
        ],
      },
      ...(related.length
        ? [
            {
              id: "merges",
              label: "Merges",
              count: related.length,
              sections: [
                {
                  type: "table" as const,
                  table: defineTable<Related>({
                    rows: related,
                    empty: "No related items.",
                    rowKey: (x, i) => `${x.item}-${i}`,
                    columns: [
                      { id: "item", header: "Item", cell: (x) => <RecLink href={`/records/inventory/${encodeURIComponent(x.item)}`}>{x.item}</RecLink> },
                      { id: "relation", header: "Relation", cell: (x) => x.relation },
                      { id: "kind", header: "Type", cell: () => <Abbr term="309">Merge posting</Abbr> },
                    ],
                  }),
                },
              ],
            },
          ]
        : []),
    ],
  }
}

export function InventoryDetail() {
  const item = useRouteId()
  const q = useApiQuery(eamPath("inventory", item), inventoryRecordSchema)
  return <RecordPage q={q} kind="inventory" id={item} listHref="/records/inventory" listLabel="Inventory" build={build} />
}
