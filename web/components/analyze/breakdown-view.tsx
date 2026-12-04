"use client"

import * as React from "react"
import { useRouter } from "next/navigation"
import { DownloadIcon, XIcon } from "lucide-react"

import { LabeledSelect } from "@/components/analyze/controls"
import { ChartCard } from "@/components/analyze/tiles"
import { DataGrid, gridColumns } from "@/components/shared/data-grid"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query, SkeletonRows } from "@/components/shared/states"
import { CriticalityBadge, StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { Button } from "@/components/ui/button"
import { HeatmapChart } from "@/components/ui/heatmap-chart"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import {
  breakdownSchema,
  DIMENSION_LABELS,
  dimValueLabel,
  MEASURE_LABELS,
  type Breakdown,
  type BreakdownProposal,
} from "@/lib/api/analyze"
import { qs } from "@/lib/api/core"
import { useApiQuery } from "@/lib/api/hooks"
import { PROPOSAL_TYPES } from "@/lib/domain"
import { fmtDateTime, fmtInt, fmtUsd, fmtUsdCompact, titleCase } from "@/lib/fmt"
import { proposalHref, toAppHref } from "@/lib/links"
import { cn } from "@/lib/utils"

const FALLBACK_DIMENSIONS = Object.keys(DIMENSION_LABELS)
const FALLBACK_MEASURES = Object.keys(MEASURE_LABELS)

const h = gridColumns<BreakdownProposal>()
const columns = h.columns([
  h.accessor((r) => r.id, { id: "id", header: "Proposal", cell: ({ row }) => <Mono className="font-medium text-primary">{row.original.id}</Mono> }),
  h.accessor((r) => r.type ?? "", {
    id: "type",
    header: "Type",
    cell: ({ row }) => PROPOSAL_TYPES[row.original.type ?? ""]?.label ?? titleCase(row.original.type ?? "n/a"),
  }),
  h.accessor((r) => r.item ?? "", { id: "item", header: "Item", cell: ({ row }) => <Mono>{row.original.item || "n/a"}</Mono> }),
  h.accessor((r) => r.plant ?? "", { id: "plant", header: "Plant", cell: ({ row }) => <Mono>{row.original.plant || "n/a"}</Mono> }),
  h.accessor((r) => r.criticality ?? "", { id: "criticality", header: "Crit.", cell: ({ row }) => <CriticalityBadge value={row.original.criticality} /> }),
  h.accessor((r) => r.status ?? "", { id: "status", header: "Status", cell: ({ row }) => <StatusBadge status={row.original.status} /> }),
  h.accessor((r) => r.value ?? 0, { id: "value", header: "Value", cell: ({ row }) => <span className="tabular-nums">{fmtUsd(row.original.value)}</span> }),
  h.accessor((r) => r.decision ?? "", { id: "decision", header: "Decision", cell: ({ row }) => (row.original.decision ? titleCase(row.original.decision) : "n/a") }),
  h.accessor((r) => r.created_at ?? "", { id: "created", header: "Detected", cell: ({ row }) => fmtDateTime(row.original.created_at) }),
])

function formatterFor(measure: string) {
  return measure === "count" ? (n: number) => fmtInt(n) : (n: number) => fmtUsd(n)
}

function PivotTable({ b, onPick }: { b: Breakdown; onPick: (row: string, col: string) => void }) {
  const p = b.pivot
  const measure = p.measure ?? "count"
  const fmt = formatterFor(measure)
  const rowDim = p.dimension?.rows
  const colDim = p.dimension?.cols
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>
              {DIMENSION_LABELS[rowDim ?? ""] ?? "Rows"} / {DIMENSION_LABELS[colDim ?? ""] ?? "Columns"}
            </TableHead>
            {p.cols.map((c) => (
              <TableHead key={c} className="text-right">
                {dimValueLabel(colDim, c)}
              </TableHead>
            ))}
            <TableHead className="text-right">Total</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {p.rows.map((r) => (
            <TableRow key={r}>
              <TableCell className="font-medium">{dimValueLabel(rowDim, r)}</TableCell>
              {p.cols.map((c) => {
                const v = p.cells[r]?.[c] ?? 0
                return (
                  <TableCell key={c} className="p-0 text-right">
                    <button
                      type="button"
                      onClick={() => onPick(r, c)}
                      disabled={v === 0}
                      className={cn(
                        "w-full px-2 py-2 text-right tabular-nums transition-colors focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                        v === 0 ? "text-muted-foreground/60" : "hover:bg-muted"
                      )}
                    >
                      {v === 0 ? "0" : fmt(v)}
                    </button>
                  </TableCell>
                )
              })}
              <TableCell className="text-right font-medium tabular-nums">{fmt(p.row_totals[r] ?? 0)}</TableCell>
            </TableRow>
          ))}
          <TableRow className="bg-muted/40 font-medium">
            <TableCell>Total</TableCell>
            {p.cols.map((c) => (
              <TableCell key={c} className="text-right tabular-nums">
                {fmt(p.col_totals[c] ?? 0)}
              </TableCell>
            ))}
            <TableCell className="text-right tabular-nums">{fmt(p.total)}</TableCell>
          </TableRow>
        </TableBody>
      </Table>
    </div>
  )
}

