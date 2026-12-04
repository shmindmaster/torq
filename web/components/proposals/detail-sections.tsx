"use client"

import { safeHref } from "@/lib/links"
import Link from "next/link"
import { CheckIcon, FileTextIcon, MailIcon, PrinterIcon } from "lucide-react"

import { Panel } from "@/components/overview/panel"
import { PolicyBadge, RiskMeter } from "@/components/proposals/badges"
import { Abbr } from "@/components/shared/abbr"
import { StatusBadge } from "@/components/shared/status-badge"
import { DocNumber, Mono } from "@/components/shared/system-badge"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { fmtDate, fmtUsd } from "@/lib/fmt"
import { cn } from "@/lib/utils"
import { execSteps, policyRoute, type Proposal } from "@/lib/api/proposals"

type Rec = Record<string, unknown>

function num(r: Rec | null | undefined, k: string): number | undefined {
  const v = r?.[k]
  return typeof v === "number" ? v : undefined
}
function txt(r: Rec | null | undefined, k: string): string | undefined {
  const v = r?.[k]
  return typeof v === "string" ? v : typeof v === "number" ? String(v) : undefined
}
const n0 = (v: number | undefined) => (v === undefined ? "n/a" : v.toLocaleString("en-US", { maximumFractionDigits: 2 }))

// ---------------------------------------------------------------- transfer chain strip

const CHAIN_TONE: Record<string, string> = {
  done: "border-emerald-500/40 bg-emerald-500/5",
  active: "border-violet-500/50 bg-violet-500/5",
  held: "border-amber-500/50 bg-amber-500/5",
  dry: "border-dashed border-foreground/30 bg-muted/40",
  pending: "border-border bg-muted/30 text-muted-foreground",
}
const CHAIN_LABEL: Record<string, string> = { done: "Done", active: "Running", held: "Waiting", dry: "Dry run", pending: "Pending" }

/** The ten steps from finding surplus stock to reconciling both systems. */
export function ChainStrip({ chain }: { chain: NonNullable<Proposal["chain"]> }) {
  return (
    <Panel title="Transfer chain" description="Ten steps from surplus to reconciled. It lights up as the run proceeds." count={chain.filter((s) => s.state === "done").length + " of " + chain.length}>
      <ol className="grid grid-cols-1 gap-2 p-4 sm:grid-cols-2 lg:grid-cols-5">
        {chain.map((s, i) => {
          const state = s.state ?? "pending"
          return (
            <li key={`${s.n}-${i}`} className={cn("flex flex-col gap-1 rounded-lg border p-3", CHAIN_TONE[state] ?? CHAIN_TONE.pending)}>
              <div className="flex items-center gap-2">
                <span
                  className={cn(
                    "flex size-5 shrink-0 items-center justify-center rounded-full text-[11px] font-semibold tabular-nums",
                    state === "done" ? "bg-emerald-500 text-white" : state === "active" ? "animate-pulse bg-violet-500 text-white" : state === "held" ? "bg-amber-500 text-white" : "bg-muted-foreground/20"
                  )}
                >
                  {state === "done" ? <CheckIcon className="size-3" /> : (s.n ?? i + 1)}
                </span>
                <span className="text-[11px] font-medium uppercase tracking-wide text-muted-foreground">{CHAIN_LABEL[state] ?? state}</span>
              </div>
              <div className="text-sm font-medium leading-snug">{s.title}</div>
              {s.sub ? <div className="text-xs text-muted-foreground">{s.sub}</div> : null}
              {s.note ? <div className="text-xs">{s.note}</div> : null}
            </li>
          )
        })}
      </ol>
    </Panel>
  )
}

// ---------------------------------------------------------------- recommendation and evidence

