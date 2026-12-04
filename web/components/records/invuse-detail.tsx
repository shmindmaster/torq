"use client"

import Link from "next/link"
import { ExternalLinkIcon } from "lucide-react"

import { Abbr } from "@/components/shared/abbr"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { MxStatus, proposalTypeLabel, useRouteId } from "@/components/records/bits"
import { defineTable, fmtQty, RecLink, RecordPage, type RecordSpec } from "@/components/records/record-view"
import { StatusBadge } from "@/components/shared/status-badge"
import { DocNumber, Mono } from "@/components/shared/system-badge"
import { useApiQuery } from "@/lib/api/hooks"
import { eamPath, invuseRecordSchema, type InvuseRecord } from "@/lib/api/records"
import { toAppHref } from "@/lib/links"
import { fmtDateTime } from "@/lib/fmt"

type Line = NonNullable<InvuseRecord["lines"]>[number]
type SapDoc = NonNullable<InvuseRecord["sap_documents"]>[number]

function place(site: string | null | undefined, storeroom: string | null | undefined, bin: string | null | undefined) {
  return (
    <span className="inline-flex flex-wrap items-baseline gap-x-1.5">
      {site ? <span className="text-muted-foreground">{site}</span> : null}
      <Mono>{storeroom ?? "n/a"}</Mono>
      {bin ? <span className="text-xs text-muted-foreground">bin {bin}</span> : null}
    </span>
  )
}

function build(r: InvuseRecord): RecordSpec {
  const id = String(r.invusenum)
  const lines = r.lines ?? []
  const docs = r.sap_documents ?? []
  const p = r.proposal

  return {
    kind: "Inventory usage (transfer)",
    title: id,
    subtitle: r.description,
    status: <MxStatus code={r.status} label={r.status_label} />,
    crumbs: [{ label: "Inventory usage", href: "/records/inventory-usage" }, { label: id }],
    header: [
      { label: <Abbr term="INVUSE">Use type</Abbr>, value: r.usetype },
      { label: "Site", value: r.site },
      { label: "From storeroom", value: r.from_storeroom ? <Mono>{r.from_storeroom}</Mono> : null },
      { label: "Scope", value: r.cross_site === null || r.cross_site === undefined ? null : r.cross_site ? "Between sites (plants)" : "Within one site" },
      { label: "Status changed", value: r.status_date ? fmtDateTime(r.status_date) : null },
      { label: "Changed by", value: r.changed_by },
      { label: <Abbr term="XBLNR">Reference (XBLNR)</Abbr>, value: r.xblnr ? <Mono>{r.xblnr}</Mono> : null },
      {
        label: "Agent proposal",
        value: p ? <RecLink href={`/proposals/${p.id}`}>{p.id}</RecLink> : "No proposal is linked to this transfer",
      },
    ],
    tabs: [
      {
        id: "lines",
        label: "Lines",
        count: lines.length,
        sections: [
          {
            type: "table",
            table: defineTable<Line>({
              rows: lines,
              empty: "This usage record has no lines.",
              rowKey: (l, i) => `${l.n ?? i}-${l.item}`,
              columns: [
                { id: "n", header: "Line", cell: (l) => (l.n === null || l.n === undefined ? "n/a" : String(l.n)) },
                { id: "item", header: "Item", cell: (l) => <RecLink href={`/records/inventory/${encodeURIComponent(l.item)}`}>{l.item}</RecLink> },
                { id: "qty", header: "Quantity", align: "right", cell: (l) => fmtQty(l.qty) },
                { id: "from", header: "From", cell: (l) => place(l.from_site, l.from_storeroom, l.from_bin) },
                { id: "to", header: "To", cell: (l) => place(l.to_site, l.to_storeroom, l.to_bin) },
              ],
            }),
          },
        ],
      },
      {
        id: "sap",
        label: "SAP documents",
        count: docs.length,
        sections: [
          {
            type: "table",
            note: (
              <>
                Documents the agent posted in SAP for this transfer. The reference <Abbr term="XBLNR">XBLNR</Abbr> on each posting makes a retry safe.
              </>
            ),
            table: defineTable<SapDoc>({
              rows: docs,
              empty: "No SAP documents are linked to this record. A dry run or an unexecuted proposal posts nothing.",
              rowKey: (d, i) => `${d.type}-${d.number}-${i}`,
              columns: [
                { id: "doc", header: "Document", cell: (d) => <DocNumber system={d.system ?? "SAP"} type={d.type} number={d.number === null || d.number === undefined ? null : String(d.number)} /> },
                { id: "year", header: "Year", cell: (d) => (d.year === null || d.year === undefined ? "n/a" : String(d.year)) },
                { id: "step", header: "Step", cell: (d) => <Mono>{d.step ?? "n/a"}</Mono> },
                { id: "status", header: "Status", cell: (d) => <StatusBadge status={d.reversal ? "reversed" : d.status} /> },
                { id: "reversal", header: "", cell: (d) => (d.reversal ? <Badge variant="destructive">Reversal</Badge> : null) },
                { id: "at", header: "Posted", cell: (d) => (d.ts ? fmtDateTime(d.ts) : "n/a") },
              ],
            }),
          },
        ],
      },
      {
        id: "proposal",
        label: "Proposal",
        sections: [
          p
            ? {
                type: "fields",
                title: "Linked proposal",
                fields: [
                  { label: "Proposal", value: <RecLink href={`/proposals/${p.id}`}>{p.id}</RecLink> },
                  { label: "Type", value: proposalTypeLabel(p.type) },
                  { label: "Item", value: p.item ? <RecLink href={`/records/inventory/${encodeURIComponent(p.item)}`}>{p.item}</RecLink> : null },
                  { label: "Proposal status", value: <StatusBadge status={p.status} /> },
                  { label: "Execution", value: p.execution_status ? <StatusBadge status={p.execution_status} /> : null },
                  { label: "Run mode", value: p.dry_run === null || p.dry_run === undefined ? null : p.dry_run ? "Dry run" : "Real posting" },
                  { label: "Summary", value: p.summary, wide: true },
                  {
                    label: "Open",
                    value: (
                      <span className="inline-flex flex-wrap gap-2">
                        <Button asChild size="sm" variant="outline">
                          <Link href={toAppHref(p.live ?? `/live/${p.id}`)}>
                            <ExternalLinkIcon data-icon="inline-start" />
                            Live execution
                          </Link>
                        </Button>
                        <Button asChild size="sm" variant="outline">
                          <Link href={`/audit?proposal=${encodeURIComponent(p.id)}`}>
                            <ExternalLinkIcon data-icon="inline-start" />
                            Audit trail
                          </Link>
                        </Button>
                      </span>
                    ),
                    wide: true,
                  },
                ],
              }
            : {
                type: "notice",
                notice: {
                  title: "No proposal linked",
                  body: "This usage record was not created by an agent proposal, or its proposal is no longer in the store.",
                },
              },
        ],
      },
    ],
  }
}

export function InvuseDetail() {
  const id = useRouteId()
  const q = useApiQuery(eamPath("invuse", id), invuseRecordSchema)
  return <RecordPage q={q} kind="invuse" id={id} listHref="/records/inventory-usage" listLabel="Inventory usage" build={build} />
}
