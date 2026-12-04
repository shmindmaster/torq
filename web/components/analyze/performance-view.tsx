"use client"

import * as React from "react"

import { ChartCard, KpiTile } from "@/components/analyze/tiles"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query, SkeletonCards } from "@/components/shared/states"
import { SystemBadge } from "@/components/shared/system-badge"
import { ComposedChart } from "@/components/ui/composed-chart"
import { Skeleton } from "@/components/ui/skeleton"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { TrendChart } from "@/components/ui/trend-chart"
import {
  chartsSchema,
  metricsSchema,
  rowNum,
  rowNumOrNull,
  rowStr,
  seriesRows,
  type Chart,
  type ChartRow,
  type Metrics,
} from "@/lib/api/analyze"
import { useApiQuery } from "@/lib/api/hooks"
import { PROPOSAL_TYPES, STATUS } from "@/lib/domain"
import { fmtDuration, fmtHours, fmtInt, fmtPct, fmtUsdCompact, titleCase } from "@/lib/fmt"

const CHART_H = "aspect-auto h-[230px] w-full"
const STAGE_LABELS: Record<string, string> = {
  detected_to_approved: "Detected to approved",
  approved_to_executed: "Approved to executed",
  executed_to_reconciled: "Executed to reconciled",
  detected_to_reconciled: "Detected to reconciled",
}

function ChartSkeleton() {
  return <Skeleton className="h-[230px] w-full" />
}

function NoData({ what }: { what: string }) {
  return <EmptyPanel className="h-[230px] py-6" title={`No ${what} yet`} hint="The console returned no rows for this chart." />
}

function rowsOf(chart: Chart | undefined): ChartRow[] {
  return chart?.rows ?? []
}

/* ------------------------------------------------------------------ KPI strip */

function Kpis({ m }: { m: Metrics }) {
  const k = m.kpis
  const sla = m.approvals?.sla?.overall
  const total = m.integrations?.total
  const awaiting = m.approvals?.awaiting
  return (
    <div className="grid grid-cols-2 gap-3 md:grid-cols-4 xl:grid-cols-8">
      <KpiTile
        label="Cycle time"
        value={k?.median_detect_to_approve_label ?? fmtHours(k?.median_detect_to_approve_h)}
        sub="Median, detected to approved"
      />
      <KpiTile
        label="SLA attainment"
        value={fmtPct(sla?.within_target_pct, 0)}
        sub={`Human approvals within target (n=${fmtInt(sla?.n)})`}
      />
      <KpiTile
        label="Auto-approve rate"
        value={fmtPct(k?.auto_approve_rate, 0)}
        sub={`${fmtInt(m.approvals?.auto_approved)} of ${fmtInt(m.approvals?.approved)} approvals by policy`}
      />
      <KpiTile
        label="Call latency p50"
        value={fmtDuration(total?.p50_ms)}
        sub={`${fmtInt(total?.calls)} calls to SAP and Maximo`}
      />
      <KpiTile label="Call latency p95" value={fmtDuration(total?.p95_ms)} sub={`Max ${fmtDuration(total?.max_ms)}`} />
      <KpiTile
        label="Error rate"
        value={fmtPct(total?.error_rate_pct, 1)}
        sub={`${fmtInt(total?.errors)} failed calls`}
        tone={(total?.error_rate_pct ?? 0) > 0 ? "warning" : undefined}
      />
      <KpiTile
        label="Executed value"
        value={fmtUsdCompact(k?.executed_value ?? 0)}
        sub={`of ${fmtUsdCompact(k?.recommended_value ?? 0)} recommended`}
      />
      <KpiTile
        label="Awaiting a person"
        value={fmtInt(awaiting?.count ?? k?.awaiting_human)}
        sub={`${fmtInt(awaiting?.breaching_sla ?? k?.awaiting_breaching_sla)} past SLA, oldest ${fmtHours(awaiting?.oldest_h)}`}
        tone={(awaiting?.breaching_sla ?? 0) > 0 ? "danger" : undefined}
      />
    </div>
  )
}

/* ------------------------------------------------------------------ individual charts */

