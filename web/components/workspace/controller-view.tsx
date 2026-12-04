"use client"

import * as React from "react"
import Link from "next/link"

import { Abbr } from "@/components/shared/abbr"
import { RecLink } from "@/components/records/record-view"
import { DataGrid, gridColumns } from "@/components/shared/data-grid"
import { EmptyPanel, Query } from "@/components/shared/states"
import { DocNumber, Mono } from "@/components/shared/system-badge"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Panel, PersonaPage, personOf, Stat, StatGrid } from "@/components/workspace/parts"
import { qs } from "@/lib/api/core"
import { useApiQuery } from "@/lib/api/hooks"
import { controllerSchema, PERIOD_OPTIONS, type ControllerMove, type ControllerView as Controller } from "@/lib/api/personas"
import { fmtDate, fmtInt, fmtUsd } from "@/lib/fmt"
import { toAppHref } from "@/lib/links"
import { cn } from "@/lib/utils"

const h = gridColumns<ControllerMove>()

function diffClass(n: number | null | undefined) {
  if (!n) return "text-muted-foreground"
  return n > 0 ? "font-medium text-amber-600 dark:text-amber-400" : "font-medium text-emerald-600 dark:text-emerald-400"
}

const columns = h.columns([
  h.accessor((r) => r.proposal, { id: "proposal", header: "Proposal", cell: ({ row }) => <span onClick={(e) => e.stopPropagation()}><RecLink href={`/proposals/${row.original.proposal}`}>{row.original.proposal}</RecLink></span> }),
  h.accessor((r) => r.kind_text ?? "", { id: "kind", header: "Move", cell: ({ row }) => <span className="text-sm">{row.original.kind_text ?? "n/a"}</span> }),
  h.accessor((r) => r.item, {
    id: "item",
    header: "Item",
    cell: ({ row }) => (
      <div className="min-w-0">
        <Mono className="font-medium">{row.original.item}</Mono>
        <div className="max-w-[16rem] truncate text-xs text-muted-foreground">{row.original.description}</div>
      </div>
    ),
  }),
  h.accessor((r) => r.qty ?? 0, { id: "qty", header: "Qty", cell: ({ row }) => <span className="tabular-nums">{row.original.qty ?? "n/a"}</span> }),
  h.display({
    id: "route",
    header: "From / to",
    cell: ({ row }) => (
      <span className="text-sm">
        {row.original.from_place ?? "n/a"} <span className="text-muted-foreground">to</span> {row.original.to_place ?? "n/a"}
      </span>
    ),
  }),
  h.accessor((r) => r.executed_on ?? "", {
    id: "executed",
    header: "Executed",
    cell: ({ row }) => (
      <span className="whitespace-nowrap text-sm">
        {row.original.executed_on ? fmtDate(row.original.executed_on) : "n/a"}
        {row.original.executed_by ? <span className="block text-xs text-muted-foreground">{row.original.executed_by}</span> : null}
      </span>
    ),
  }),
  h.accessor((r) => r.valuation.unit_price_from ?? 0, {
    id: "price-from",
    header: "Unit price out",
    cell: ({ row }) => <span className="tabular-nums" title={row.original.valuation.source ?? undefined}>{row.original.valuation.unit_price_from === null || row.original.valuation.unit_price_from === undefined ? "n/a" : fmtUsd(row.original.valuation.unit_price_from, true)}</span>,
  }),
  h.accessor((r) => r.valuation.unit_price_to ?? 0, {
    id: "price-to",
    header: "Unit price in",
    cell: ({ row }) => <span className="tabular-nums" title={row.original.valuation.source ?? undefined}>{row.original.valuation.unit_price_to === null || row.original.valuation.unit_price_to === undefined ? "n/a" : fmtUsd(row.original.valuation.unit_price_to, true)}</span>,
  }),
  h.accessor((r) => r.valuation.value_out ?? 0, { id: "value-out", header: "Value out", cell: ({ row }) => <span className="tabular-nums">{fmtUsd(row.original.valuation.value_out, true)}</span> }),
  h.accessor((r) => r.valuation.value_in ?? 0, { id: "value-in", header: "Value in", cell: ({ row }) => <span className="tabular-nums">{fmtUsd(row.original.valuation.value_in, true)}</span> }),
  h.accessor((r) => r.valuation.price_difference ?? 0, {
    id: "diff",
    header: "Price difference",
    cell: ({ row }) => <span className={cn("tabular-nums", diffClass(row.original.valuation.price_difference))}>{fmtUsd(row.original.valuation.price_difference, true)}</span>,
  }),
  h.accessor((r) => (r.counted ? (r.counted_value ?? 0) : -1), {
    id: "counted",
    header: "Counted",
    cell: ({ row }) => (row.original.counted ? <span className="tabular-nums">{fmtUsd(row.original.counted_value)}</span> : <span className="text-muted-foreground">Not counted</span>),
  }),
  h.display({
    id: "docs",
    header: "Documents",
    cell: ({ row }) => (
      <div className="flex flex-col gap-1">
        {[...(row.original.sap_docs ?? []).map((d) => ({ ...d, system: d.system ?? "SAP" })), ...(row.original.maximo_docs ?? []).map((d) => ({ ...d, system: d.system ?? "MAXIMO" }))].map((d, i) => (
          <DocNumber key={`${d.type}-${d.number}-${i}`} system={d.system} type={d.type} number={d.number === null || d.number === undefined ? null : String(d.number)} />
        ))}
      </div>
    ),
  }),
  h.display({
    id: "links",
    header: "Open",
    cell: ({ row }) => {
      const l = row.original.links
      return (
        <span className="flex gap-3 text-sm" onClick={(e) => e.stopPropagation()}>
          <Link href={toAppHref(l?.proposal ?? `/proposals/${row.original.proposal}`)} className="text-primary underline-offset-4 hover:underline">
            Proposal
          </Link>
          <Link href={toAppHref(l?.audit ?? `/audit?proposal=${row.original.proposal}`)} className="text-primary underline-offset-4 hover:underline">
            Audit
          </Link>
        </span>
      )
    },
    enableHiding: false,
  }),
])

