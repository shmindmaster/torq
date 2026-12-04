"use client"

import * as React from "react"
import Link from "next/link"
import NumberFlow from "@number-flow/react"
import { ChevronDownIcon, ChevronRightIcon } from "lucide-react"

import { Panel } from "@/components/overview/panel"
import { Page } from "@/components/shared/page-header"
import { Query, SkeletonRows } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { useApp } from "@/components/shell/providers"
import { ComposedChart } from "@/components/ui/composed-chart"
import { Skeleton } from "@/components/ui/skeleton"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { PROPOSAL_TYPES } from "@/lib/domain"
import { fmtInt, fmtUsd, fmtUsdCompact } from "@/lib/fmt"
import { cn } from "@/lib/utils"
import { useApiQuery } from "@/lib/api/hooks"
import { CATEGORY_ORDER, valueSchema, type ValueCategory, type ValueData, type ValueRow } from "@/lib/api/value"

type Filter = "all" | "executed" | "pending" | "rejected"
const PENDING = ["proposed", "auto_approvable", "approved", "dry_run_done", "blocked"]

function matches(r: ValueRow, f: Filter) {
  if (f === "all") return true
  if (f === "executed") return !!r.counted
  if (f === "pending") return PENDING.includes(r.status ?? "")
  return r.status === "rejected"
}

const FILTER_LABEL: Record<Filter, string> = {
  all: "all recommended",
  executed: "executed and reconciled",
  pending: "awaiting a decision",
  rejected: "rejected",
}

function orderedCategories(v: ValueData): [string, ValueCategory][] {
  const keys = Object.keys(v.categories)
  const ordered = [...CATEGORY_ORDER.filter((k) => keys.includes(k)), ...keys.filter((k) => !CATEGORY_ORDER.includes(k))]
  return ordered.map((k): [string, ValueCategory] => [k, v.categories[k]])
}

function Big({ label, value, href, tone }: { label: string; value: number; href: string; tone?: "primary" }) {
  return (
    <Link href={href} className="group block rounded-xl border bg-card px-4 py-3 outline-none hover:bg-muted/40 focus-visible:ring-3 focus-visible:ring-ring/50">
      <div className="text-sm text-muted-foreground">{label}</div>
      <NumberFlow
        value={value}
        format={{ style: "currency", currency: "USD", maximumFractionDigits: 0 }}
        className={cn("text-3xl font-semibold tabular-nums tracking-tight", tone === "primary" && "text-primary")}
      />
    </Link>
  )
}

function NumCell({ value, count, active, onClick }: { value: number; count: number; active: boolean; onClick: () => void }) {
  return (
    <button
      type="button"
      onClick={onClick}
      aria-pressed={active}
      className={cn(
        "flex w-full flex-col items-end rounded-md px-2 py-1 text-right tabular-nums hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
        active && "bg-primary/10"
      )}
    >
      <span className="font-medium">{fmtUsd(value)}</span>
      <span className="text-xs text-muted-foreground">{fmtInt(count)} proposals</span>
    </button>
  )
}

