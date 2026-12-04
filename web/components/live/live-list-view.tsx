"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { ActivityIcon, ArrowRightIcon } from "lucide-react"

import { DataGrid, gridColumns } from "@/components/shared/data-grid"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { Abbr } from "@/components/shared/abbr"
import { Button } from "@/components/ui/button"
import { isNotFound, liveList, type LiveListItem } from "@/lib/api/live"
import { useApiQuery } from "@/lib/api/hooks"
import { fmtInt, fmtUsd, titleCase } from "@/lib/fmt"
import { PROPOSAL_TYPES } from "@/lib/domain"
import { liveHref, proposalHref } from "@/lib/links"

const h = gridColumns<LiveListItem>()

const columns = h.columns([
  h.accessor((r) => r.id, {
    id: "id",
    header: "Proposal",
    cell: (c) => (
      <Link href={proposalHref(c.getValue())} onClick={(e) => e.stopPropagation()} className="font-mono text-[0.8125rem] underline-offset-4 hover:underline">
        {c.getValue()}
      </Link>
    ),
  }),
  h.accessor((r) => r.item ?? "", { id: "item", header: "Item", cell: (c) => <Mono>{c.getValue()}</Mono> }),
  h.accessor((r) => PROPOSAL_TYPES[r.type ?? ""]?.label ?? titleCase(r.type ?? ""), {
    id: "type",
    header: "Type",
    cell: ({ row }) => (
      <div className="flex flex-col">
        <span>{PROPOSAL_TYPES[row.original.type ?? ""]?.label ?? titleCase(row.original.type ?? "")}</span>
        {row.original.scope ? <span className="text-xs text-muted-foreground">{titleCase(row.original.scope)}</span> : null}
      </div>
    ),
  }),
  h.accessor((r) => r.qty ?? 0, { id: "qty", header: "Qty", cell: (c) => <span className="tabular-nums">{fmtInt(c.getValue())}</span> }),
  h.accessor((r) => r.value ?? 0, { id: "value", header: "Value", cell: (c) => <span className="tabular-nums">{fmtUsd(c.getValue(), true)}</span> }),
  h.accessor((r) => r.status ?? "", { id: "status", header: "Proposal status", cell: (c) => <StatusBadge status={c.getValue()} /> }),
  h.accessor((r) => r.run_state ?? "", { id: "run_state", header: "Run state", cell: (c) => <StatusBadge status={c.getValue()} /> }),
  h.display({
    id: "open",
    header: "",
    cell: ({ row }) => (
      <Button asChild size="sm" variant="ghost" onClick={(e) => e.stopPropagation()}>
        <Link href={liveHref(row.original.id)}>
          Mission control
          <ArrowRightIcon data-icon="inline-end" />
        </Link>
      </Button>
    ),
  }),
])

const RUN_ORDER: Record<string, number> = { running: 0, failed: 1, compensated: 1, completed: 2, dry_run: 2, waiting: 3 }

export function LiveListView() {
  const router = useRouter()
  const q = useApiQuery("/live", liveList, { refetchInterval: 5000 })
  const unavailable = q.isError && isNotFound(q.error)
  return (
    <Page
      title="Live execution"
      description={
        <>
          Every proposal that can run, with its run state. Open one to watch the steps post to <Abbr term="EAM">Maximo</Abbr> and SAP in order, with document numbers, calls and timing.
        </>
      }
    >
      {unavailable ? (
        <EmptyPanel
          icon={<ActivityIcon className="size-6" />}
          title="Live execution is not available on this console"
          hint="The console did not serve /api/live. The live execution routes ship on the onboarding and live branch; start a console build that includes it."
        />
      ) : (
        <Query q={q} isEmpty={(d) => d.proposals.length === 0} empty={<EmptyPanel icon={<ActivityIcon className="size-6" />} title="Nothing to run" hint="There are no runnable proposals. Run a scan to create some." />}>
          {(d) => (
            <DataGrid
              data={[...d.proposals].sort((a, b) => (RUN_ORDER[a.run_state ?? ""] ?? 4) - (RUN_ORDER[b.run_state ?? ""] ?? 4) || b.id.localeCompare(a.id))}
              columns={columns}
              getRowId={(r) => r.id}
              urlKey="lv"
              searchPlaceholder="Search proposal, item"
              searchText={(r) => `${r.id} ${r.item ?? ""} ${r.type ?? ""} ${r.summary ?? ""}`}
              facets={[
                { id: "run", label: "Run state", value: (r) => r.run_state, display: (v) => titleCase(v || "unknown") },
                { id: "status", label: "Status", value: (r) => r.status, display: (v) => titleCase(v || "unknown") },
                { id: "type", label: "Type", value: (r) => r.type, display: (v) => PROPOSAL_TYPES[v]?.label ?? titleCase(v) },
              ]}
              onRowClick={(r) => router.push(liveHref(r.id))}
            />
          )}
        </Query>
      )}
    </Page>
  )
}
