"use client"

import * as React from "react"
import Link from "next/link"
import { RefreshCwIcon } from "lucide-react"
import { toast } from "sonner"

import { ActivityFeed } from "@/components/overview/activity-feed"
import { AwaitingTable } from "@/components/overview/awaiting-table"
import { ExceptionsInbox, type ExceptionGroupView } from "@/components/overview/exceptions-inbox"
import { KpiTile } from "@/components/overview/kpi-tile"
import { Page } from "@/components/shared/page-header"
import { ErrorPanel, Query, SkeletonCards, SkeletonRows } from "@/components/shared/states"
import { useApp } from "@/components/shell/providers"
import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { fmtInt, fmtUsd, titleCase } from "@/lib/fmt"
import { auditPath, auditSchema, type AuditEvent } from "@/lib/api/audit"
import { useApiMutation, useApiQuery } from "@/lib/api/hooks"
import {
  chartsSchema,
  exceptionsSchema,
  kpisSchema,
  overviewSchema,
  seriesValues,
  type ChartsData,
  type KpisData,
} from "@/lib/api/overview"
import { inSite, isAwaiting, proposalsSchema, type Proposal } from "@/lib/api/proposals"
import { valueSchema, type ValueData } from "@/lib/api/value"

function cumulative(xs: number[]) {
  let sum = 0
  return xs.map((x) => (sum += x))
}

function pctOf(part: number, whole: number) {
  return whole > 0 ? part / whole : 0
}

function KpiStrip({ value, charts }: { value: ValueData; charts?: ChartsData }) {
  const cats = value.categories
  const rec = (k: string) => cats[k]?.recommended
  const exe = (k: string) => cats[k]?.executed
  const pend = (k: string) => cats[k]?.pending
  const recTotal = value.totals?.recommended?.value ?? 0
  const exeTotal = value.totals?.executed?.value ?? 0
  const valueTrend = cumulative(seriesValues(charts, "executed_value_trend", "executed_value"))
  const doneTrend = seriesValues(charts, "activity_trend", "executed")
  const approvedTrend = seriesValues(charts, "activity_trend", "approved")

  const money = (k: string, label: string, trend?: number[], trendLabel?: string) => (
    <KpiTile
      key={k}
      label={label}
      value={exe(k)?.value ?? 0}
      href="/value"
      context={`of ${fmtUsd(rec(k)?.value ?? 0)} recommended, ${fmtUsd(pend(k)?.value ?? 0)} awaiting a decision`}
      progress={pctOf(exe(k)?.value ?? 0, rec(k)?.value ?? 0)}
      progressLabel={`${fmtInt(exe(k)?.count ?? 0)} of ${fmtInt(rec(k)?.count ?? 0)} proposals executed and reconciled`}
      trend={trend}
      trendLabel={trendLabel}
    />
  )

  return (
    <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-5">
      {money("purchases_avoided", "Purchases avoided", valueTrend, "Executed value, cumulative, all categories")}
      {money("working_capital_released", "Working capital released")}
      {money("duplicate_value_consolidated", "Duplicate value consolidated")}
      <KpiTile
        label="Critical stockouts prevented"
        kind="int"
        value={exe("critical_stockouts_prevented")?.count ?? 0}
        href="/value"
        context={`of ${fmtInt(rec("critical_stockouts_prevented")?.count ?? 0)} critical-A moves recommended`}
        progress={pctOf(exe("critical_stockouts_prevented")?.count ?? 0, rec("critical_stockouts_prevented")?.count ?? 0)}
        progressLabel={`${fmtUsd(exe("critical_stockouts_prevented")?.value ?? 0)} of parts moved in time`}
        trend={doneTrend}
        trendLabel="Executions per day, all categories"
      />
      <KpiTile
        label="Executed vs recommended"
        kind="percent"
        value={pctOf(exeTotal, recTotal)}
        href="/value"
        context={`${fmtUsd(exeTotal)} of ${fmtUsd(recTotal)}`}
        progress={pctOf(exeTotal, recTotal)}
        progressLabel="Executed means posted and reconciled in SAP and Maximo"
        trend={approvedTrend}
        trendLabel="Approvals per day"
      />
    </div>
  )
}

function BusinessCase({ kpis }: { kpis: KpisData }) {
  const inv = kpis.inventory
  const move = kpis.scene2_move_dont_buy
  const eo = kpis.scene3_eo
  const dup = kpis.scene1_master_data
  const items: { label: string; value: string; note?: string }[] = []
  if (inv?.total_value_usd != null) items.push({ label: "Inventory in scope", value: fmtUsd(inv.total_value_usd), note: `${fmtInt(inv.sku_count)} SKUs, ${fmtInt(inv.stocked_positions)} positions` })
  if (move?.short_positions != null) items.push({ label: "Short positions", value: fmtInt(move.short_positions), note: `${fmtInt(move.solved_by_transfer)} solved by transfer, ${fmtInt(move.need_purchase)} need a purchase` })
  if (move?.purchase_avoided_usd != null) items.push({ label: "Purchases avoidable", value: fmtUsd(move.purchase_avoided_usd), note: "if every transfer is approved" })
  if (eo?.value_usd != null) items.push({ label: "Excess and obsolete", value: fmtUsd(eo.value_usd), note: `${fmtInt(eo.positions)} positions, ${fmtUsd(eo.annual_carrying_cost_usd)} a year to carry` })
  if (dup?.duplicate_groups != null) items.push({ label: "Duplicate groups", value: fmtInt(dup.duplicate_groups), note: `${fmtInt(dup.duplicate_items)} items, ${fmtUsd(dup.inventory_freed_usd)} freed` })
  if (!items.length) return null
  return (
    <div className="rounded-xl border bg-card px-4 py-3">
      <div className="mb-2 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-sm font-semibold">Business case for this scope</h2>
        <span className="text-xs text-muted-foreground">{kpis.scope ?? "Measured on the connected systems"}</span>
      </div>
      <dl className="grid gap-x-6 gap-y-3 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-5">
        {items.map((it) => (
          <div key={it.label} className="flex flex-col">
            <dt className="text-xs text-muted-foreground">{it.label}</dt>
            <dd className="text-xl font-semibold tabular-nums">{it.value}</dd>
            {it.note ? <dd className="text-xs text-muted-foreground">{it.note}</dd> : null}
          </div>
        ))}
      </dl>
    </div>
  )
}