function Rows({ rows, filter }: { rows: ValueRow[]; filter: Filter }) {
  const shown = rows.filter((r) => matches(r, filter))
  return (
    <div className="bg-muted/30 px-4 py-3">
      <div className="mb-2 text-xs text-muted-foreground">
        Showing {FILTER_LABEL[filter]}: {shown.length} of {rows.length}
      </div>
      {shown.length === 0 ? (
        <p className="text-sm text-muted-foreground">No proposals in this slice.</p>
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Proposal</TableHead>
              <TableHead>Item</TableHead>
              <TableHead>Type</TableHead>
              <TableHead>Status</TableHead>
              <TableHead className="text-right">Qty</TableHead>
              <TableHead className="text-right">Recommended</TableHead>
              <TableHead className="text-right">Counted</TableHead>
              <TableHead className="text-right">Trail</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {shown.map((r) => (
              <TableRow key={r.id}>
                <TableCell>
                  <Link href={`/proposals/${r.id}`} className="text-primary hover:underline">
                    <Mono>{r.id}</Mono>
                  </Link>
                </TableCell>
                <TableCell>
                  <Mono>{r.item ?? "n/a"}</Mono>
                </TableCell>
                <TableCell>{PROPOSAL_TYPES[r.type ?? ""]?.label ?? r.type}</TableCell>
                <TableCell>
                  <StatusBadge status={r.status} />
                </TableCell>
                <TableCell className="text-right tabular-nums">{fmtInt(r.qty)}</TableCell>
                <TableCell className="text-right tabular-nums">{fmtUsd(r.recommended_value)}</TableCell>
                <TableCell className={cn("text-right tabular-nums", r.counted ? "font-medium" : "text-muted-foreground")}>
                  {r.counted ? fmtUsd(r.counted_value) : "not counted"}
                </TableCell>
                <TableCell className="text-right">
                  <Link href={`/audit?proposal=${r.id}`} className="text-primary hover:underline">
                    Audit
                  </Link>
                </TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </div>
  )
}

function ValueScreen({ v }: { v: ValueData }) {
  const cats = orderedCategories(v)
  const [open, setOpen] = React.useState<{ key: string; filter: Filter } | null>(null)

  const sum = (pick: (c: ValueCategory) => { count?: number | null; value?: number | null } | null | undefined) =>
    cats.reduce(
      (a, [, c]) => ({ count: a.count + (pick(c)?.count ?? 0), value: a.value + (pick(c)?.value ?? 0) }),
      { count: 0, value: 0 }
    )
  const rec = v.totals?.recommended ?? sum((c) => c.recommended)
  const exe = v.totals?.executed ?? sum((c) => c.executed)
  const pend = sum((c) => c.pending)
  const rej = sum((c) => c.rejected)
  const recV = rec.value ?? 0
  const exeV = exe.value ?? 0

  const chartData = cats.map(([k, c]) => ({
    category: c.label ?? k,
    recommended: c.recommended?.value ?? 0,
    executed: c.executed?.value ?? 0,
    share: (c.recommended?.value ?? 0) > 0 ? Math.round(((c.executed?.value ?? 0) / (c.recommended?.value ?? 1)) * 100) : 0,
  }))

  const toggle = (key: string, filter: Filter) => setOpen((cur) => (cur && cur.key === key && cur.filter === filter ? null : { key, filter }))

  return (
    <>
      <div className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <Big label="Executed and reconciled" value={exeV} href="/proposals?p.status=executed" tone="primary" />
        <Big label="Recommended" value={recV} href="/proposals" />
        <Big label="Awaiting a decision" value={pend.value} href="/proposals?p.status=proposed,auto_approvable,approved,dry_run_done" />
        <Big label="Rejected" value={rej.value} href="/proposals?p.status=rejected" />
      </div>

      <Panel
        title="Recommended against executed, by category"
        description={`${fmtInt(exe.count ?? 0)} of ${fmtInt(rec.count ?? 0)} proposals have posted and reconciled (${recV > 0 ? Math.round((exeV / recV) * 100) : 0}% of recommended value).`}
      >
        <div className="p-4">
          <ComposedChart
            data={chartData}
            xKey="category"
            showYAxis
            showLegend
            className="h-72"
            yFormatter={(n) => fmtUsdCompact(n)}
            rightYFormatter={(n) => `${n.toFixed(0)}%`}
            xFormatter={(x) => String(x)}
            series={[
              { key: "recommended", label: "Recommended", type: "bar", pattern: "hatched" },
              { key: "executed", label: "Executed and reconciled", type: "bar" },
              { key: "share", label: "Executed share", type: "line", axis: "right", dots: true },
            ]}
          />
        </div>
      </Panel>

      <Panel title="By category" description="Select any amount to list the proposals behind it. Each proposal links to its detail and its audit trail.">
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead className="w-[34%]">Category</TableHead>
              <TableHead className="text-right">Recommended</TableHead>
              <TableHead className="text-right">Executed</TableHead>
              <TableHead className="text-right">Awaiting</TableHead>
              <TableHead className="text-right">Rejected</TableHead>
              <TableHead className="w-40">Executed share</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {cats.map(([key, c]) => {
              const activeFilter: Filter | null = open && open.key === key ? open.filter : null
              const isOpen = activeFilter !== null
              const r = c.recommended?.value ?? 0
              const e = c.executed?.value ?? 0
              return (
                <React.Fragment key={key}>
                  <TableRow className={cn(isOpen && "bg-muted/40")}>
                    <TableCell>
                      <button
                        type="button"
                        className="flex items-start gap-2 text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring"
                        onClick={() => toggle(key, "all")}
                        aria-expanded={isOpen}
                      >
                        {isOpen ? <ChevronDownIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" /> : <ChevronRightIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" />}
                        <span className="flex flex-col">
                          <span className="font-medium">{c.label ?? key}</span>
                          {c.definition ? <span className="text-xs text-muted-foreground">{c.definition}</span> : null}
                        </span>
                      </button>
                    </TableCell>
                    <TableCell>
                      <NumCell value={r} count={c.recommended?.count ?? 0} active={activeFilter === "all"} onClick={() => toggle(key, "all")} />
                    </TableCell>
                    <TableCell>
                      <NumCell value={e} count={c.executed?.count ?? 0} active={activeFilter === "executed"} onClick={() => toggle(key, "executed")} />
                    </TableCell>
                    <TableCell>
                      <NumCell value={c.pending?.value ?? 0} count={c.pending?.count ?? 0} active={activeFilter === "pending"} onClick={() => toggle(key, "pending")} />
                    </TableCell>
                    <TableCell>
                      <NumCell value={c.rejected?.value ?? 0} count={c.rejected?.count ?? 0} active={activeFilter === "rejected"} onClick={() => toggle(key, "rejected")} />
                    </TableCell>
                    <TableCell>
                      <div className="flex flex-col gap-1">
                        <span className="text-sm font-medium tabular-nums">{r > 0 ? `${Math.round((e / r) * 100)}%` : "n/a"}</span>
                        <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
                          <div className="h-full rounded-full bg-primary" style={{ width: `${r > 0 ? Math.min(100, (e / r) * 100) : 0}%` }} />
                        </div>
                      </div>
                    </TableCell>
                  </TableRow>
                  {isOpen ? (
                    <TableRow className="hover:bg-transparent">
                      <TableCell colSpan={6} className="p-0">
                        <Rows rows={c.proposals ?? []} filter={activeFilter ?? "all"} />
                      </TableCell>
                    </TableRow>
                  ) : null}
                </React.Fragment>
              )
            })}
            <TableRow className="bg-muted/30 font-medium hover:bg-muted/30">
              <TableCell>Total</TableCell>
              <TableCell className="text-right tabular-nums">{fmtUsd(recV)}</TableCell>
              <TableCell className="text-right tabular-nums">{fmtUsd(exeV)}</TableCell>
              <TableCell className="text-right tabular-nums">{fmtUsd(pend.value)}</TableCell>
              <TableCell className="text-right tabular-nums">{fmtUsd(rej.value)}</TableCell>
              <TableCell className="tabular-nums">{recV > 0 ? `${Math.round((exeV / recV) * 100)}%` : "n/a"}</TableCell>
            </TableRow>
          </TableBody>
        </Table>
      </Panel>

      {v.basis ? (
        <p className="max-w-4xl text-sm text-muted-foreground">
          <span className="font-medium text-foreground">Basis. </span>
          {v.basis}
        </p>
      ) : null}
    </>
  )
}

export function ValueView() {
  const { site } = useApp()
  const q = useApiQuery("/value", valueSchema, { refetchInterval: 15000 })
  return (
    <Page
      title="Value"
      description={
        <>
          Outcomes that actually happened, next to what the agent recommended. Only proposals that posted and reconciled in SAP and Maximo count as executed.
          {site !== "all" ? " Value is calculated across the whole network." : ""}
        </>
      }
    >
      <Query q={q} skeleton={<div className="flex flex-col gap-4"><Skeleton className="h-24 w-full" /><Skeleton className="h-72 w-full" /><SkeletonRows rows={5} /></div>}>
        {(v) => <ValueScreen v={v} />}
      </Query>
    </Page>
  )
}
