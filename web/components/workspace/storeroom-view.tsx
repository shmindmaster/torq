"use client"

import { useRouter } from "next/navigation"
import { PackageCheckIcon } from "lucide-react"
import { toast } from "sonner"
import type { z } from "zod"

import { Abbr } from "@/components/shared/abbr"
import { RecLink } from "@/components/records/record-view"
import { DataGrid, gridColumns } from "@/components/shared/data-grid"
import { EmptyPanel, Query } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { DocNumber, Mono } from "@/components/shared/system-badge"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog"
import { Button } from "@/components/ui/button"
import { Panel, PersonaPage, personOf, Stat, StatGrid } from "@/components/workspace/parts"
import { qs } from "@/lib/api/core"
import { useApiMutation, useApiQuery } from "@/lib/api/hooks"
import { confirmResultSchema, storeroomSchema, type PickLine, type StoreroomInbound } from "@/lib/api/personas"
import { fmtDate } from "@/lib/fmt"
import { cn } from "@/lib/utils"

type ConfirmBody = { id: string; person: string }
type ConfirmResult = z.infer<typeof confirmResultSchema>

function ConfirmShip({ line }: { line: PickLine }) {
  const m = useApiMutation<ConfirmBody, ConfirmResult>(
    (b) => `/personas/storeroom/${encodeURIComponent(b.id)}/confirm`,
    confirmResultSchema,
    ["/personas", "/proposals", "/overview"]
  )
  async function run() {
    try {
      await m.mutateAsync({ id: line.proposal, person: personOf("storeroom") })
      toast.success(`Shipment confirmed for ${line.item}`, { description: "SAP and Maximo documents are posted. They appear on this line." })
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "The shipment could not be confirmed")
    }
  }
  if (!line.can_confirm) return null
  return (
    <AlertDialog>
      <AlertDialogTrigger asChild>
        <Button size="sm" disabled={m.isPending}>
          <PackageCheckIcon data-icon="inline-start" />
          Confirm shipped
        </Button>
      </AlertDialogTrigger>
      <AlertDialogContent>
        <AlertDialogHeader>
          <AlertDialogTitle>Confirm picked and shipped</AlertDialogTitle>
          <AlertDialogDescription>
            {line.qty} x {line.item} from bin {line.bin || "n/a"}, {line.from_place ?? "n/a"} to {line.to_place ?? "n/a"}. Confirming posts the documents in SAP and Maximo and cannot be taken back from this screen.
          </AlertDialogDescription>
        </AlertDialogHeader>
        <AlertDialogFooter>
          <AlertDialogCancel>Cancel</AlertDialogCancel>
          <AlertDialogAction onClick={() => void run()}>Confirm shipped</AlertDialogAction>
        </AlertDialogFooter>
      </AlertDialogContent>
    </AlertDialog>
  )
}

const DOC_KEYS: { key: keyof PickLine; label: string; system: string }[] = [
  { key: "sto", label: "STO", system: "SAP" },
  { key: "delivery", label: "Delivery", system: "SAP" },
  { key: "gi_641", label: "GI 641", system: "SAP" },
  { key: "gr_101", label: "GR 101", system: "SAP" },
  { key: "mat_311", label: "311", system: "SAP" },
  { key: "invuse", label: "INVUSE", system: "MAXIMO" },
]

const pick = gridColumns<PickLine>()

const pickColumns = pick.columns([
  pick.accessor((r) => r.proposal, { id: "proposal", header: "Proposal", cell: ({ row }) => <RecLink href={`/proposals/${row.original.proposal}`}>{row.original.proposal}</RecLink> }),
  pick.accessor((r) => r.item, {
    id: "item",
    header: "Item",
    cell: ({ row }) => (
      <div className="min-w-0">
        <RecLink href={`/records/inventory/${encodeURIComponent(row.original.item)}`}>{row.original.item}</RecLink>
        <div className="max-w-[18rem] truncate text-xs text-muted-foreground">{row.original.description}</div>
      </div>
    ),
  }),
  pick.accessor((r) => r.qty, { id: "qty", header: "Qty", cell: ({ row }) => <span className="font-semibold tabular-nums">{row.original.qty} <span className="font-normal text-muted-foreground">{row.original.uom ?? ""}</span></span> }),
  pick.accessor((r) => r.bin ?? "", { id: "bin", header: "Bin", cell: ({ row }) => (row.original.bin ? <Mono className="text-base font-semibold">{row.original.bin}</Mono> : "n/a") }),
  pick.display({
    id: "route",
    header: "Route",
    cell: ({ row }) => (
      <div className="text-sm">
        <div>
          {row.original.from_place ?? "n/a"} <span className="text-muted-foreground">to</span> {row.original.to_place ?? "n/a"}
        </div>
        <div className="text-xs text-muted-foreground">{row.original.mode_text}</div>
      </div>
    ),
  }),
  pick.accessor((r) => r.status, {
    id: "status",
    header: "Status",
    cell: ({ row }) => (
      <div className="flex flex-col gap-1">
        <StatusBadge status={row.original.status} />
        <span className="max-w-[16rem] text-xs text-muted-foreground">{row.original.status_text}</span>
      </div>
    ),
  }),
  pick.accessor((r) => r.due_in_days ?? 9999, {
    id: "due",
    header: "Work order",
    cell: ({ row }) => {
      const r = row.original
      return r.wonum ? (
        <span className="whitespace-nowrap" onClick={(e) => e.stopPropagation()}>
          <RecLink href={`/records/work-orders/${encodeURIComponent(r.wonum)}`}>{r.wonum}</RecLink>
          {r.due_in_days !== null && r.due_in_days !== undefined ? (
            <span className={cn("ml-1.5 text-muted-foreground", r.due_in_days <= 2 && "font-medium text-red-600 dark:text-red-400")}>due in {r.due_in_days} d</span>
          ) : null}
        </span>
      ) : (
        "n/a"
      )
    },
  }),
  pick.display({
    id: "documents",
    header: "Documents",
    cell: ({ row }) => {
      const r = row.original
      const docs = DOC_KEYS.filter((d) => r[d.key] !== null && r[d.key] !== undefined && r[d.key] !== "")
      const files = r.documents ?? []
      if (!docs.length && !files.length) return <span className="text-xs text-muted-foreground">{r.delivery_note ?? "After shipment"}</span>
      return (
        <div className="flex flex-col gap-1" onClick={(e) => e.stopPropagation()}>
          {docs.map((d) => (
            <DocNumber key={d.key} system={d.system} type={d.label} number={String(r[d.key])} />
          ))}
          {files.length ? (
            <span className="flex flex-wrap gap-x-3 text-xs">
              {files.map((f) => (
                <a key={f.name} href={f.url} target="_blank" rel="noreferrer" className="text-primary underline-offset-4 hover:underline">
                  {f.title ?? f.name}
                </a>
              ))}
            </span>
          ) : null}
        </div>
      )
    },
  }),
  pick.display({ id: "action", header: "", cell: ({ row }) => <div onClick={(e) => e.stopPropagation()}><ConfirmShip line={row.original} /></div>, enableHiding: false }),
])