function ActivityTrend({ chart }: { chart: Chart | undefined }) {
  const data = seriesRows(chart)
  if (data.length === 0) return <NoData what="activity" />
  return (
    <TrendChart
      className={CHART_H}
      data={data}
      xKey="x"
      type="line"
      showLegend
      showYAxis
      series={(chart?.series ?? []).map((s) => ({ key: s.name, label: titleCase(s.name) }))}
    />
  )
}

function ValueTrend({ chart }: { chart: Chart | undefined }) {
  const data = seriesRows(chart)
  if (data.length === 0) return <NoData what="executed value" />
  return (
    <TrendChart
      className={CHART_H}
      data={data}
      xKey="x"
      type="area"
      showYAxis
      yFormatter={(v) => fmtUsdCompact(v)}
      series={(chart?.series ?? []).map((s) => ({ key: s.name, label: titleCase(s.name) }))}
    />
  )
}

function CallsTrend({ chart }: { chart: Chart | undefined }) {
  const data = seriesRows(chart)
  if (data.length === 0) return <NoData what="calls" />
  const names = (chart?.series ?? []).map((s) => s.name)
  return (
    <ComposedChart
      className={CHART_H}
      data={data}
      xKey="x"
      showLegend
      showYAxis
      series={names.map((n) => ({
        key: n,
        label: titleCase(n),
        type: n === "errors" ? ("line" as const) : ("bar" as const),
        axis: n === "errors" ? ("right" as const) : ("left" as const),
      }))}
    />
  )
}

function ByPlantType({ chart }: { chart: Chart | undefined }) {
  const rows = rowsOf(chart)
  if (rows.length === 0) return <NoData what="proposals" />
  const types = [...new Set(rows.map((r) => rowStr(r, "type")))]
  const byPlant = new Map<string, ChartRow>()
  for (const r of rows) {
    const plant = rowStr(r, "plant")
    const name = rowStr(r, "plant_name")
    const row = byPlant.get(plant) ?? { plant: name ? `${plant} ${name}` : plant }
    row[rowStr(r, "type")] = rowNum(r, "count")
    byPlant.set(plant, row)
  }
  return (
    <TrendChart
      className={CHART_H}
      data={[...byPlant.values()]}
      xKey="plant"
      type="bar"
      stacked
      showLegend
      showYAxis
      series={types.map((t) => ({ key: t, label: PROPOSAL_TYPES[t]?.label ?? titleCase(t) }))}
    />
  )
}

function CountBars({
  chart,
  labelKey,
  labelOf,
  horizontal,
  what,
}: {
  chart: Chart | undefined
  labelKey: string
  labelOf?: (v: string) => string
  horizontal?: boolean
  what: string
}) {
  const rows = rowsOf(chart)
  if (rows.length === 0) return <NoData what={what} />
  const data = rows.map((r) => ({ label: labelOf ? labelOf(rowStr(r, labelKey)) : rowStr(r, labelKey), count: rowNum(r, "count") }))
  return (
    <TrendChart
      className={CHART_H}
      data={data}
      xKey="label"
      type="bar"
      layout={horizontal ? "horizontal" : "vertical"}
      showYAxis
      series={[{ key: "count", label: "Proposals" }]}
    />
  )
}

function CycleTimes({ chart }: { chart: Chart | undefined }) {
  const rows = rowsOf(chart)
  if (rows.length === 0) return <NoData what="cycle times" />
  const data = rows.map((r) => ({
    stage: STAGE_LABELS[rowStr(r, "stage")] ?? titleCase(rowStr(r, "stage")),
    median: rowNumOrNull(r, "median_hours"),
    p90: rowNumOrNull(r, "p90_hours"),
  }))
  return (
    <TrendChart
      className={CHART_H}
      data={data}
      xKey="stage"
      type="bar"
      showLegend
      showYAxis
      yFormatter={(v) => fmtHours(v)}
      series={[
        { key: "median", label: "Median" },
        { key: "p90", label: "p90" },
      ]}
    />
  )
}

