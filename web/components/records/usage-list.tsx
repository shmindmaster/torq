"use client"

import { useRouter } from "next/navigation"

import { Abbr } from "@/components/shared/abbr"
import { OpenRecord } from "@/components/records/open-record"
import { RecLink } from "@/components/records/record-view"
import { DataGrid, gridColumns } from "@/components/shared/data-grid"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, ErrorPanel, SkeletonRows } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { Badge } from "@/components/ui/badge"
import { useApiQuery } from "@/lib/api/hooks"
import { qs } from "@/lib/api/core"
import { storeroomSchema } from "@/lib/api/personas"
import { buildUsageRows, proposalsForUsageSchema, type UsageRow } from "@/lib/api/records"
import { profileSchema } from "@/lib/api/settings"
import { PERSONAS } from "@/lib/domain"
import { fmtDate } from "@/lib/fmt"

const STOREROOM_PERSON = PERSONAS.find((p) => p.id === "storeroom")?.person ?? "Luis Ortega"

const h = gridColumns<UsageRow>()

const columns = h.columns([
  h.accessor((r) => r.invusenum, { id: "invuse", header: "Usage record", cell: ({ row }) => <Mono className="font-medium text-primary">{row.original.invusenum}</Mono> }),
  h.accessor((r) => r.item, { id: "item", header: "Item", cell: ({ row }) => (row.original.item ? <Mono>{row.original.item}</Mono> : "n/a") }),
  h.accessor((r) => r.qty ?? 0, { id: "qty", header: "Qty", cell: ({ row }) => <span className="tabular-nums">{row.original.qty ?? "n/a"}</span> }),
  h.accessor((r) => r.from, { id: "from", header: "From", cell: ({ row }) => row.original.from || "n/a" }),
  h.accessor((r) => r.to, { id: "to", header: "To", cell: ({ row }) => row.original.to || "n/a" }),
  h.accessor((r) => r.source, {
    id: "source",
    header: "State",
    cell: ({ row }) => (row.original.source === "In transit" ? <Badge variant="outline">In transit{row.original.eta ? `, due ${fmtDate(row.original.eta)}` : ""}</Badge> : <Badge variant="secondary">Executed transfer</Badge>),
  }),
  h.accessor((r) => r.proposal ?? "", {
    id: "proposal",
    header: "Proposal",
    cell: ({ row }) =>
      row.original.proposal ? (
        <span className="inline-flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
          <RecLink href={`/proposals/${row.original.proposal}`}>{row.original.proposal}</RecLink>
          {row.original.proposalStatus ? <StatusBadge status={row.original.proposalStatus} /> : null}
        </span>
      ) : (
        "n/a"
      ),
  }),
])

export function UsageList() {
  const router = useRouter()
  const proposals = useApiQuery("/proposals", proposalsForUsageSchema, { refetchInterval: 15_000 })
  const storeroom = useApiQuery(`/personas/storeroom${qs({ person: STOREROOM_PERSON })}`, storeroomSchema, { refetchInterval: 15_000 })
  const profile = useApiQuery("/profile", profileSchema)

  let body: React.ReactNode
  if (proposals.isPending || profile.isPending) {
    body = <SkeletonRows />
  } else if (proposals.isError) {
    body = <ErrorPanel error={proposals.error} onRetry={() => proposals.refetch()} />
  } else {
    // The storeroom workspace and profile only enrich the list; the list still renders without them.
    const rows = buildUsageRows(proposals.data, storeroom.data, profile.data)
    body = rows.length ? (
      <DataGrid
        data={rows}
        columns={columns}
        getRowId={(r) => r.invusenum}
        urlKey="use"
        searchPlaceholder="Search usage records"
        searchText={(r) => `${r.invusenum} ${r.item} ${r.from} ${r.to} ${r.proposal ?? ""}`}
        facets={[{ id: "state", label: "State", value: (r) => r.source }]}
        onRowClick={(r) => router.push(`/records/inventory-usage/${encodeURIComponent(r.invusenum)}`)}
      />
    ) : (
      <EmptyPanel
        title="No inventory usage records yet"
        hint="A usage record exists once the agent executes a transfer or a transfer is in transit. Approve and ship a transfer to create one."
      />
    )
  }

  return (
    <Page
      title="Inventory usage"
      description={
        <>
          Maximo <Abbr term="INVUSE">inventory usage</Abbr> records: the Maximo side of every transfer the agent executed, plus transfers in transit. Open any other record by its number.
        </>
      }
      actions={<OpenRecord basePath="/records/inventory-usage" placeholder="T1108" label="Open usage record by number" />}
    >
      {body}
    </Page>
  )
}
