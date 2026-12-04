"use client"

import * as React from "react"
import { useRouter } from "next/navigation"
import { ExternalLinkIcon, RefreshCwIcon } from "lucide-react"
import { toast } from "sonner"

import { PlaceStrip, PolicyBadge, RiskMeter, TypeCell } from "@/components/proposals/badges"
import { Page } from "@/components/shared/page-header"
import { DataGrid, gridColumns, type Facet } from "@/components/shared/data-grid"
import { Query, SkeletonRows } from "@/components/shared/states"
import { CriticalityBadge, StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { useApp } from "@/components/shell/providers"
import { Button } from "@/components/ui/button"
import { PROPOSAL_TYPES, STATUS } from "@/lib/domain"
import { fmtInt, fmtUsd, titleCase } from "@/lib/fmt"
import { useApiMutation, useApiQuery } from "@/lib/api/hooks"
import { POLICY_LABEL, inSite, isAwaiting, policyRoute, proposalsSchema, type Proposal } from "@/lib/api/proposals"

const h = gridColumns<Proposal>()

const columns = h.columns([
  h.accessor((r) => r.status, {
    id: "status",
    header: "Status",
    cell: ({ row }) => <StatusBadge status={row.original.status} />,
  }),
  h.accessor((r) => r.id, {
    id: "id",
    header: "Proposal",
    cell: ({ row }) => <Mono>{row.original.id}</Mono>,
  }),
  h.accessor((r) => r.type, {
    id: "type",
    header: "Type",
    cell: ({ row }) => <TypeCell proposal={row.original} />,
  }),
  h.accessor((r) => r.item ?? "", {
    id: "item",
    header: "Item",
    cell: ({ row }) => (
      <div className="flex flex-col leading-tight">
        <Mono className="font-medium">{row.original.item ?? "n/a"}</Mono>
        <span className="max-w-60 truncate text-xs text-muted-foreground">{row.original.description}</span>
      </div>
    ),
  }),
  h.accessor((r) => r.criticality ?? "", {
    id: "criticality",
    header: "Crit.",
    cell: ({ row }) => <CriticalityBadge value={row.original.criticality} />,
  }),
  h.accessor((r) => r.qty ?? 0, {
    id: "qty",
    header: "Qty",
    cell: ({ row }) => (
      <div className="text-right tabular-nums">
        {fmtInt(row.original.qty)} <span className="text-xs text-muted-foreground">{row.original.uom}</span>
      </div>
    ),
  }),
  h.accessor((r) => r.value ?? 0, {
    id: "value",
    header: "Value",
    cell: ({ row }) => <div className="text-right font-medium tabular-nums">{fmtUsd(row.original.value)}</div>,
  }),
  h.display({
    id: "route",
    header: "From to",
    cell: ({ row }) => <PlaceStrip proposal={row.original} />,
  }),
  h.accessor((r) => r.risk?.score ?? 0, {
    id: "risk",
    header: "Risk",
    cell: ({ row }) => <RiskMeter score={row.original.risk?.score} level={row.original.risk?.level} />,
  }),
  h.accessor((r) => policyRoute(r), {
    id: "policy",
    header: "Policy",
    cell: ({ row }) => <PolicyBadge proposal={row.original} />,
  }),
  h.accessor((r) => r.approval?.approver?.name ?? "", {
    id: "approver",
    header: "Approver",
    cell: ({ row }) => <span className="whitespace-nowrap text-muted-foreground">{row.original.approval?.approver?.name ?? "n/a"}</span>,
  }),
])

const facets: Facet<Proposal>[] = [
  { id: "status", label: "Status", value: (p) => p.status, display: (v) => STATUS[v]?.label ?? titleCase(v) },
  { id: "type", label: "Type", value: (p) => p.type, display: (v) => PROPOSAL_TYPES[v]?.label ?? titleCase(v) },
  { id: "crit", label: "Criticality", value: (p) => p.criticality, display: (v) => `Criticality ${v}` },
  { id: "scope", label: "Scope", value: (p) => p.scope, display: (v) => titleCase(v) },
  { id: "policy", label: "Policy", value: (p) => policyRoute(p), display: (v) => POLICY_LABEL[v as keyof typeof POLICY_LABEL] ?? v },
]

function searchText(p: Proposal) {
  return [p.id, p.item, p.description, p.type, p.status, p.mpn, p.manufacturer, p.approval?.approver?.name, p.summary].filter(Boolean).join(" ")
}

const MAX_OPEN = 8

function Stat({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex flex-col rounded-lg border bg-card px-3 py-2">
      <span className="text-xs text-muted-foreground">{label}</span>
      <span className="text-xl font-semibold tabular-nums">{fmtInt(value)}</span>
    </div>
  )
}

export function ProposalsView() {
  const router = useRouter()
  const { site } = useApp()
  const q = useApiQuery("/proposals", proposalsSchema, { refetchInterval: 10000 })
  const rescan = useApiMutation("/scan", proposalsSchema, ["/proposals", "/exceptions", "/overview", "/audit", "/value", "/analyze"])

  const rows = React.useMemo(() => (q.data?.proposals ?? []).filter((p) => inSite(p, site)), [q.data, site])
  const count = (f: (p: Proposal) => boolean) => rows.filter(f).length

  return (
    <Page
      title="Proposals"
      description="Everything the agent recommends. Each proposal is approved, rejected or executed on its own, with the policy rule and the evidence beside it."
      actions={
        <Button
          variant="outline"
          size="sm"
          disabled={rescan.isPending}
          onClick={() =>
            rescan.mutate(
              {},
              {
                onSuccess: () => toast.success("Scan finished. Proposals are up to date."),
                onError: (e) => toast.error(`Scan failed: ${e.message}`),
              }
            )
          }
        >
          <RefreshCwIcon data-icon="inline-start" className={rescan.isPending ? "animate-spin" : undefined} />
          Rescan
        </Button>
      }
    >
      <Query q={q} skeleton={<SkeletonRows rows={10} />}>
        {() => (
          <>
            <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 xl:grid-cols-6">
              <Stat label="Proposals" value={rows.length} />
              <Stat label="Awaiting approval" value={count(isAwaiting)} />
              <Stat label="Auto-approvable" value={count((p) => policyRoute(p) === "auto" && isAwaiting(p))} />
              <Stat label="Approved or running" value={count((p) => ["approved", "executing", "dry_run_done"].includes(p.status))} />
              <Stat label="Executed" value={count((p) => p.status === "executed")} />
              <Stat label="Rejected or failed" value={count((p) => ["rejected", "failed", "compensated", "blocked"].includes(p.status))} />
            </div>
            <DataGrid
              data={rows}
              columns={columns}
              getRowId={(p) => p.id}
              onRowClick={(p) => router.push(`/proposals/${p.id}`)}
              searchText={searchText}
              searchPlaceholder="Search item, proposal, approver"
              facets={facets}
              urlKey="p"
              pageSize={15}
              initialSort={[{ id: "risk", desc: true }]}
              selectable
              bulkActions={(selected, clear) => (
                <>
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => {
                      selected.slice(0, MAX_OPEN).forEach((p) => window.open(`/proposals/${p.id}`, "_blank", "noopener"))
                      if (selected.length > MAX_OPEN) toast.message(`Opened the first ${MAX_OPEN}. Approval is per proposal, so there is no bulk approve.`)
                      clear()
                    }}
                  >
                    <ExternalLinkIcon data-icon="inline-start" />
                    Open in tabs
                  </Button>
                  <span className="text-xs text-muted-foreground">Approval is decided per proposal. There is no bulk approve.</span>
                </>
              )}
              emptyMessage="No proposals match these filters."
            />
          </>
        )}
      </Query>
    </Page>
  )
}