function ApprovalSla({ chart }: { chart: Chart | undefined }) {
  const rows = rowsOf(chart)
  if (rows.length === 0) return <NoData what="approval SLA data" />
  const data = rows.map((r) => ({
    criticality: `Criticality ${rowStr(r, "criticality")}`,
    median: rowNumOrNull(r, "median_hours"),
    p90: rowNumOrNull(r, "p90_hours"),
    target: rowNumOrNull(r, "target_hours"),
  }))
  return (
    <div className="flex flex-col gap-2">
      <ComposedChart
        className="aspect-auto h-[170px] w-full"
        data={data}
        xKey="criticality"
        showLegend
        showYAxis
        yFormatter={(v) => fmtHours(v)}
        series={[
          { key: "median", label: "Median", type: "bar" },
          { key: "p90", label: "p90", type: "bar" },
          { key: "target", label: "Target", type: "line", dashed: true, curve: "step", dots: true },
        ]}
      />
      <div className="grid grid-cols-3 gap-2 text-xs">
        {rows.map((r) => (
          <div key={rowStr(r, "criticality")} className="rounded-md border px-2 py-1.5">
            <div className="text-muted-foreground">Criticality {rowStr(r, "criticality")}, n={fmtInt(rowNum(r, "n"))}</div>
            <div className="text-base font-semibold tabular-nums">{fmtPct(rowNumOrNull(r, "within_target_pct"), 0)} within target</div>
          </div>
        ))}
      </div>
    </div>
  )
}

function ValueByCategory({ chart }: { chart: Chart | undefined }) {
  const rows = rowsOf(chart)
  if (rows.length === 0) return <NoData what="value" />
  const data = rows.map((r) => ({
    category: rowStr(r, "label") || titleCase(rowStr(r, "category")),
    recommended: rowNum(r, "recommended_value"),
    executed: rowNum(r, "executed_value"),
  }))
  return (
    <TrendChart
      className={CHART_H}
      data={data}
      xKey="category"
      type="bar"
      showLegend
      showYAxis
      yFormatter={(v) => fmtUsdCompact(v)}
      series={[
        { key: "recommended", label: "Recommended" },
        { key: "executed", label: "Executed" },
      ]}
    />
  )
}

/* ------------------------------------------------------------------ latency tables */

