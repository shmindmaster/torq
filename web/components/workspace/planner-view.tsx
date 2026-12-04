"use client"

import * as React from "react"
import Link from "next/link"
import { ChevronRightIcon } from "lucide-react"

import { RecLink } from "@/components/records/record-view"
import { DataGrid, gridColumns } from "@/components/shared/data-grid"
import { EmptyPanel, Query } from "@/components/shared/states"
import { CriticalityBadge } from "@/components/shared/status-badge"
import { DocNumber, Mono } from "@/components/shared/system-badge"
import { PersonaPage, personOf, Stat, StatGrid } from "@/components/workspace/parts"
import { ReadinessBadge, READINESS_LABEL } from "@/components/workspace/readiness"
import { qs } from "@/lib/api/core"
import { useApiQuery } from "@/lib/api/hooks"
import { plannerSchema, type PlannerPart, type PlannerWorkOrder, type PlannerWorkspace } from "@/lib/api/personas"
import { fmtDate, fmtDateTime, titleCase } from "@/lib/fmt"
import { cn } from "@/lib/utils"

const DOCS: Record<string, { label: string; system: string }> = {
  sto: { label: "STO", system: "SAP" },
  delivery: { label: "Delivery", system: "SAP" },
  gr_101: { label: "GR", system: "SAP" },
  mat_311: { label: "311", system: "SAP" },
  pr: { label: "PR", system: "SAP" },
  invuse: { label: "INVUSE", system: "MAXIMO" },
}

const h = gridColumns<PlannerWorkOrder>()

function makeColumns(selected: string | null) {
  return h.columns([
    h.display({
      id: "marker",
      header: "",
      cell: ({ row }) => <ChevronRightIcon className={cn("size-4 text-muted-foreground opacity-0", selected === row.original.wonum && "text-primary opacity-100")} />,
      enableSorting: false,
      enableHiding: false,
    }),
    h.accessor((r) => r.wonum, { id: "wonum", header: "Work order", cell: ({ row }) => <Mono className="font-medium">{row.original.wonum}</Mono> }),
    h.accessor((r) => r.asset?.tag ?? "", {
      id: "asset",
      header: "Asset",
      cell: ({ row }) => {
        const a = row.original.asset
        return a?.tag ? (
          <span className="inline-flex items-center gap-2">
            <Mono>{a.tag}</Mono>
            <CriticalityBadge value={a.criticality} />
          </span>
        ) : (
          "n/a"
        )
      },
    }),
    h.accessor((r) => r.due_date ?? "", {
      id: "due",
      header: "Due",
      cell: ({ row }) => {
        const r = row.original
        return (
          <span className="whitespace-nowrap">
            {r.due_date ? fmtDate(r.due_date) : "n/a"}
            {r.days_to_due !== null && r.days_to_due !== undefined ? <span className="ml-1.5 text-muted-foreground">in {r.days_to_due} d</span> : null}
          </span>
        )
      },
    }),
    h.accessor((r) => ["green", "amber", "red"].indexOf(r.readiness), { id: "readiness", header: "Readiness", cell: ({ row }) => <ReadinessBadge value={row.original.readiness} /> }),
    h.accessor((r) => (r.parts ?? []).filter((p) => p.readiness !== "green").length, {
      id: "parts",
      header: "Parts at risk",
      cell: ({ row }) => {
        const parts = row.original.parts ?? []
        const risk = parts.filter((p) => p.readiness !== "green").length
        return (
          <span className="tabular-nums">
            <span className={cn(risk > 0 && "font-medium text-red-600 dark:text-red-400")}>{risk}</span>
            <span className="text-muted-foreground"> of {parts.length}</span>
          </span>
        )
      },
    }),
    h.display({
      id: "reason",
      header: "Why",
      cell: ({ row }) => <span className="block max-w-[26rem] truncate text-muted-foreground">{row.original.reasons?.[0] ?? "Every part is covered."}</span>,
    }),
  ])
}

