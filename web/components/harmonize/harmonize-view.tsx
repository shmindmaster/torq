"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { toast } from "sonner"
import { GitMergeIcon } from "lucide-react"

import { NewMaterialDialog } from "@/components/harmonize/new-material-dialog"
import { DataGrid, gridColumns } from "@/components/shared/data-grid"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { Abbr } from "@/components/shared/abbr"
import { Progress } from "@/components/ui/progress"
import { harmonizeResponse, isNotFound, toGridRows, type ClusterGridRow, type HarmonizeResponse } from "@/lib/api/harmonize"
import { useApiQuery } from "@/lib/api/hooks"
import { fmtInt, fmtUsd } from "@/lib/fmt"
import { proposalHref } from "@/lib/links"

const h = gridColumns<ClusterGridRow>()

const columns = h.columns([
  h.accessor("id", { header: "Cluster", cell: (c) => <Mono>{c.getValue()}</Mono> }),
  h.accessor("kind", {
    header: "Kind",
    cell: (c) =>
      c.getValue() === "confirmed" ? (
        <StatusBadge status="approved" label="Confirmed" />
      ) : (
        <StatusBadge status="skipped" label="Review only" />
      ),
  }),
  h.accessor("survivor", { header: "Survivor", cell: (c) => (c.getValue() ? <Mono>{c.getValue()}</Mono> : <span className="text-muted-foreground">none</span>) }),
  h.accessor((r) => r.members.length, {
    id: "members",
    header: "Members",
    cell: ({ row }) => (
      <div className="flex flex-col">
        <span className="tabular-nums">{row.original.members.length}</span>
        <span className="max-w-56 truncate font-mono text-xs text-muted-foreground" title={row.original.members.join(", ")}>
          {row.original.members.join(", ")}
        </span>
      </div>
    ),
  }),
  h.accessor((r) => r.plants.join(", "), {
    id: "plants",
    header: "Plants",
    cell: (c) => (c.getValue() ? <Mono>{c.getValue()}</Mono> : <span className="text-muted-foreground">n/a</span>),
  }),
  h.accessor("onHand", { header: "Stock", cell: (c) => <span className="tabular-nums">{fmtInt(c.getValue())}</span> }),
  h.accessor("value", { header: "Value", cell: (c) => <span className="tabular-nums">{fmtUsd(c.getValue(), true)}</span> }),
  h.accessor("duplicateValue", {
    header: "Duplicate value",
    cell: (c) => <span className="font-medium tabular-nums">{fmtUsd(c.getValue(), true)}</span>,
  }),
  h.accessor((r) => r.confidence ?? -1, {
    id: "confidence",
    header: "Confidence",
    cell: ({ row }) => {
      const v = row.original.confidence
      if (v === null) return <span className="text-muted-foreground">n/a</span>
      return (
        <div className="flex w-28 items-center gap-2">
          <Progress value={Math.round(v * 100)} className="h-1.5 flex-1" aria-label={`Confidence ${v}`} />
          <span className="font-mono text-xs tabular-nums">{v.toFixed(2)}</span>
        </div>
      )
    },
  }),
  h.display({
    id: "proposal",
    header: "Merge proposal",
    cell: ({ row }) => {
      const r = row.original
      if (!r.proposal) return <span className="text-muted-foreground">none yet</span>
      return (
        <div className="flex items-center gap-2">
          <Link href={proposalHref(r.proposal)} onClick={(e) => e.stopPropagation()} className="font-mono text-xs underline-offset-4 hover:underline">
            {r.proposal}
          </Link>
          <StatusBadge status={r.proposalStatus} />
        </div>
      )
    },
  }),
])

function Stat({ label, value, hint }: { label: React.ReactNode; value: string; hint?: string }) {
  return (
    <div className="flex flex-col gap-1 px-4 py-3">
      <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</div>
      <div className="text-3xl font-semibold tabular-nums">{value}</div>
      {hint ? <div className="text-xs text-muted-foreground">{hint}</div> : null}
    </div>
  )
}

