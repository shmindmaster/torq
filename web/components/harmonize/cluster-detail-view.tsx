"use client"

import * as React from "react"
import Link from "next/link"
import { useParams } from "next/navigation"
import { keepPreviousData } from "@tanstack/react-query"
import { diffWords } from "diff"
import { toast } from "sonner"
import { ArrowLeftIcon, GitMergeIcon, RotateCcwIcon } from "lucide-react"

import { EvidenceChip } from "@/components/harmonize/evidence-chip"
import { useApp } from "@/components/shell/providers"
import { Abbr } from "@/components/shared/abbr"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { DocNumber, Mono } from "@/components/shared/system-badge"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { RadioGroup, RadioGroupItem } from "@/components/ui/radio-group"
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable"
import { Spinner } from "@/components/ui/spinner"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Textarea } from "@/components/ui/textarea"
import { qs } from "@/lib/api/core"
import { clusterDetail, approverName, isNotFound, mergeResult, type AttributeRow, type ClusterDetail, type MemberDetail, type MergeResult } from "@/lib/api/harmonize"
import { useApiMutation, useApiQuery } from "@/lib/api/hooks"
import { fmtInt, fmtUsd } from "@/lib/fmt"
import { proposalHref } from "@/lib/links"
import { cn } from "@/lib/utils"

function fmtAttr(key: string, v: unknown): string {
  if (v === null || v === undefined || v === "") return ""
  if ((key === "unit_cost" || key === "value") && !Number.isNaN(Number(v))) return fmtUsd(Number(v), true)
  if (key === "on_hand" && !Number.isNaN(Number(v))) return fmtInt(Number(v))
  return String(v)
}

/** A differing cell: the words that differ from the survivor's value are highlighted. */
function DiffCell({ attr, itemnum, survivor }: { attr: AttributeRow; itemnum: string; survivor: string }) {
  const value = fmtAttr(attr.key, attr.values[itemnum])
  const base = fmtAttr(attr.key, attr.values[survivor])
  if (!value) return <span className="text-muted-foreground">empty</span>
  if (!attr.differs || itemnum === survivor) return <span className="break-words">{value}</span>
  const parts = diffWords(base, value)
  return (
    <span className="break-words">
      {parts
        .filter((p) => !p.removed)
        .map((p, i) =>
          p.added ? (
            <mark key={i} className="rounded-sm bg-amber-500/25 px-0.5 text-foreground">
              {p.value}
            </mark>
          ) : (
            <span key={i}>{p.value}</span>
          )
        )}
    </span>
  )
}

function RoleBadge({ role }: { role: string | null | undefined }) {
  if (role === "survivor") return <Badge>Survivor</Badge>
  if (role === "review") return <Badge variant="outline">Review only</Badge>
  return <Badge variant="secondary">Retire</Badge>
}