const inbound = gridColumns<StoreroomInbound>()

const inboundColumns = inbound.columns([
  inbound.accessor((r) => r.state_text ?? r.kind, { id: "state", header: "State", cell: ({ row }) => row.original.state_text ?? row.original.kind }),
  inbound.accessor((r) => r.item, {
    id: "item",
    header: "Item",
    cell: ({ row }) => (
      <div className="min-w-0">
        <RecLink href={`/records/inventory/${encodeURIComponent(row.original.item)}`}>{row.original.item}</RecLink>
        <div className="max-w-[18rem] truncate text-xs text-muted-foreground">{row.original.description}</div>
      </div>
    ),
  }),
  inbound.accessor((r) => r.qty, { id: "qty", header: "Qty", cell: ({ row }) => <span className="tabular-nums">{row.original.qty}</span> }),
  inbound.accessor((r) => r.eta ?? "", { id: "eta", header: "ETA", cell: ({ row }) => (row.original.eta ? fmtDate(row.original.eta) : "n/a") }),
  inbound.accessor((r) => String(r.reference ?? ""), {
    id: "reference",
    header: "Reference",
    cell: ({ row }) => <DocNumber system={row.original.system} number={row.original.reference === null || row.original.reference === undefined ? null : String(row.original.reference)} />,
  }),
  inbound.accessor((r) => r.from_place ?? "", { id: "from", header: "From", cell: ({ row }) => row.original.from_place || "n/a" }),
  inbound.accessor((r) => r.to_place ?? "", { id: "to", header: "To", cell: ({ row }) => row.original.to_place || "n/a" }),
])

export function StoreroomView() {
  const router = useRouter()
  const q = useApiQuery(`/personas/storeroom${qs({ person: personOf("storeroom") })}`, storeroomSchema, { refetchInterval: 10_000 })
  return (
    <PersonaPage
      id="storeroom"
      title="Storeroom workspace"
      place={q.data?.place}
      description="Pick and ship approved transfers, and see the receipts expected at your plant."
    >
      <Query q={q}>
        {(d) => (
          <>
            <StatGrid>
              <Stat label="Ready to ship" value={d.summary.ready} tone={d.summary.ready > 0 ? "success" : undefined} hint="Approved, waiting for your confirmation" />
              <Stat label="Waiting for approval" value={d.summary.waiting} hint="Not pickable yet" />
              <Stat label="Shipped" value={d.summary.shipped} hint="Executed in the last 7 days" />
              <Stat label="Inbound" value={d.summary.inbound} hint="Receipts expected at this plant" />
            </StatGrid>
            <Panel
              title="Pick list"
              description={
                <>
                  Confirming a shipment posts the stock transport order, delivery, goods issue <Abbr term="641">641</Abbr> and goods receipt <Abbr term="101">101</Abbr> in SAP and the <Abbr term="INVUSE">INVUSE</Abbr> in Maximo.
                </>
              }
            >
              {d.pick_list.length ? (
                <DataGrid
                  data={d.pick_list}
                  columns={pickColumns}
                  getRowId={(r) => r.proposal}
                  urlKey="pick"
                  searchPlaceholder="Search the pick list"
                  searchText={(r) => `${r.proposal} ${r.item} ${r.description ?? ""} ${r.bin ?? ""} ${r.wonum ?? ""}`}
                  facets={[{ id: "status", label: "Status", value: (r) => r.status }]}
                  onRowClick={(r) => router.push(`/proposals/${r.proposal}`)}
                />
              ) : (
                <EmptyPanel title="Nothing to pick" hint="No transfer leaves this plant right now." />
              )}
            </Panel>
            <Panel title="Inbound receipts" description="Transfers in transit, transfers still to ship from another plant, and requisitions raised in SAP.">
              {d.inbound.length ? (
                <DataGrid data={d.inbound} columns={inboundColumns} urlKey="inb" searchPlaceholder="Search receipts" pageSize={10} />
              ) : (
                <EmptyPanel title="No receipts expected" hint="Nothing is inbound for this plant." />
              )}
            </Panel>
          </>
        )}
      </Query>
    </PersonaPage>
  )
}