export function RecommendationPanel({ p }: { p: Proposal }) {
  const flags = p.flags ?? []
  return (
    <Panel title="Recommendation">
      <div className="flex flex-col gap-3 p-4">
        <p className="text-base leading-snug">{p.summary || "No summary recorded."}</p>
        {p.cost?.note ? <p className="text-sm text-muted-foreground">{p.cost.note}</p> : null}
        {p.reasons?.length ? (
          <div>
            <h3 className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">Why the agent recommends this</h3>
            <ul className="list-disc space-y-1 pl-5 text-sm">
              {p.reasons.map((r, i) => (
                <li key={i}>{r}</li>
              ))}
            </ul>
          </div>
        ) : null}
        {flags.length ? (
          <div className="flex flex-wrap gap-1.5">
            {flags.map((f) => (
              <span key={f} className="rounded-md border bg-muted/50 px-1.5 py-0.5 font-mono text-[11px] text-muted-foreground">
                {f}
              </span>
            ))}
          </div>
        ) : null}
        <dl className="grid grid-cols-2 gap-x-6 gap-y-2 border-t pt-3 text-sm sm:grid-cols-4">
          <Kv label="Material">
            {p.item ? <Link href={`/records/inventory/${p.item}`} className="text-primary hover:underline"><Mono>{p.item}</Mono></Link> : "n/a"}
          </Kv>
          <Kv label="Manufacturer part">{[p.manufacturer, p.mpn].filter(Boolean).join(" ") || "n/a"}</Kv>
          <Kv label="Unit cost">{fmtUsd(p.unit_cost, true)}</Kv>
          <Kv label="Raised">{fmtDate(p.created_at)}</Kv>
        </dl>
      </div>
    </Panel>
  )
}

function Kv({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="flex flex-col">
      <dt className="text-xs text-muted-foreground">{label}</dt>
      <dd className="font-medium">{children}</dd>
    </div>
  )
}

export function PlannedPostings({ p }: { p: Proposal }) {
  const sap = p.planned_documents?.sap ?? []
  const mx = p.planned_documents?.maximo ?? []
  if (!sap.length && !mx.length) return null
  return (
    <Panel title="What approval will post" description="Planned documents. Nothing is written until the proposal is executed.">
      <div className="grid gap-4 p-4 lg:grid-cols-2">
        <div>
          <h3 className="mb-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground">SAP</h3>
          <ul className="space-y-2 text-sm">
            {sap.map((t, i) => (
              <li key={i} className="rounded-md bg-muted/40 px-2.5 py-1.5">{t}</li>
            ))}
          </ul>
        </div>
        <div>
          <h3 className="mb-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground">Maximo</h3>
          <ul className="space-y-2 text-sm">
            {mx.map((t, i) => (
              <li key={i} className="rounded-md bg-muted/40 px-2.5 py-1.5">{t}</li>
            ))}
          </ul>
        </div>
      </div>
    </Panel>
  )
}

function StockTable({ rows }: { rows: { label: string; rec: Rec | null | undefined }[] }) {
  const shown = rows.filter((r) => r.rec)
  if (!shown.length) return null
  return (
    <Table>
      <TableHeader>
        <TableRow>
          <TableHead>Position</TableHead>
          <TableHead className="text-right">On hand</TableHead>
          <TableHead className="text-right">Reserved</TableHead>
          <TableHead className="text-right">Available</TableHead>
          <TableHead className="text-right">In transit</TableHead>
          <TableHead className="text-right">Safety</TableHead>
          <TableHead className="text-right">Reorder</TableHead>
          <TableHead className="text-right">SAP qty</TableHead>
        </TableRow>
      </TableHeader>
      <TableBody>
        {shown.map((r) => (
          <TableRow key={r.label}>
            <TableCell>
              <div className="flex flex-col leading-tight">
                <span className="text-xs text-muted-foreground">{r.label}</span>
                <Mono>{[txt(r.rec, "site"), txt(r.rec, "storeroom")].filter(Boolean).join(" / ")}</Mono>
              </div>
            </TableCell>
            {["curbal", "reserved", "available", "in_transit", "sstock", "minlevel", "sap_qty"].map((k) => (
              <TableCell key={k} className="text-right tabular-nums">
                {n0(num(r.rec, k))}
              </TableCell>
            ))}
          </TableRow>
        ))}
      </TableBody>
    </Table>
  )
}

function KvList({ rec, keys }: { rec: Rec; keys: [string, string][] }) {
  return (
    <dl className="grid grid-cols-2 gap-x-6 gap-y-2 p-4 text-sm sm:grid-cols-4">
      {keys.map(([k, label]) => {
        const v = rec[k]
        const text = Array.isArray(v) ? v.map(String).join("; ") : v === null || v === undefined ? "n/a" : String(v)
        return (
          <Kv key={k} label={label}>
            {text || "none"}
          </Kv>
        )
      })}
    </dl>
  )
}