function Doc({ k, v }: { k: string; v: unknown }) {
  const def = DOCS[k]
  if (!def || v === null || v === undefined || v === "") return null
  return <DocNumber system={def.system} type={def.label} number={String(v)} />
}

function PartBlock({ part }: { part: PlannerPart }) {
  const inbound = part.inbound ?? []
  const activity = part.agent_activity ?? []
  return (
    <div className="flex flex-col gap-3 p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="min-w-0">
          <RecLink href={`/records/inventory/${encodeURIComponent(part.item)}`}>{part.item}</RecLink>
          <div className="truncate text-sm text-muted-foreground">{part.description || "n/a"}</div>
          {part.place ? <div className="text-xs text-muted-foreground">{part.place}</div> : null}
        </div>
        <ReadinessBadge value={part.readiness} />
      </div>
      <dl className="grid grid-cols-4 gap-2 text-center">
        {(
          [
            ["Needed", part.needed],
            ["On hand", part.on_hand],
            ["Reserved", part.reserved],
            ["Available", part.available],
          ] as const
        ).map(([label, v]) => (
          <div key={label} className="rounded-md bg-muted/50 px-2 py-1.5">
            <dt className="text-[11px] uppercase tracking-wide text-muted-foreground">{label}</dt>
            <dd className={cn("text-base font-semibold tabular-nums", label === "Available" && v < 0 && "text-red-600 dark:text-red-400")}>{v}</dd>
          </div>
        ))}
      </dl>
      {part.reason ? <p className="text-sm">{part.reason}</p> : null}

      {inbound.length ? (
        <div className="flex flex-col gap-1.5">
          <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Inbound</div>
          {inbound.map((m, i) => (
            <div key={`${m.kind}-${m.proposal ?? m.invuse ?? i}`} className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md border px-2.5 py-1.5 text-sm">
              <span className="font-medium">{m.state_text ?? titleCase(m.state)}</span>
              <span className="tabular-nums">{m.qty} units</span>
              <span className="text-muted-foreground">{m.eta ? `ETA ${fmtDate(m.eta)}` : "ETA unknown"}</span>
              {m.from ? <span className="text-muted-foreground">from {m.from}</span> : null}
              {m.approver ? <span className="text-muted-foreground">approver {m.approver}</span> : null}
              {m.proposal ? <RecLink href={`/proposals/${m.proposal}`}>{m.proposal}</RecLink> : null}
              {Object.entries(m.docs ?? {}).map(([k, v]) => (
                <Doc key={k} k={k} v={v} />
              ))}
            </div>
          ))}
        </div>
      ) : null}

      {activity.length ? (
        <div className="flex flex-col gap-1.5">
          <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Agent activity</div>
          <ol className="flex flex-col gap-2 border-l pl-3">
            {activity.map((a, i) => (
              <li key={`${a.ts}-${i}`} className="text-sm">
                <div className="text-xs text-muted-foreground">
                  {a.ts ? fmtDateTime(a.ts) : "n/a"} · {a.actor ?? "n/a"}
                  {a.role ? `, ${a.role}` : ""}
                </div>
                <div>{a.text}</div>
                {a.proposal ? (
                  <Link href={`/proposals/${a.proposal}`} className="text-xs text-primary underline-offset-4 hover:underline">
                    Open proposal {a.proposal}
                  </Link>
                ) : null}
              </li>
            ))}
          </ol>
        </div>
      ) : null}
    </div>
  )
}

