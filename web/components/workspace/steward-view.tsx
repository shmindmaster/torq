"use client"

import * as React from "react"
import { useRouter } from "next/navigation"

import { Abbr } from "@/components/shared/abbr"
import { RecLink } from "@/components/records/record-view"
import { DataGrid, gridColumns } from "@/components/shared/data-grid"
import { EmptyPanel, ErrorPanel, Query } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Spinner } from "@/components/ui/spinner"
import { Panel, PersonaPage, personOf, Stat, StatGrid } from "@/components/workspace/parts"
import { qs } from "@/lib/api/core"
import { useApiMutation, useApiQuery } from "@/lib/api/hooks"
import {
  checkResultSchema,
  stewardSchema,
  type CheckBody,
  type CheckResult,
  type ClusterRow,
} from "@/lib/api/personas"
import { fmtDateTime, fmtInt, fmtPct, fmtUsd, titleCase } from "@/lib/fmt"

const GATE: Record<string, { status: string; label: string; text: string }> = {
  block: { status: "blocked", label: "Block", text: "A matching material already exists. Use it instead of creating a new one." },
  warn: { status: "pending", label: "Warn", text: "Similar materials exist. The request goes to the steward for review." },
  allow: { status: "ok", label: "Allow", text: "No similar material found. The request can be created." },
}

const EMPTY_FORM: CheckBody = { description: "", manufacturer: "", mpn: "", unspsc: "" }

function CreateGate() {
  const [form, setForm] = React.useState<CheckBody>(EMPTY_FORM)
  const { mutate, reset, data, error, isPending } = useApiMutation<CheckBody, CheckResult>("/personas/steward/check", checkResultSchema, [])

  // The gate is read-only and not audited, so it can run while the requester types.
  React.useEffect(() => {
    if (!form.description.trim()) {
      reset()
      return
    }
    const t = setTimeout(() => mutate(form), 400)
    return () => clearTimeout(t)
  }, [form, mutate, reset])

  const field = (key: keyof CheckBody, label: React.ReactNode, placeholder: string) => (
    <div className="grid gap-1.5">
      <Label htmlFor={`gate-${key}`}>{label}</Label>
      <Input id={`gate-${key}`} value={form[key]} onChange={(e) => setForm((f) => ({ ...f, [key]: e.target.value }))} placeholder={placeholder} autoComplete="off" />
    </div>
  )
  const gate = data ? (GATE[data.decision] ?? { status: "skipped", label: titleCase(data.decision), text: "" }) : null

  return (
    <div className="flex flex-col gap-4 rounded-lg border bg-card p-4">
      <div className="grid gap-3 sm:grid-cols-2">
        <div className="sm:col-span-2">{field("description", "Description", "For example BEARING 25X52X15 2RS")}</div>
        {field("manufacturer", "Manufacturer", "Optional")}
        {field("mpn", <Abbr term="MPN">Manufacturer part number</Abbr>, "Optional")}
        {field("unspsc", <Abbr term="UNSPSC">UNSPSC code</Abbr>, "Optional")}
      </div>
      <div aria-live="polite" className="min-h-24">
        {!form.description.trim() ? (
          <p className="text-sm text-muted-foreground">Type a description. The check runs as you type and posts nothing.</p>
        ) : isPending && !data ? (
          <div className="flex items-center gap-2 text-sm text-muted-foreground">
            <Spinner /> Checking the item master
          </div>
        ) : error ? (
          <ErrorPanel error={error} className="py-6" />
        ) : data && gate ? (
          <div className="flex flex-col gap-3">
            <div className="flex flex-wrap items-center gap-3">
              <StatusBadge status={gate.status} label={gate.label} />
              <span className="text-sm">{gate.text}</span>
              {isPending ? <Spinner className="size-3.5" /> : null}
            </div>
            {data.use_instead ? (
              <div className="text-sm">
                Use instead: <RecLink href={`/records/inventory/${encodeURIComponent(data.use_instead)}`}>{data.use_instead}</RecLink>
              </div>
            ) : null}
            {(data.reasons ?? []).length ? (
              <ul className="flex list-disc flex-col gap-1 pl-5 text-sm text-muted-foreground">
                {(data.reasons ?? []).map((r, i) => (
                  <li key={i}>{r}</li>
                ))}
              </ul>
            ) : null}
            {(data.matches ?? []).length ? (
              <div className="overflow-hidden rounded-md border">
                {(data.matches ?? []).map((m) => (
                  <div key={m.itemnum} className="flex flex-wrap items-center gap-x-4 gap-y-1 border-b px-3 py-2 text-sm last:border-b-0">
                    <RecLink href={`/records/inventory/${encodeURIComponent(m.itemnum)}`}>{m.itemnum}</RecLink>
                    {m.score !== null && m.score !== undefined ? <span className="tabular-nums text-muted-foreground">match {fmtPct(m.score * 100)}</span> : null}
                    {m.on_hand !== null && m.on_hand !== undefined ? <span className="tabular-nums text-muted-foreground">{m.on_hand} on hand</span> : null}
                    <span className="text-muted-foreground">{(m.evidence ?? []).join("; ")}</span>
                  </div>
                ))}
              </div>
            ) : null}
          </div>
        ) : null}
      </div>
    </div>
  )
}

const h = gridColumns<ClusterRow>()