export function EvidencePanel({ p }: { p: Proposal }) {
  const ev = p.evidence
  if (!ev) return null
  const wos = ev.work_orders ?? []
  const net = ev.network ?? []
  const stock = [
    { label: "Needs stock", rec: ev.to },
    { label: "Supplies stock", rec: ev.from },
  ]
  return (
    <Panel title="Evidence" description="Read from SAP and Maximo when the proposal was raised.">
      <div className="flex flex-col divide-y">
        {stock.some((r) => r.rec) ? <StockTable rows={stock} /> : null}
        {wos.length ? (
          <div>
            <h3 className="px-4 pt-3 text-xs font-medium uppercase tracking-wide text-muted-foreground">
              Work orders waiting on this part (<Abbr term="WO" />)
            </h3>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Work order</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Site</TableHead>
                  <TableHead>Due</TableHead>
                  <TableHead className="text-right">Days left</TableHead>
                  <TableHead className="text-right">Qty</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {wos.map((w, i) => {
                  const wonum = txt(w, "wonum")
                  return (
                    <TableRow key={`${wonum}-${i}`}>
                      <TableCell>
                        {wonum ? (
                          <Link href={`/records/work-orders/${wonum}`} className="text-primary hover:underline">
                            <Mono>{wonum}</Mono>
                          </Link>
                        ) : (
                          "n/a"
                        )}
                      </TableCell>
                      <TableCell>{txt(w, "status") ?? "n/a"}</TableCell>
                      <TableCell>{txt(w, "site") ?? "n/a"}</TableCell>
                      <TableCell>{fmtDate(txt(w, "due_date"))}</TableCell>
                      <TableCell className="text-right tabular-nums">{n0(num(w, "days_to_due"))}</TableCell>
                      <TableCell className="text-right tabular-nums">{n0(num(w, "qty"))}</TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </div>
        ) : null}
        {net.length ? (
          <div>
            <h3 className="px-4 pt-3 text-xs font-medium uppercase tracking-wide text-muted-foreground">Stock across the network</h3>
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Storeroom</TableHead>
                  <TableHead className="text-right">On hand</TableHead>
                  <TableHead className="text-right">Reserved</TableHead>
                  <TableHead className="text-right">Available</TableHead>
                  <TableHead className="text-right">Surplus</TableHead>
                  <TableHead className="text-right">SAP qty</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {net.map((r, i) => (
                  <TableRow key={i}>
                    <TableCell>
                      <Mono>{[txt(r, "site"), txt(r, "storeroom")].filter(Boolean).join(" / ")}</Mono>
                    </TableCell>
                    {["curbal", "reserved", "available", "surplus", "sap_qty"].map((k) => (
                      <TableCell key={k} className="text-right tabular-nums">
                        {n0(num(r, k))}
                      </TableCell>
                    ))}
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        ) : null}
        {ev.drift ? (
          <KvList
            rec={ev.drift}
            keys={[
              ["maximo", "Maximo says"],
              ["in_transit", "In transit"],
              ["sap", "SAP says"],
              ["delta", "Difference"],
            ]}
          />
        ) : null}
        {ev.eo ? (
          <KvList
            rec={ev.eo}
            keys={[
              ["on_hand", "On hand"],
              ["idle_months", "Idle months"],
              ["last_issue", "Last issued"],
              ["value", "Value"],
            ]}
          />
        ) : null}
        {ev.duplicate ? (
          <KvList
            rec={ev.duplicate}
            keys={[
              ["cluster", "Cluster"],
              ["survivor", "Survivor"],
              ["confidence", "Confidence"],
              ["warnings", "Warnings"],
            ]}
          />
        ) : null}
      </div>
    </Panel>
  )
}

// ---------------------------------------------------------------- policy and risk

export function PolicyCard({ p, maxRisk }: { p: Proposal; maxRisk?: number }) {
  const reasons = p.approval?.reasons ?? []
  const route = policyRoute(p)
  return (
    <Panel title="Policy rule hit" actions={<PolicyBadge proposal={p} />}>
      <div className="flex flex-col gap-4 p-4">
        {reasons.length ? (
          <ul className="list-disc space-y-1.5 pl-5 text-sm">
            {reasons.map((r, i) => (
              <li key={i}>{r}</li>
            ))}
          </ul>
        ) : (
          <p className="text-sm text-muted-foreground">No policy reason recorded.</p>
        )}
        {route === "informational" ? null : (
          <div className="flex flex-col gap-1.5 border-t pt-3">
            <div className="flex items-baseline justify-between">
              <span className="text-sm font-medium">Risk score</span>
              <span className="text-2xl font-semibold tabular-nums">{p.risk?.score != null ? p.risk.score.toFixed(1) : "n/a"}</span>
            </div>
            <RiskMeter score={p.risk?.score} level={p.risk?.level} max={maxRisk ?? 20} className="w-full" />
            <dl className="mt-1 grid grid-cols-3 gap-2 text-xs">
              <Kv label="Level">{p.risk?.level ?? "n/a"}</Kv>
              <Kv label="Days to due">{p.risk?.days_to_due ?? "n/a"}</Kv>
              <Kv label="Lead time">{p.risk?.lead_time_days != null ? `${p.risk.lead_time_days} d` : "n/a"}</Kv>
            </dl>
            <p className="text-xs text-muted-foreground">Score is criticality weight times urgency of the nearest work order.</p>
          </div>
        )}
      </div>
    </Panel>
  )
}

// ---------------------------------------------------------------- documents and linked records

type Email = { role?: string; to?: string; subject?: string; file?: string; status?: string }

function emailsOf(p: Proposal): Email[] {
  const raw = p.fulfilment?.emails
  if (!Array.isArray(raw)) return []
  return raw.filter((e): e is Email => !!e && typeof e === "object")
}

function DocLink({ href, icon, children }: { href: string; icon: React.ReactNode; children: React.ReactNode }) {
  return (
    <a href={safeHref(href)} target="_blank" rel="noreferrer" className="flex items-center gap-2 rounded-md border px-2.5 py-1.5 text-sm hover:bg-muted focus-visible:bg-muted focus-visible:outline-none">
      <span className="text-muted-foreground">{icon}</span>
      <span className="flex-1">{children}</span>
    </a>
  )
}

export function DocumentsPanel({ p }: { p: Proposal }) {
  const docs = p.documents ?? []
  const f = p.fulfilment
  const hasPack = !!f && !f.error
  const emails = emailsOf(p)
  const val = p.valuation
  const files: { name: string; file: string }[] = []
  const labelFile = (f?.label as Rec | undefined)?.file
  const docFile = (f?.documentation as Rec | undefined)?.file
  if (typeof labelFile === "string") files.push({ name: "Shipping label (PDF, 4x6 in)", file: labelFile })
  if (typeof docFile === "string") files.push({ name: "Handover note", file: docFile })
  if (hasPack) files.push({ name: "Pack data (JSON)", file: "pack.json" })
  const nothing = !docs.length && !hasPack && !val
  const rawError = f ? f["error"] : undefined
  const fulfilError = typeof rawError === "string" ? rawError : undefined
  return (
    <Panel title="Documents">
      <div className="flex flex-col gap-4 p-4">
        {nothing ? <p className="text-sm text-muted-foreground">Printable documents, labels and valuation appear here once a transfer has been executed.</p> : null}
        {fulfilError ? <p className="text-sm text-red-600 dark:text-red-400">Fulfilment pack failed: {fulfilError}</p> : null}
        {docs.length ? (
          <div className="flex flex-col gap-1.5">
            <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Printable</h3>
            {docs.map((d) => (
              <DocLink key={d.name ?? d.file} href={d.url ?? `/api/docs/${p.id}/${d.file}`} icon={<PrinterIcon className="size-4" />}>
                {d.title ?? d.name}
              </DocLink>
            ))}
          </div>
        ) : null}
        {files.length ? (
          <div className="flex flex-col gap-1.5">
            <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Fulfilment pack</h3>
            {files.map((x) => (
              <DocLink key={x.file} href={`/api/fulfilment/${p.id}/${x.file}`} icon={<FileTextIcon className="size-4" />}>
                {x.name}
              </DocLink>
            ))}
          </div>
        ) : null}
        {emails.length ? (
          <div className="flex flex-col gap-1.5">
            <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Notification drafts (never sent)</h3>
            {emails.map((m, i) =>
              m.file ? (
                <DocLink key={i} href={`/api/fulfilment/${p.id}/${m.file}`} icon={<MailIcon className="size-4" />}>
                  <span className="block font-medium">{m.subject ?? m.file}</span>
                  <span className="block text-xs text-muted-foreground">
                    To {m.to ?? "n/a"} {m.role ? `(${m.role})` : ""}, {m.status ?? "draft"}
                  </span>
                </DocLink>
              ) : null
            )}
          </div>
        ) : null}
        {val ? (
          <div className="flex flex-col gap-1.5">
            <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Valuation impact</h3>
            <dl className="grid grid-cols-3 gap-3 text-sm">
              <Kv label={`Out of ${val.from?.plant ?? "sender"}`}>{fmtUsd(val.value_out, true)}</Kv>
              <Kv label={`Into ${val.to?.plant ?? "receiver"}`}>{fmtUsd(val.value_in, true)}</Kv>
              <Kv label="Price difference">{fmtUsd(val.price_difference, true)}</Kv>
            </dl>
            {val.source ? <p className="text-xs text-muted-foreground">Source: {val.source}</p> : null}
            {val.note ? <p className="text-xs text-muted-foreground">{val.note}</p> : null}
          </div>
        ) : null}
      </div>
    </Panel>
  )
}

export function LinkedRecords({ p }: { p: Proposal }) {
  const steps = execSteps(p)
  const wos = new Set<string>()
  if (p.risk?.wonum) wos.add(p.risk.wonum)
  for (const w of p.evidence?.work_orders ?? []) {
    const id = txt(w, "wonum")
    if (id) wos.add(id)
  }
  const mxDocs = steps.filter((s) => s.system?.toUpperCase() === "MAXIMO" && s.doc?.number != null && s.doc.number !== "")
  const sapDocs = steps.filter((s) => s.system?.toUpperCase() === "SAP" && s.doc?.number != null && s.doc.number !== "")
  return (
    <Panel title="Linked records" description="Open the system record behind this proposal.">
      <div className="flex flex-col gap-4 p-4 text-sm">
        <div className="flex flex-col gap-1.5">
          <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
            <Abbr term="EAM">Maximo</Abbr>
          </h3>
          <div className="flex flex-wrap gap-x-4 gap-y-1.5">
            {p.item ? (
              <Link href={`/records/inventory/${p.item}`} className="text-primary hover:underline">
                Inventory <Mono>{p.item}</Mono>
              </Link>
            ) : null}
            {[...wos].map((w) => (
              <Link key={w} href={`/records/work-orders/${w}`} className="text-primary hover:underline">
                Work order <Mono>{w}</Mono>
              </Link>
            ))}
            {mxDocs.map((s, i) => {
              const number = String(s.doc?.number)
              const isUse = String(s.doc?.type ?? s.step ?? "").toUpperCase().includes("INVUSE")
              return isUse ? (
                <Link key={i} href={`/records/inventory-usage/${number}`} className="text-primary hover:underline">
                  <Abbr term="INVUSE" /> <Mono>{number}</Mono>
                </Link>
              ) : (
                <DocNumber key={i} system="MAXIMO" type={s.doc?.type != null ? String(s.doc.type) : undefined} number={number} />
              )
            })}
            {!p.item && !wos.size && !mxDocs.length ? <span className="text-muted-foreground">No Maximo records linked.</span> : null}
          </div>
        </div>
        <div className="flex flex-col gap-1.5">
          <h3 className="text-xs font-medium uppercase tracking-wide text-muted-foreground">SAP documents posted</h3>
          {sapDocs.length ? (
            <div className="flex flex-col gap-1.5">
              {sapDocs.map((s, i) => (
                <div key={i} className="flex items-center gap-2">
                  <DocNumber system="SAP" type={s.doc?.type != null ? String(s.doc.type) : undefined} number={String(s.doc?.number)} />
                  <StatusBadge status={s.status} />
                </div>
              ))}
            </div>
          ) : (
            <span className="text-muted-foreground">None yet. Documents appear after execution.</span>
          )}
        </div>
      </div>
    </Panel>
  )
}