function LatencyTable({ rows, byOperation, unit }: { rows: ChartRow[]; byOperation: boolean; unit: string }) {
  if (rows.length === 0) return <EmptyPanel className="py-6" title="No calls recorded" hint="No SAP or Maximo calls are in the run log yet." />
  return (
    <div className="overflow-x-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>System</TableHead>
            {byOperation ? <TableHead>Protocol</TableHead> : null}
            {byOperation ? <TableHead>Operation</TableHead> : null}
            <TableHead className="text-right">Calls</TableHead>
            <TableHead className="text-right">Errors</TableHead>
            <TableHead className="text-right">Error rate</TableHead>
            <TableHead className="text-right">p50 ({unit})</TableHead>
            <TableHead className="text-right">p95 ({unit})</TableHead>
            <TableHead className="text-right">Max ({unit})</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((r, i) => (
            <TableRow key={`${rowStr(r, "system")}-${rowStr(r, "operation")}-${i}`}>
              <TableCell>
                <SystemBadge system={rowStr(r, "system")} />
              </TableCell>
              {byOperation ? <TableCell className="text-muted-foreground">{rowStr(r, "protocol")}</TableCell> : null}
              {byOperation ? <TableCell className="font-mono text-[0.8125rem]">{rowStr(r, "operation")}</TableCell> : null}
              <TableCell className="text-right tabular-nums">{fmtInt(rowNum(r, "calls"))}</TableCell>
              <TableCell className="text-right tabular-nums">{fmtInt(rowNum(r, "errors"))}</TableCell>
              <TableCell className="text-right tabular-nums">{fmtPct(rowNumOrNull(r, "error_rate_pct"), 1)}</TableCell>
              <TableCell className="text-right tabular-nums">{fmtInt(rowNumOrNull(r, "p50_ms"))}</TableCell>
              <TableCell className="text-right tabular-nums">{fmtInt(rowNumOrNull(r, "p95_ms"))}</TableCell>
              <TableCell className="text-right tabular-nums">{fmtInt(rowNumOrNull(r, "max_ms"))}</TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

/* ------------------------------------------------------------------ page */

function ChartsGrid({ charts }: { charts: Record<string, Chart> }) {
  const c = charts
  const cap = (k: string, fallback: string) => c[k]?.title ?? fallback
  const unit = (k: string, fallback: string) => c[k]?.unit ?? fallback
  return (
    <>
      <div className="grid gap-4 xl:grid-cols-3">
        <ChartCard title={cap("activity_trend", "Activity by day")} unit={unit("activity_trend", "proposals")}>
          <ActivityTrend chart={c.activity_trend} />
        </ChartCard>
        <ChartCard title={cap("executed_value_trend", "Executed value by day")} unit={unit("executed_value_trend", "USD")}>
          <ValueTrend chart={c.executed_value_trend} />
        </ChartCard>
        <ChartCard title={cap("api_calls_trend", "Calls to SAP and Maximo by day")} unit={unit("api_calls_trend", "calls")}>
          <CallsTrend chart={c.api_calls_trend} />
        </ChartCard>
      </div>
      <div className="grid gap-4 xl:grid-cols-4">
        <ChartCard title={cap("proposals_by_plant_type", "Proposals by plant and type")} unit={unit("proposals_by_plant_type", "proposals")}>
          <ByPlantType chart={c.proposals_by_plant_type} />
        </ChartCard>
        <ChartCard title={cap("proposals_by_criticality", "Proposals by criticality")} unit={unit("proposals_by_criticality", "proposals")}>
          <CountBars chart={c.proposals_by_criticality} labelKey="criticality" labelOf={(v) => `Criticality ${v}`} what="proposals" />
        </ChartCard>
        <ChartCard title={cap("proposals_by_status", "Proposals by status")} unit={unit("proposals_by_status", "proposals")}>
          <CountBars chart={c.proposals_by_status} labelKey="status" labelOf={(v) => STATUS[v]?.label ?? titleCase(v)} horizontal what="proposals" />
        </ChartCard>
        <ChartCard title={cap("rejection_reasons", "Rejection reasons")} unit={unit("rejection_reasons", "rejections")}>
          <CountBars chart={c.rejection_reasons} labelKey="category" labelOf={titleCase} horizontal what="rejections" />
        </ChartCard>
      </div>
      <div className="grid gap-4 xl:grid-cols-3">
        <ChartCard title={cap("cycle_times", "Cycle times")} unit={unit("cycle_times", "hours")}>
          <CycleTimes chart={c.cycle_times} />
        </ChartCard>
        <ChartCard title={cap("approval_sla", "Human approval SLA by criticality")} unit={unit("approval_sla", "hours")}>
          <ApprovalSla chart={c.approval_sla} />
        </ChartCard>
        <ChartCard title={cap("value_by_category", "Executed against recommended value")} unit={unit("value_by_category", "USD")}>
          <ValueByCategory chart={c.value_by_category} />
        </ChartCard>
      </div>
      <div className="grid gap-4 xl:grid-cols-5">
        <ChartCard className="xl:col-span-2" title={cap("calls_by_system", "Calls by system")} unit={unit("calls_by_system", "ms")}>
          <LatencyTable rows={rowsOf(c.calls_by_system)} byOperation={false} unit="ms" />
        </ChartCard>
        <ChartCard className="xl:col-span-3" title={cap("calls_by_operation", "Calls by operation")} unit={unit("calls_by_operation", "ms")}>
          <LatencyTable rows={rowsOf(c.calls_by_operation)} byOperation unit="ms" />
        </ChartCard>
      </div>
    </>
  )
}

export function PerformanceView() {
  const metrics = useApiQuery("/analyze/metrics", metricsSchema, { refetchInterval: 20_000 })
  const charts = useApiQuery("/analyze/charts", chartsSchema, { refetchInterval: 20_000 })
  return (
    <Page
      wide
      title="Performance"
      description={
        metrics.data?.as_of
          ? `Cycle time, SLA, auto-approval, call latency and value, measured from the run log. As of ${metrics.data.as_of}.`
          : "Cycle time, SLA, auto-approval, call latency and value, measured from the run log."
      }
    >
      <Query q={metrics} skeleton={<SkeletonCards count={8} className="xl:grid-cols-8" />}>
        {(m) => <Kpis m={m} />}
      </Query>
      <Query
        q={charts}
        skeleton={
          <div className="grid gap-4 xl:grid-cols-3">
            <ChartSkeleton />
            <ChartSkeleton />
            <ChartSkeleton />
          </div>
        }
      >
        {(d) => <ChartsGrid charts={d.charts} />}
      </Query>
    </Page>
  )
}