export function OverviewView() {
  const { site } = useApp()
  const value = useApiQuery("/value", valueSchema, { refetchInterval: 15000 })
  const charts = useApiQuery("/analyze/charts", chartsSchema, { refetchInterval: 30000 })
  const kpis = useApiQuery("/kpis", kpisSchema)
  const overview = useApiQuery("/overview", overviewSchema)
  const proposals = useApiQuery("/proposals", proposalsSchema, { refetchInterval: 10000 })
  const exceptions = useApiQuery("/exceptions", exceptionsSchema, { refetchInterval: 15000 })
  const audit = useApiQuery(auditPath({ limit: 80 }), auditSchema, { refetchInterval: 10000 })

  const rescan = useApiMutation("/scan", proposalsSchema, [
    "/proposals",
    "/exceptions",
    "/overview",
    "/audit",
    "/value",
    "/analyze",
  ])

  const scoped = React.useMemo(() => (proposals.data?.proposals ?? []).filter((p) => inSite(p, site)), [proposals.data, site])
  const byId = React.useMemo(() => new Map((proposals.data?.proposals ?? []).map((p) => [p.id, p])), [proposals.data])

  const awaiting = React.useMemo(
    () =>
      scoped
        .filter(isAwaiting)
        .sort((a, b) => (b.risk?.score ?? 0) - (a.risk?.score ?? 0) || (b.value ?? 0) - (a.value ?? 0)),
    [scoped]
  )

  const groups: ExceptionGroupView[] = React.useMemo(() => {
    const out: ExceptionGroupView[] = []
    for (const g of exceptions.data?.groups ?? []) {
      const items = g.items.filter((it) => {
        if (site === "all") return true
        const p: Proposal | undefined = byId.get(it.id)
        return p ? inSite(p, site) : true
      })
      if (items.length) out.push({ reason: g.reason, title: g.title ?? titleCase(g.reason), explain: g.explain, items })
    }
    return out
  }, [exceptions.data, byId, site])

  const events: AuditEvent[] = React.useMemo(() => {
    const rows = [...(audit.data?.events ?? [])].reverse().filter((e) => e.event !== "step" && e.event !== "http")
    return rows
      .filter((e) => {
        if (site === "all" || !e.proposal) return true
        const p = byId.get(e.proposal)
        return p ? inSite(p, site) : true
      })
      .slice(0, 30)
  }, [audit.data, byId, site])

  const summary = overview.data?.summary

  return (
    <Page
      title="Overview"
      description={
        <>
          What the agent recommended, what people approved and what has posted to SAP and Maximo.
          {site !== "all" ? ` Lists show plant ${site}; value totals cover the whole network.` : ""}
        </>
      }
      actions={
        <>
          {summary ? (
            <span className="hidden text-xs text-muted-foreground lg:inline">
              {fmtInt(summary.items)} items, {fmtInt(summary.short)} short, {fmtInt(summary.open_exceptions)} open exceptions
              {overview.data?.as_of ? `, as of ${overview.data.as_of}` : ""}
            </span>
          ) : null}
          <Button
            variant="outline"
            size="sm"
            disabled={rescan.isPending}
            onClick={() =>
              rescan.mutate(
                {},
                {
                  onSuccess: () => toast.success("Scan finished. Proposals and exceptions are up to date."),
                  onError: (e) => toast.error(`Scan failed: ${e.message}`),
                }
              )
            }
          >
            <RefreshCwIcon data-icon="inline-start" className={rescan.isPending ? "animate-spin" : undefined} />
            Rescan
          </Button>
          <Button size="sm" asChild>
            <Link href="/proposals">Open proposals</Link>
          </Button>
        </>
      }
    >
      <Query q={value} skeleton={<SkeletonCards count={5} className="xl:grid-cols-5" />}>
        {(v) => <KpiStrip value={v} charts={charts.data} />}
      </Query>

      {kpis.data ? <BusinessCase kpis={kpis.data} /> : null}

      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_minmax(0,26rem)] 2xl:grid-cols-[minmax(0,1fr)_minmax(0,30rem)]">
        <div className="flex min-w-0 flex-col gap-6">
          <Query q={proposals} skeleton={<Skeleton className="h-96 w-full" />}>
            {() => <AwaitingTable rows={awaiting.slice(0, 8)} total={awaiting.length} />}
          </Query>
          <Query q={exceptions} skeleton={<SkeletonRows rows={6} />}>
            {() => <ExceptionsInbox groups={groups} />}
          </Query>
        </div>
        <div className="min-w-0">
          {audit.isPending ? (
            <SkeletonRows rows={8} />
          ) : audit.isError ? (
            <ErrorPanel error={audit.error} onRetry={() => audit.refetch()} />
          ) : (
            <ActivityFeed events={events} />
          )}
        </div>
      </div>
    </Page>
  )
}