function Body({ data }: { data: HarmonizeResponse }) {
  const router = useRouter()
  const rows = toGridRows(data.clusters)
  const s = data.summary
  const merged = data.merged ?? []
  return (
    <div className="flex flex-col gap-6">
      <div className="grid grid-cols-2 divide-x rounded-lg border sm:grid-cols-4">
        <Stat label="Confirmed clusters" value={fmtInt(s?.clusters ?? rows.filter((r) => r.kind === "confirmed").length)} hint={s?.review ? `${s.review} more need review` : undefined} />
        <Stat label="Duplicate items" value={fmtInt(s?.duplicate_items)} hint="Would retire into a survivor" />
        <Stat label="Duplicate value" value={fmtUsd(s?.duplicate_value ?? 0)} hint="Stock value held under duplicates" />
        <Stat label="Merged" value={fmtInt(s?.merged ?? merged.length)} hint={data.as_of ? `As of ${data.as_of}` : undefined} />
      </div>

      <DataGrid
        data={rows}
        columns={columns}
        getRowId={(r) => r.id}
        urlKey="hz"
        searchPlaceholder="Search cluster, item number"
        searchText={(r) => `${r.id} ${r.survivor} ${r.members.join(" ")} ${r.proposal ?? ""}`}
        initialSort={[{ id: "duplicateValue", desc: true }]}
        facets={[
          { id: "kind", label: "Kind", value: (r) => r.kind, display: (v) => (v === "confirmed" ? "Confirmed" : "Review only") },
          { id: "proposal", label: "Proposal", value: (r) => r.proposalStatus ?? "none", display: (v) => (v === "none" ? "No proposal" : v) },
        ]}
        onRowClick={(r) => {
          if (r.kind !== "confirmed") {
            toast.info("Review-only cluster", { description: "Only attribute evidence links these items. There is nothing to merge." })
            return
          }
          router.push(`/harmonize/${encodeURIComponent(r.id)}`)
        }}
        emptyMessage="No duplicate clusters found."
      />

      {merged.length ? (
        <section className="flex flex-col gap-2">
          <h2 className="text-base font-semibold">Merged</h2>
          <div className="overflow-hidden rounded-lg border">
            <table className="w-full text-sm">
              <thead className="bg-muted/50 text-xs uppercase tracking-wide text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 text-left font-medium">Proposal</th>
                  <th className="px-3 py-2 text-left font-medium">Survivor</th>
                  <th className="px-3 py-2 text-left font-medium">Retired</th>
                  <th className="px-3 py-2 text-right font-medium">Qty moved</th>
                  <th className="px-3 py-2 text-right font-medium">Value</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {merged.map((m) => (
                  <tr key={m.proposal}>
                    <td className="px-3 py-2">
                      <Link href={proposalHref(m.proposal)} className="font-mono text-sm underline-offset-4 hover:underline">
                        {m.proposal}
                      </Link>
                    </td>
                    <td className="px-3 py-2">{m.survivor ? <Mono>{m.survivor}</Mono> : null}</td>
                    <td className="px-3 py-2 font-mono text-xs">{(m.retired ?? []).join(", ")}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{fmtInt(m.qty)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{fmtUsd(m.value ?? 0, true)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ) : null}
    </div>
  )
}

export function HarmonizeView() {
  const q = useApiQuery("/harmonize", harmonizeResponse)
  const unavailable = q.isError && isNotFound(q.error)
  return (
    <Page
      title="Harmonize"
      description={
        <>
          Duplicate materials grouped by evidence: exact <Abbr term="MPN" />, normalized part number, interchange and attributes with <Abbr term="UNSPSC" />. A confirmed cluster becomes one merge posted as <Abbr term="309" />.
        </>
      }
      actions={<NewMaterialDialog />}
    >
      {unavailable ? (
        <EmptyPanel icon={<GitMergeIcon className="size-6" />} title="Harmonize is not available" hint="This console does not serve /api/harmonize. Update the console to the current build." />
      ) : (
        <Query q={q} isEmpty={(d) => d.clusters.length === 0 && (d.merged ?? []).length === 0} empty={<EmptyPanel title="No duplicate clusters" hint="The scan found no duplicate materials. Run a scan on the Proposals page to refresh." />}>
          {(d) => <Body data={d} />}
        </Query>
      )}
    </Page>
  )
}