function WorkOrderPanel({ wo }: { wo: PlannerWorkOrder }) {
  const parts = wo.parts ?? []
  return (
    <aside className="flex flex-col divide-y rounded-lg border bg-card xl:sticky xl:top-4 xl:max-h-[calc(100vh-6rem)] xl:overflow-y-auto" aria-label={`Details of ${wo.wonum}`}>
      <div className="flex flex-col gap-2 p-4">
        <div className="flex items-center justify-between gap-3">
          <RecLink href={`/records/work-orders/${encodeURIComponent(wo.wonum)}`} className="text-base font-semibold">
            {wo.wonum}
          </RecLink>
          <ReadinessBadge value={wo.readiness} />
        </div>
        <div className="text-sm">{wo.description || "n/a"}</div>
        <div className="flex flex-wrap items-center gap-x-3 gap-y-1 text-sm text-muted-foreground">
          {wo.asset?.tag ? (
            <span className="inline-flex items-center gap-1.5">
              <RecLink href={`/records/assets/${encodeURIComponent(wo.asset.tag)}`}>{wo.asset.tag}</RecLink>
              <CriticalityBadge value={wo.asset.criticality} />
              {wo.asset.description}
            </span>
          ) : null}
          {wo.crew ? <span>{wo.crew}</span> : null}
          {wo.due_date ? <span>Due {fmtDate(wo.due_date)}</span> : null}
        </div>
      </div>
      {parts.length ? parts.map((p, i) => <PartBlock key={`${p.item}-${p.storeroom ?? i}`} part={p} />) : <div className="p-4 text-sm text-muted-foreground">This work order reserves no stocked parts.</div>}
    </aside>
  )
}

function PlannerBody({ d }: { d: PlannerWorkspace }) {
  const orders = d.work_orders
  const [picked, setPicked] = React.useState<string | null>(null)
  const firstRisk = orders.find((w) => w.readiness !== "green") ?? orders[0]
  const selectedId = picked && orders.some((w) => w.wonum === picked) ? picked : (firstRisk?.wonum ?? null)
  const selected = orders.find((w) => w.wonum === selectedId)
  const columns = React.useMemo(() => makeColumns(selectedId), [selectedId])
  const s = d.summary

  return (
    <>
      <StatGrid className="xl:grid-cols-5">
        <Stat label="Work orders" value={s?.work_orders ?? orders.length} hint={d.window ? `${fmtDate(d.window.from)} to ${fmtDate(d.window.to)}` : undefined} />
        <Stat label="Ready" value={s?.green ?? 0} tone="success" hint="Every part covered" />
        <Stat label="At risk" value={s?.amber ?? 0} tone="warning" hint="Cover arrives before the due date" />
        <Stat label="Short" value={s?.red ?? 0} tone="danger" hint="Nothing arrives in time" />
        <Stat label="Parts at risk" value={s?.parts_at_risk ?? 0} hint={`of ${s?.parts ?? 0} reserved parts`} />
      </StatGrid>
      {orders.length ? (
        <div className="grid items-start gap-4 xl:grid-cols-[minmax(0,1fr)_30rem]">
          <DataGrid
            data={orders}
            columns={columns}
            getRowId={(r) => r.wonum}
            urlKey="plan"
            searchPlaceholder="Search work orders"
            searchText={(r) => `${r.wonum} ${r.description ?? ""} ${r.asset?.tag ?? ""} ${r.crew ?? ""} ${(r.reasons ?? []).join(" ")}`}
            facets={[{ id: "readiness", label: "Readiness", value: (r) => r.readiness, display: (v) => READINESS_LABEL[v] ?? v }]}
            initialSort={[{ id: "readiness", desc: true }]}
            onRowClick={(r) => setPicked(r.wonum)}
            dense
          />
          {selected ? <WorkOrderPanel wo={selected} /> : null}
        </div>
      ) : (
        <EmptyPanel title="No work orders due this week" hint="The planner has no active work orders with a due date inside the window." />
      )}
    </>
  )
}

export function PlannerView() {
  const q = useApiQuery(`/personas/planner${qs({ person: personOf("planner") })}`, plannerSchema, { refetchInterval: 10_000 })
  return (
    <PersonaPage
      id="planner"
      title="Planner workspace"
      place={q.data?.place}
      description="Work orders due this week, with material readiness per reserved part, what is on its way and what the agent did."
    >
      <Query q={q}>{(d) => <PlannerBody d={d} />}</Query>
    </PersonaPage>
  )
}