function ControllerBody({ d }: { d: Controller }) {
  const k = d.kpis
  const sources = [...new Set(d.moves.map((m) => m.valuation.source).filter((s): s is string => !!s))]
  return (
    <>
      <StatGrid className="xl:grid-cols-5">
        <Stat label="Value released" value={fmtUsd(k.released.value ?? 0)} tone="success" hint={`${k.released.count ?? 0} outcomes: excess stock used, duplicates consolidated`} />
        <Stat label="Value avoided" value={fmtUsd(k.avoided.value ?? 0)} tone="success" hint={`${k.avoided.count ?? 0} outcomes: purchases avoided, stockouts prevented`} />
        <Stat label="Moves" value={fmtInt(k.moves)} hint="Executed in the period" />
        <Stat label="Value moved" value={fmtUsd(k.value_moved ?? 0)} hint="Counted moves, at the sending price" />
        <Stat label="Price difference" value={fmtUsd(k.price_difference, true)} tone={k.price_difference ? "warning" : undefined} hint="Receiving price minus sending price" />
      </StatGrid>

      <Panel title="Categories" description="A move counts once its status is executed and its reconciliation passed.">
        <div className="overflow-hidden rounded-lg border">
          <Table>
            <TableHeader className="bg-muted/50">
              <TableRow>
                {["Category", "Group", "Executed", "Executed value", "Recommended", "Recommended value"].map((c, i) => (
                  <TableHead key={c} className={cn("text-xs font-medium uppercase tracking-wide text-muted-foreground", i >= 2 && "text-right")}>
                    {c}
                  </TableHead>
                ))}
              </TableRow>
            </TableHeader>
            <TableBody>
              {d.categories.map((c) => (
                <TableRow key={c.key}>
                  <TableCell>
                    <div className="font-medium">{c.label}</div>
                    {c.definition ? <div className="max-w-xl text-xs text-muted-foreground">{c.definition}</div> : null}
                  </TableCell>
                  <TableCell>{c.group === "released" ? "Released" : c.group === "avoided" ? "Avoided" : "n/a"}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmtInt(c.executed?.count ?? 0)}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmtUsd(c.executed?.value ?? 0)}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmtInt(c.recommended?.count ?? 0)}</TableCell>
                  <TableCell className="text-right tabular-nums">{fmtUsd(c.recommended?.value ?? 0)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      </Panel>

      <Panel
        title="Valuation impact per move"
        description={
          <>
            Quantity times price at the sending and receiving plant, with the SAP material documents (<Abbr term="641">641</Abbr>, <Abbr term="101">101</Abbr>, <Abbr term="311">311</Abbr>,{" "}
            <Abbr term="309">309</Abbr>) and Maximo records each move posted.
          </>
        }
      >
        {d.moves.length ? (
          <>
            <DataGrid
              data={d.moves}
              columns={columns}
              getRowId={(r) => r.proposal}
              urlKey="mv"
              searchPlaceholder="Search moves"
              searchText={(r) => `${r.proposal} ${r.item} ${r.description ?? ""} ${r.from_place ?? ""} ${r.to_place ?? ""}`}
              facets={[
                { id: "move", label: "Move", value: (r) => r.kind_text },
                { id: "category", label: "Category", value: (r) => r.category_label },
              ]}
              initialSort={[{ id: "executed", desc: true }]}
              pageSize={10}
            />
            {sources.length ? <p className="text-xs text-muted-foreground">Price basis: {sources.join("; ")}.</p> : null}
          </>
        ) : (
          <EmptyPanel title="No executed moves in this period" hint="Choose a longer period, or execute an approved transfer first." />
        )}
      </Panel>
    </>
  )
}

export function ControllerView() {
  const [period, setPeriod] = React.useState("mtd")
  const q = useApiQuery(`/personas/controller${qs({ person: personOf("controller"), period })}`, controllerSchema, {
    refetchInterval: 15_000,
    placeholderData: (previous) => previous,
  })
  return (
    <PersonaPage
      id="controller"
      title="Controller view"
      description={q.data ? `Value released and avoided, and the valuation impact of every executed move. ${q.data.period.label}.` : "Value released and avoided, and the valuation impact of every executed move."}
      actions={
        <Select value={period} onValueChange={setPeriod}>
          <SelectTrigger className="w-48" aria-label="Period">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {PERIOD_OPTIONS.map((o) => (
              <SelectItem key={o.value} value={o.value}>
                {o.label}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
      }
    >
      <Query q={q}>{(d) => <ControllerBody d={d} />}</Query>
    </PersonaPage>
  )
}