function PivotHeatmap({ b, onPick }: { b: Breakdown; onPick: (row: string, col: string) => void }) {
  const p = b.pivot
  const measure = p.measure ?? "count"
  const colDim = p.dimension?.cols
  const rowDim = p.dimension?.rows
  return (
    <HeatmapChart
      rows={p.rows.map((r) => ({ label: dimValueLabel(rowDim, r), values: p.cols.map((c) => p.cells[r]?.[c] ?? 0) }))}
      columns={p.cols.map((c) => dimValueLabel(colDim, c))}
      valueFormatter={measure === "count" ? (n) => fmtInt(n) : (n) => fmtUsdCompact(n)}
      unit={MEASURE_LABELS[measure] ?? measure}
      showLegend
      onCellClick={(d) => {
        const r = p.rows[d.row]
        const c = p.cols[d.column]
        if (r !== undefined && c !== undefined) onPick(r, c)
      }}
    />
  )
}

export function BreakdownView() {
  const router = useRouter()
  const [rowsDim, setRowsDim] = React.useState("plant")
  const [colsDim, setColsDim] = React.useState("type")
  const [measure, setMeasure] = React.useState("count")
  const [filters, setFilters] = React.useState<Record<string, string>>({})
  const [view, setView] = React.useState<"heatmap" | "table">("heatmap")

  const params = { rows: rowsDim, cols: colsDim, measure, ...filters }
  const q = useApiQuery(`/analyze/breakdown${qs(params)}`, breakdownSchema, {
    placeholderData: (prev) => prev,
  })
  const csvHref = `/api/analyze/breakdown${qs({ ...params, format: "csv" })}`

  const data = q.data
  const dimensions = data?.dimensions ?? FALLBACK_DIMENSIONS
  const measures = data?.measures ?? FALLBACK_MEASURES
  const options = data?.options ?? {}
  const filterable = Object.keys(options)

  const setFilter = (dim: string, value: string) =>
    setFilters((f) => {
      const next = { ...f }
      if (value) next[dim] = value
      else delete next[dim]
      return next
    })

  const pick = (row: string, col: string) =>
    setFilters((f) => {
      const next = { ...f }
      if (filterable.includes(rowsDim)) next[rowsDim] = row
      if (filterable.includes(colsDim)) next[colsDim] = col
      return next
    })

  const active = Object.entries(filters)

  return (
    <Page
      wide
      title="Breakdown"
      description="Pivot proposals by any two dimensions, filter the result, and open the proposals behind it. Click a pivot cell to filter to it."
      actions={
        <Button asChild variant="outline" size="sm">
          <a href={csvHref} download>
            <DownloadIcon data-icon="inline-start" />
            Export CSV
          </a>
        </Button>
      }
    >
      <section className="rounded-lg border bg-card p-4" aria-label="Pivot builder">
        <div className="grid grid-cols-2 gap-3 md:grid-cols-3 xl:grid-cols-6">
          <LabeledSelect
            label="Rows"
            value={rowsDim}
            onChange={setRowsDim}
            options={dimensions.map((d) => ({ value: d, label: DIMENSION_LABELS[d] ?? titleCase(d), disabled: d === colsDim }))}
          />
          <LabeledSelect
            label="Columns"
            value={colsDim}
            onChange={setColsDim}
            options={dimensions.map((d) => ({ value: d, label: DIMENSION_LABELS[d] ?? titleCase(d), disabled: d === rowsDim }))}
          />
          <LabeledSelect
            label="Measure"
            value={measure}
            onChange={setMeasure}
            options={measures.map((m) => ({ value: m, label: MEASURE_LABELS[m] ?? titleCase(m) }))}
          />
          {filterable.map((dim) => (
            <LabeledSelect
              key={dim}
              label={`Filter: ${DIMENSION_LABELS[dim] ?? titleCase(dim)}`}
              value={filters[dim] ?? ""}
              onChange={(v) => setFilter(dim, v)}
              anyLabel="Any"
              options={(options[dim] ?? []).map((v) => ({ value: v, label: dimValueLabel(dim, v) }))}
            />
          ))}
        </div>
        {active.length > 0 ? (
          <div className="mt-3 flex flex-wrap items-center gap-2">
            {active.map(([dim, v]) => (
              <button
                key={dim}
                type="button"
                onClick={() => setFilter(dim, "")}
                className="inline-flex items-center gap-1.5 rounded-md border bg-muted px-2 py-1 text-xs hover:bg-muted/70 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                aria-label={`Remove filter ${DIMENSION_LABELS[dim] ?? dim}`}
              >
                {DIMENSION_LABELS[dim] ?? titleCase(dim)}: {dimValueLabel(dim, v)}
                <XIcon className="size-3" />
              </button>
            ))}
            <Button size="xs" variant="ghost" onClick={() => setFilters({})}>
              Clear filters
            </Button>
          </div>
        ) : null}
      </section>

      <Query q={q} skeleton={<SkeletonRows rows={8} />}>
        {(b) => (
          <>
            <ChartCard
              title={`${MEASURE_LABELS[b.pivot.measure ?? measure] ?? "Measure"} by ${(DIMENSION_LABELS[b.pivot.dimension?.rows ?? rowsDim] ?? "rows").toLowerCase()} and ${(DIMENSION_LABELS[b.pivot.dimension?.cols ?? colsDim] ?? "columns").toLowerCase()}`}
              unit={b.units?.value ? `Values in ${b.units.value}` : undefined}
            >
              <div className="flex items-center gap-1" role="group" aria-label="Pivot view">
                <Button size="xs" variant={view === "heatmap" ? "secondary" : "ghost"} onClick={() => setView("heatmap")} aria-pressed={view === "heatmap"}>
                  Heatmap
                </Button>
                <Button size="xs" variant={view === "table" ? "secondary" : "ghost"} onClick={() => setView("table")} aria-pressed={view === "table"}>
                  Table
                </Button>
              </div>
              {b.pivot.rows.length === 0 ? (
                <EmptyPanel title="No proposals match these filters" hint="Clear a filter or change the dimensions." />
              ) : view === "heatmap" ? (
                <PivotHeatmap b={b} onPick={pick} />
              ) : (
                <PivotTable b={b} onPick={pick} />
              )}
            </ChartCard>

            <section className="flex flex-col gap-3" aria-label="Matching proposals">
              <div className="flex items-baseline justify-between gap-3">
                <h2 className="text-sm font-medium">Matching proposals</h2>
                <span className="text-xs text-muted-foreground">
                  {fmtInt(b.matching ?? b.proposals.length)} match
                  {(b.matching ?? 0) > b.proposals.length ? `, showing the first ${fmtInt(b.proposals.length)}` : ""}
                </span>
              </div>
              <DataGrid
                data={b.proposals}
                columns={columns}
                getRowId={(r) => r.id}
                urlKey="bd"
                searchPlaceholder="Search these proposals"
                searchText={(r) => `${r.id} ${r.item ?? ""} ${r.type ?? ""} ${r.plant ?? ""}`}
                initialSort={[{ id: "value", desc: true }]}
                onRowClick={(r) => router.push(r.link ? toAppHref(r.link) : proposalHref(r.id))}
                emptyMessage="No proposals match these filters."
                dense
              />
            </section>
          </>
        )}
      </Query>
    </Page>
  )
}