const clusterColumns = h.columns([
  h.accessor((r) => r.id, { id: "cluster", header: "Cluster", cell: ({ row }) => <Mono className="font-medium text-primary">{row.original.id}</Mono> }),
  h.accessor((r) => r.survivor ?? "", { id: "survivor", header: "Proposed survivor", cell: ({ row }) => (row.original.survivor ? <Mono>{row.original.survivor}</Mono> : "n/a") }),
  h.accessor((r) => (r.retire ?? []).length, {
    id: "retire",
    header: "Retire",
    cell: ({ row }) => <span className="text-sm">{(row.original.retire ?? []).join(", ") || "none"}</span>,
  }),
  h.accessor((r) => (r.review ?? []).length, {
    id: "review",
    header: "Needs review",
    cell: ({ row }) => <span className="text-sm text-muted-foreground">{(row.original.review ?? []).join(", ") || "none"}</span>,
  }),
  h.accessor((r) => r.confidence ?? 0, { id: "confidence", header: "Confidence", cell: ({ row }) => (row.original.confidence === null || row.original.confidence === undefined ? "n/a" : fmtPct(row.original.confidence * 100)) }),
  h.accessor((r) => r.on_hand ?? 0, { id: "onhand", header: "On hand", cell: ({ row }) => <span className="tabular-nums">{fmtInt(row.original.on_hand)}</span> }),
  h.accessor((r) => r.duplicate_value ?? 0, { id: "dupvalue", header: "Duplicate value", cell: ({ row }) => <span className="tabular-nums">{fmtUsd(row.original.duplicate_value)}</span> }),
  h.accessor((r) => r.proposal_status ?? "", {
    id: "proposal",
    header: "Merge proposal",
    cell: ({ row }) =>
      row.original.proposal ? (
        <span className="inline-flex items-center gap-2" onClick={(e) => e.stopPropagation()}>
          <RecLink href={`/proposals/${row.original.proposal}`}>{row.original.proposal}</RecLink>
          <StatusBadge status={row.original.proposal_status} />
        </span>
      ) : (
        <span className="text-muted-foreground">Not submitted</span>
      ),
  }),
])

export function StewardView() {
  const router = useRouter()
  const q = useApiQuery(`/personas/steward${qs({ person: personOf("steward") })}`, stewardSchema, { refetchInterval: 15_000 })
  return (
    <PersonaPage
      id="steward"
      title="Steward workbench"
      description={
        <>
          Duplicate clusters to review, new material requests, and the create gate that stops duplicates before they enter the item master. Merges post a <Abbr term="309">309</Abbr> transfer.
        </>
      }
    >
      <Query q={q}>
        {(d) => {
          const requests = d.requests ?? []
          return (
            <>
              <StatGrid>
                <Stat label="Clusters" value={d.summary?.clusters ?? d.clusters.length} hint="Duplicate groups found" />
                <Stat label="Duplicate value" value={fmtUsd(d.summary?.duplicate_value ?? 0)} hint="Stock value on duplicate numbers" />
                <Stat label="Merged" value={(d.merged ?? []).length} hint="Clusters already consolidated" />
                <Stat label="Material requests" value={requests.length} hint="Recent requests through the gate" />
              </StatGrid>
              <Panel title="Duplicate clusters" description="Open a cluster to compare members, choose the surviving material number and send the merge for approval.">
                {d.clusters.length ? (
                  <DataGrid
                    data={d.clusters}
                    columns={clusterColumns}
                    getRowId={(r) => r.id}
                    urlKey="cl"
                    searchPlaceholder="Search clusters"
                    searchText={(r) => `${r.id} ${r.survivor ?? ""} ${(r.members ?? []).join(" ")}`}
                    onRowClick={(r) => router.push(`/harmonize/${encodeURIComponent(r.id)}`)}
                    pageSize={10}
                  />
                ) : (
                  <EmptyPanel title="No duplicate clusters" hint="The harmonizer found no duplicate materials." />
                )}
              </Panel>
              <div className="grid items-start gap-6 xl:grid-cols-2">
                <Panel title="Create gate" description="Check a new material request against the item master.">
                  <CreateGate />
                </Panel>
                <Panel title="Recent material requests">
                  {requests.length ? (
                    <div className="overflow-hidden rounded-lg border bg-card">
                      {requests.map((r) => (
                        <div key={r.request} className="flex flex-col gap-1 border-b px-4 py-3 text-sm last:border-b-0">
                          <div className="flex flex-wrap items-center gap-2">
                            <Mono className="font-medium">{r.request}</Mono>
                            <StatusBadge
                              status={r.decision === "block" ? "blocked" : r.decision === "warn" ? "pending" : "ok"}
                              label={r.decision ? titleCase(r.decision) : "Unknown"}
                            />
                            <span className="text-muted-foreground">{r.state ? titleCase(r.state) : ""}</span>
                            <span className="ml-auto text-xs text-muted-foreground">{r.ts ? fmtDateTime(r.ts) : ""}</span>
                          </div>
                          <div>{r.description || "n/a"}</div>
                          <div className="text-xs text-muted-foreground">
                            {r.requester ?? "n/a"}
                            {r.mpn ? `, part number ${r.mpn}` : ""}
                            {(r.matches ?? []).length ? ", matches " : ""}
                            {(r.matches ?? []).map((m, i) => (
                              <span key={m}>
                                {i > 0 ? ", " : ""}
                                <RecLink href={`/records/inventory/${encodeURIComponent(m)}`}>{m}</RecLink>
                              </span>
                            ))}
                          </div>
                        </div>
                      ))}
                    </div>
                  ) : (
                    <EmptyPanel title="No material requests yet" hint="Requests submitted through the create gate appear here." />
                  )}
                </Panel>
              </div>
            </>
          )
        }}
      </Query>
    </PersonaPage>
  )
}