function Comparison({ d, onPick }: { d: ClusterDetail; onPick: (itemnum: string) => void }) {
  const members = d.members
  return (
    <RadioGroup value={d.survivor} onValueChange={onPick} className="block w-full gap-0">
      <table className="w-max min-w-full border-collapse text-sm">
        <thead className="sticky top-0 z-10 bg-muted">
          <tr>
            <th className="sticky left-0 z-20 w-36 min-w-36 bg-muted px-3 py-2 text-left text-xs font-medium uppercase tracking-wide text-muted-foreground">Attribute</th>
            {members.map((m) => (
              <th key={m.itemnum} className="w-56 min-w-56 px-3 py-2 text-left align-top">
                <div className="flex items-center gap-2">
                  {m.role !== "review" ? (
                    <RadioGroupItem value={m.itemnum} id={`surv-${m.itemnum}`} aria-label={`Choose ${m.itemnum} as the survivor`} />
                  ) : (
                    <span className="size-4" />
                  )}
                  <Label htmlFor={`surv-${m.itemnum}`} className="font-mono text-[0.8125rem]">
                    {m.itemnum}
                  </Label>
                  <RoleBadge role={m.role} />
                </div>
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y">
          {(d.attributes ?? []).map((a) => (
            <tr key={a.key} className={cn(a.differs && "bg-amber-500/5")}>
              <th scope="row" className="sticky left-0 z-10 bg-background px-3 py-2 text-left align-top text-xs font-medium text-muted-foreground">
                {a.key === "unspsc" ? <Abbr term="UNSPSC">{a.label ?? "UNSPSC"}</Abbr> : a.key === "mpn" || a.key === "normalized_mpn" ? <span>{a.label ?? a.key}</span> : (a.label ?? a.key)}
                {a.differs ? <span className="ml-1 text-amber-600 dark:text-amber-400">differs</span> : null}
              </th>
              {members.map((m) => (
                <td key={m.itemnum} className={cn("px-3 py-2 align-top", a.key.includes("mpn") || a.key === "dims" || a.key === "unspsc" ? "font-mono text-[0.8125rem]" : "")}>
                  <DiffCell attr={a} itemnum={m.itemnum} survivor={d.survivor} />
                </td>
              ))}
            </tr>
          ))}
          <tr>
            <th scope="row" className="sticky left-0 z-10 bg-background px-3 py-2 text-left align-top text-xs font-medium text-muted-foreground">Evidence vs survivor</th>
            {members.map((m) => (
              <td key={m.itemnum} className="px-3 py-2 align-top">
                {m.itemnum === d.survivor ? (
                  <span className="text-muted-foreground">Reference</span>
                ) : (m.evidence ?? []).length ? (
                  <div className="flex flex-wrap gap-1">
                    {(m.evidence ?? []).map((e, i) => (
                      <EvidenceChip key={i} evidence={e} />
                    ))}
                  </div>
                ) : (
                  <span className="text-muted-foreground">none</span>
                )}
              </td>
            ))}
          </tr>
        </tbody>
      </table>
    </RadioGroup>
  )
}

function PlanPanel({ d, onPropose }: { d: ClusterDetail; onPropose: () => void }) {
  const plan = d.plan
  const retire = plan.retire ?? []
  const leftOut = plan.left_out ?? []
  const lines = plan.lines ?? []
  return (
    <div className="flex h-full flex-col gap-4 overflow-auto p-4">
      <div>
        <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Merge plan</div>
        <div className="mt-1 flex items-baseline gap-2">
          <span className="text-sm text-muted-foreground">Into</span>
          <Mono className="text-base font-semibold">{d.survivor}</Mono>
          <span className="text-xs text-muted-foreground">
            posted as <Abbr term="309" />
          </span>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3">
        <div>
          <div className="text-xs text-muted-foreground">Quantity moved</div>
          <div className="text-3xl font-semibold tabular-nums">{fmtInt(plan.qty_moved ?? 0)}</div>
        </div>
        <div>
          <div className="text-xs text-muted-foreground">Value moved</div>
          <div className="text-3xl font-semibold tabular-nums">{fmtUsd(plan.value_moved ?? 0, true)}</div>
        </div>
      </div>

      <section className="flex flex-col gap-1.5">
        <h3 className="text-sm font-semibold">Retire ({retire.length})</h3>
        {retire.length ? (
          <div className="flex flex-wrap gap-1.5">
            {retire.map((r) => (
              <span key={r} className="rounded-md border bg-muted px-2 py-0.5 font-mono text-xs">
                {r}
              </span>
            ))}
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">Nothing can be retired into this survivor.</p>
        )}
      </section>

      {leftOut.length ? (
        <section className="flex flex-col gap-1.5">
          <h3 className="text-sm font-semibold">Left out ({leftOut.length})</h3>
          <ul className="flex flex-col gap-1.5">
            {leftOut.map((l) => (
              <li key={l.itemnum} className="rounded-md border border-amber-500/30 bg-amber-500/5 px-2.5 py-1.5 text-sm">
                <Mono>{l.itemnum}</Mono>
                <div className="text-muted-foreground">{l.reason}</div>
              </li>
            ))}
          </ul>
        </section>
      ) : null}

      <section className="flex flex-col gap-1.5">
        <h3 className="text-sm font-semibold">Lines ({lines.length})</h3>
        {lines.length ? (
          <div className="overflow-hidden rounded-md border">
            <table className="w-full text-sm">
              <thead className="bg-muted/50 text-xs uppercase tracking-wide text-muted-foreground">
                <tr>
                  <th className="px-2 py-1.5 text-left font-medium">From</th>
                  <th className="px-2 py-1.5 text-left font-medium">Store</th>
                  <th className="px-2 py-1.5 text-right font-medium">Qty</th>
                  <th className="px-2 py-1.5 text-right font-medium">Value</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {lines.map((l, i) => (
                  <tr key={i}>
                    <td className="px-2 py-1.5 font-mono text-xs">{l.from_item}</td>
                    <td className="px-2 py-1.5 font-mono text-xs">{l.storeroom}</td>
                    <td className="px-2 py-1.5 text-right tabular-nums">{fmtInt(l.qty)}</td>
                    <td className="px-2 py-1.5 text-right tabular-nums">{fmtUsd(l.value ?? 0, true)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <p className="text-sm text-muted-foreground">No stock to move.</p>
        )}
      </section>

      {(d.warnings ?? []).length ? (
        <Alert>
          <AlertTitle>Warnings</AlertTitle>
          <AlertDescription>
            <ul className="list-disc pl-4">
              {(d.warnings ?? []).map((w, i) => (
                <li key={i}>{w}</li>
              ))}
            </ul>
          </AlertDescription>
        </Alert>
      ) : null}

      <div className="mt-auto flex flex-col gap-2 border-t pt-3">
        {d.proposal ? (
          <div className="flex items-center justify-between gap-2 text-sm">
            <span className="text-muted-foreground">
              Linked proposal{d.proposal.submitted ? ", submitted" : ""}
            </span>
            <span className="flex items-center gap-2">
              <Link href={proposalHref(d.proposal.id)} className="font-mono text-xs underline-offset-4 hover:underline">
                {d.proposal.id}
              </Link>
              <StatusBadge status={d.proposal.status} />
            </span>
          </div>
        ) : null}
        <Button onClick={onPropose} disabled={retire.length === 0}>
          <GitMergeIcon data-icon="inline-start" />
          Propose merge
        </Button>
      </div>
    </div>
  )
}

function MemberTabs({ d }: { d: ClusterDetail }) {
  return (
    <Tabs defaultValue={d.survivor} className="w-full">
      <TabsList className="h-auto flex-wrap justify-start">
        {d.members.map((m) => (
          <TabsTrigger key={m.itemnum} value={m.itemnum} className="font-mono text-[0.8125rem]">
            {m.itemnum}
          </TabsTrigger>
        ))}
      </TabsList>
      {d.members.map((m) => (
        <TabsContent key={m.itemnum} value={m.itemnum}>
          <MemberPanel m={m} survivor={d.survivor} />
        </TabsContent>
      ))}
    </Tabs>
  )
}

function MemberPanel({ m, survivor }: { m: MemberDetail; survivor: string }) {
  const stock = m.stock ?? []
  const docs = m.open_documents ?? []
  const ev = m.evidence ?? []
  return (
    <div className="grid gap-6 pt-2 lg:grid-cols-[minmax(0,1.6fr)_minmax(0,1fr)]">
      <section className="flex flex-col gap-2">
        <div className="flex items-center gap-2">
          <h3 className="text-sm font-semibold">Stock by place</h3>
          <RoleBadge role={m.role} />
          <span className="text-sm text-muted-foreground">{m.description}</span>
        </div>
        {stock.length ? (
          <div className="overflow-hidden rounded-lg border">
            <table className="w-full text-sm">
              <thead className="bg-muted/50 text-xs uppercase tracking-wide text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 text-left font-medium">Place</th>
                  <th className="px-3 py-2 text-right font-medium">Maximo</th>
                  <th className="px-3 py-2 text-right font-medium">SAP</th>
                  <th className="px-3 py-2 text-right font-medium">Reserved</th>
                  <th className="px-3 py-2 text-right font-medium">In transit</th>
                  <th className="px-3 py-2 text-right font-medium">Value</th>
                  <th className="px-3 py-2 text-left font-medium">Reservations</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {stock.map((s, i) => (
                  <tr key={i} className="align-top">
                    <td className="px-3 py-2">
                      <div>{s.place ?? s.storeroom}</div>
                      <div className="font-mono text-xs text-muted-foreground">{s.storeroom}</div>
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">{fmtInt(s.qty)}</td>
                    <td className={cn("px-3 py-2 text-right tabular-nums", s.in_sync === false && "font-semibold text-red-600 dark:text-red-400")}>
                      {fmtInt(s.sap_qty)}
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">{fmtInt(s.reserved ?? 0)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{fmtInt(s.in_transit ?? 0)}</td>
                    <td className="px-3 py-2 text-right tabular-nums">{fmtUsd(s.value ?? 0, true)}</td>
                    <td className="px-3 py-2">
                      {(s.reservations ?? []).length ? (
                        <ul className="flex flex-col gap-0.5">
                          {(s.reservations ?? []).map((r, j) => (
                            <li key={j} className="text-xs">
                              <Link href={`/records/work-orders/${encodeURIComponent(r.wonum ?? "")}`} className="font-mono underline-offset-4 hover:underline">
                                {r.wonum}
                              </Link>{" "}
                              x{fmtInt(r.qty)}
                              {r.due_date ? <span className="text-muted-foreground"> due {r.due_date}</span> : null}
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <span className="text-muted-foreground">none</span>
                      )}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        ) : (
          <EmptyPanel title="No stock records" className="py-6" />
        )}
      </section>

      <div className="flex flex-col gap-5">
        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">Evidence {m.itemnum === survivor ? "" : `against ${survivor}`}</h3>
          {m.itemnum === survivor ? (
            <p className="text-sm text-muted-foreground">This is the survivor. Other members are compared against it.</p>
          ) : ev.length ? (
            <ul className="flex flex-col gap-2">
              {ev.map((e, i) => (
                <li key={i} className="flex flex-col gap-1">
                  <div>
                    <EvidenceChip evidence={e} />
                    {e.against ? <span className="ml-2 font-mono text-xs text-muted-foreground">vs {e.against}</span> : null}
                  </div>
                  {e.detail ? <p className="text-xs text-muted-foreground">{e.detail}</p> : null}
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No pair evidence returned for this member.</p>
          )}
        </section>

        <section className="flex flex-col gap-2">
          <h3 className="text-sm font-semibold">Open documents</h3>
          {docs.length ? (
            <ul className="flex flex-col gap-2">
              {docs.map((x, i) => (
                <li key={i} className="flex flex-wrap items-center gap-2 rounded-md border px-2.5 py-1.5 text-sm">
                  <span>{x.kind}</span>
                  {x.reference ? <DocNumber system={x.system} number={x.reference} /> : null}
                  {x.proposal ? (
                    <Link href={proposalHref(x.proposal)} className="font-mono text-xs underline-offset-4 hover:underline">
                      {x.proposal}
                    </Link>
                  ) : null}
                  <StatusBadge status={x.status} />
                  <span className="text-xs text-muted-foreground">
                    {fmtInt(x.qty)} to {x.to_place}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-sm text-muted-foreground">No open purchase or transfer documents for this item.</p>
          )}
        </section>
      </div>
    </div>
  )
}

function ProposeDialog({ d, open, onOpenChange, onDone }: { d: ClusterDetail; open: boolean; onOpenChange: (o: boolean) => void; onDone: (r: MergeResult) => void }) {
  const { actor } = useApp()
  const [person, setPerson] = React.useState<string | null>(null)
  const [note, setNote] = React.useState("")
  const who = person ?? actor
  const m = useApiMutation<{ cluster: string; survivor: string; person: string; note: string }, MergeResult>("/personas/steward/merge", mergeResult, ["/personas/steward", "/harmonize", "/proposals"])

  function go() {
    m.mutate(
      { cluster: d.id, survivor: d.survivor, person: who, note: note.trim() },
      {
        onSuccess: (r) => {
          toast.success(r.already_submitted ? "Merge was already submitted" : "Merge proposed", { description: `Proposal ${r.proposal} is ${r.status ?? "created"}.` })
          onDone(r)
          onOpenChange(false)
        },
        onError: (e) => toast.error("Could not propose the merge", { description: e.message }),
      }
    )
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Propose merge into {d.survivor}</DialogTitle>
          <DialogDescription>
            Retires {(d.plan.retire ?? []).length} item{(d.plan.retire ?? []).length === 1 ? "" : "s"}, moving {fmtUsd(d.plan.value_moved ?? 0, true)} of stock. This creates a proposal for approval. Nothing is posted yet.
          </DialogDescription>
        </DialogHeader>
        <div className="flex flex-col gap-3">
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="mg-person">Submitted by</Label>
            <Input id="mg-person" value={who} onChange={(e) => setPerson(e.target.value)} />
            <p className="text-xs text-muted-foreground">The console accepts the data steward for this action.</p>
          </div>
          <div className="flex flex-col gap-1.5">
            <Label htmlFor="mg-note">Note (optional)</Label>
            <Textarea id="mg-note" value={note} onChange={(e) => setNote(e.target.value)} placeholder="Why this survivor" />
          </div>
        </div>
        <DialogFooter>
          <Button variant="outline" onClick={() => onOpenChange(false)}>
            Cancel
          </Button>
          <Button onClick={go} disabled={m.isPending || !who.trim()}>
            {m.isPending ? <Spinner data-icon="inline-start" /> : <GitMergeIcon data-icon="inline-start" />}
            Propose merge
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

function Body({ d, onPick }: { d: ClusterDetail; onPick: (s: string | undefined) => void }) {
  const [open, setOpen] = React.useState(false)
  const [result, setResult] = React.useState<MergeResult | null>(null)
  const notDefault = d.default_survivor && d.default_survivor !== d.survivor
  const approver = result ? approverName(result.approver) : null
  return (
    <div className="flex flex-col gap-5">
      <div className="grid grid-cols-2 divide-x rounded-lg border sm:grid-cols-3 lg:grid-cols-6 [&>div]:px-4 [&>div]:py-3">
        <div>
          <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Survivor</div>
          <div className="mt-1 flex items-center gap-2">
            <Mono className="text-base font-semibold">{d.survivor}</Mono>
          </div>
          {notDefault ? (
            <button type="button" className="mt-1 inline-flex items-center gap-1 text-xs text-primary underline-offset-4 hover:underline" onClick={() => onPick(undefined)}>
              <RotateCcwIcon className="size-3" />
              Back to suggested {d.default_survivor}
            </button>
          ) : (
            <div className="mt-1 text-xs text-muted-foreground">Suggested by the harmonizer</div>
          )}
        </div>
        <div>
          <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Confidence</div>
          <div className="text-3xl font-semibold tabular-nums">{d.confidence !== null && d.confidence !== undefined ? d.confidence.toFixed(2) : "n/a"}</div>
        </div>
        <div>
          <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Members</div>
          <div className="text-3xl font-semibold tabular-nums">{d.members.length}</div>
        </div>
        <div>
          <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">On hand</div>
          <div className="text-3xl font-semibold tabular-nums">{fmtInt(d.totals?.on_hand)}</div>
        </div>
        <div>
          <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Stock value</div>
          <div className="text-3xl font-semibold tabular-nums">{fmtUsd(d.totals?.value ?? 0)}</div>
        </div>
        <div>
          <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Value moved</div>
          <div className="text-3xl font-semibold tabular-nums">{fmtUsd(d.plan.value_moved ?? 0)}</div>
        </div>
      </div>

      {result ? (
        <Alert className="border-emerald-500/40 bg-emerald-500/5">
          <GitMergeIcon />
          <AlertTitle>
            {result.already_submitted ? "This merge was already submitted" : "Merge proposed"}
          </AlertTitle>
          <AlertDescription>
            Proposal{" "}
            <Link href={proposalHref(result.proposal)} className="font-mono underline underline-offset-4">
              {result.proposal}
            </Link>{" "}
            is {result.status ?? "created"}
            {approver ? `, waiting for ${approver}` : ""}. Open it to approve and execute.
          </AlertDescription>
        </Alert>
      ) : null}

      <ResizablePanelGroup orientation="horizontal" className="h-[36rem] rounded-lg border">
        <ResizablePanel defaultSize="66%" minSize="35%">
          <div className="h-full overflow-auto">
            <Comparison d={d} onPick={(s) => onPick(s)} />
          </div>
        </ResizablePanel>
        <ResizableHandle withHandle />
        <ResizablePanel defaultSize="34%" minSize="24%">
          <PlanPanel d={d} onPropose={() => setOpen(true)} />
        </ResizablePanel>
      </ResizablePanelGroup>

      <MemberTabs d={d} />

      <ProposeDialog d={d} open={open} onOpenChange={setOpen} onDone={setResult} />
    </div>
  )
}

export function ClusterDetailView() {
  const params = useParams<{ cluster: string }>()
  const cluster = decodeURIComponent(String(params.cluster ?? ""))
  const [survivor, setSurvivor] = React.useState<string | undefined>(undefined)
  const q = useApiQuery(`/personas/steward/cluster/${encodeURIComponent(cluster)}${qs({ survivor })}`, clusterDetail, {
    placeholderData: keepPreviousData,
  })
  const unavailable = q.isError && isNotFound(q.error)
  return (
    <Page
      title={`Cluster ${cluster}`}
      description="Compare the members side by side, choose the surviving material number, and send the merge for approval. Differing words are highlighted against the survivor."
      actions={
        <Button asChild variant="outline">
          <Link href="/harmonize">
            <ArrowLeftIcon data-icon="inline-start" />
            All clusters
          </Link>
        </Button>
      }
    >
      {unavailable ? (
        <EmptyPanel
          title="Cluster not available"
          hint="The console has no such cluster, or does not serve the data steward routes (/api/personas/steward). Open the cluster list to pick a current one."
        />
      ) : (
        <Query q={q}>{(d) => <Body d={d} onPick={setSurvivor} />}</Query>
      )}
    </Page>
  )
}
