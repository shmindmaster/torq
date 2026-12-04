"use client"

import * as React from "react"
import Link from "next/link"
import { useParams } from "next/navigation"
import { toast } from "sonner"
import { AlertTriangleIcon, ArrowLeftIcon, PlayIcon, RefreshCwIcon, WorkflowIcon } from "lucide-react"

import { WorkflowCanvas } from "@/components/workflows/workflow-canvas"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { DocNumber, Mono, SystemBadge } from "@/components/shared/system-badge"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Spinner } from "@/components/ui/spinner"
import { Switch } from "@/components/ui/switch"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { useApiMutation, useApiQuery } from "@/lib/api/hooks"
import {
  appliesToText,
  fmtValue,
  isNotFound,
  normalizeIssue,
  replayResponse,
  simulateResponse,
  workflowDetail,
  workflowMeta,
  type ReplayBody,
  type ReplayResponse,
  type SimResult,
  type SimulateBody,
  type SimulateResponse,
  type WfNode,
  type WorkflowDetail,
  type WorkflowMeta,
} from "@/lib/api/workflows"
import { fmtUsd, titleCase } from "@/lib/fmt"
import { proposalHref } from "@/lib/links"
import { cn } from "@/lib/utils"

function outcomeStatus(result: string): string {
  switch (result) {
    case "executed_auto":
    case "executed_after_approval":
      return "executed"
    case "rolled_back":
      return "compensated"
    case "rollback_incomplete":
    case "manual_cleanup":
    case "loop_guard":
      return "failed"
    case "rejected":
      return "rejected"
    case "awaiting_approval":
      return "proposed"
    default:
      return "skipped"
  }
}

function CondBadge({ c }: { c: string | null | undefined }) {
  if (!c) return <span className="text-muted-foreground">stops</span>
  const good = ["pass", "approved", "success", "match"].includes(c)
  const bad = ["fail", "rejected", "failure", "mismatch"].includes(c)
  return (
    <span
      className={cn(
        "rounded border px-1.5 py-px font-mono text-xs",
        good ? "border-emerald-500/40 text-emerald-700 dark:text-emerald-300" : bad ? "border-red-500/40 text-red-700 dark:text-red-300" : "text-muted-foreground"
      )}
    >
      {c}
    </span>
  )
}

function EvidenceValue({ k, v }: { k: string; v: unknown }) {
  if (k === "posted_documents" && Array.isArray(v)) {
    return (
      <div className="flex flex-col gap-1">
        {v.map((d, i) => {
          const o = (d ?? {}) as { system?: string; type?: string; number?: string | number }
          return <DocNumber key={i} system={o.system} type={o.type} number={o.number} />
        })}
      </div>
    )
  }
  if (typeof v === "string" || typeof v === "number" || typeof v === "boolean") return <span className="break-words">{String(v)}</span>
  return <span className="break-words font-mono text-xs">{fmtValue(v)}</span>
}

function EvidenceList({ steps }: { steps: SimResult["steps"] }) {
  return (
    <ol className="flex flex-col divide-y rounded-lg border">
      {steps.map((s, i) => {
        const ev = Object.entries(s.evidence ?? {})
        return (
          <li key={`${s.node}-${i}`} className="flex gap-3 px-3 py-2.5">
            <span className="flex size-6 shrink-0 items-center justify-center rounded-full border bg-muted font-mono text-xs font-semibold tabular-nums">{i + 1}</span>
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <span className="text-sm font-medium">{s.label ?? s.node}</span>
                <span className="text-xs text-muted-foreground">{titleCase(s.type ?? "")}</span>
                <CondBadge c={s.condition} />
              </div>
              {s.summary ? <p className="mt-0.5 text-sm text-muted-foreground">{s.summary}</p> : null}
              {ev.length ? (
                <dl className="mt-1.5 grid grid-cols-[max-content_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-xs">
                  {ev.map(([k, v]) => (
                    <React.Fragment key={k}>
                      <dt className="font-mono text-muted-foreground">{k}</dt>
                      <dd>
                        <EvidenceValue k={k} v={v} />
                      </dd>
                    </React.Fragment>
                  ))}
                </dl>
              ) : null}
            </div>
          </li>
        )
      })}
    </ol>
  )
}

function SimulationPanel({
  wf,
  failOn,
  setFailOn,
  failNode,
  setFailNode,
  sim,
  onResult,
  selectedProposal,
  setSelectedProposal,
}: {
  wf: WorkflowDetail["workflow"]
  failOn: boolean
  setFailOn: (v: boolean) => void
  failNode: string
  setFailNode: (v: string) => void
  sim: SimulateResponse | null
  onResult: (r: SimulateResponse) => void
  selectedProposal: string | null
  setSelectedProposal: (id: string) => void
}) {
  const [scope, setScope] = React.useState<SimulateBody["scope"]>("workflow")
  const [source, setSource] = React.useState<SimulateBody["source"]>("store")
  const [approvals, setApprovals] = React.useState<SimulateBody["approvals"]>("approve")
  const m = useApiMutation<SimulateBody, SimulateResponse>("/workflows/simulate", simulateResponse, [])
  const failable = wf.nodes.filter((n) => n.type === "action" || n.type === "reconcile")
  const chosen = failNode || failable[0]?.id || ""

  function run() {
    m.mutate(
      { workflow_id: wf.id, scope, source, approvals, fail_nodes: failOn && chosen ? [chosen] : [] },
      {
        onSuccess: (r) => {
          onResult(r)
          toast.success(`Simulated ${r.summary?.routed ?? r.results.length} proposals`, { description: "Nothing was posted to SAP or Maximo." })
        },
        onError: (e) => toast.error("Simulation failed", { description: e.message }),
      }
    )
  }

  const results = sim?.results ?? []
  const selected = results.find((r) => r.proposal === selectedProposal) ?? null

  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-end gap-x-4 gap-y-3">
        <div className="flex flex-col gap-1.5">
          <Label>Scope</Label>
          <Select value={scope} onValueChange={(v) => setScope(v as SimulateBody["scope"])}>
            <SelectTrigger size="sm" className="w-44">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="workflow">This workflow</SelectItem>
              <SelectItem value="library">All workflows</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label>Proposals from</Label>
          <Select value={source} onValueChange={(v) => setSource(v as SimulateBody["source"])}>
            <SelectTrigger size="sm" className="w-40">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="store">Stored proposals</SelectItem>
              <SelectItem value="live">Live scan</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label>Approvals</Label>
          <Select value={approvals} onValueChange={(v) => setApprovals(v as SimulateBody["approvals"])}>
            <SelectTrigger size="sm" className="w-40">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="approve">Approve all</SelectItem>
              <SelectItem value="reject">Reject all</SelectItem>
              <SelectItem value="recorded">As recorded</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="flex items-end gap-3 rounded-lg border border-dashed px-3 py-2">
          <div className="flex items-center gap-2">
            <Switch id="wf-fail" checked={failOn} onCheckedChange={setFailOn} disabled={failable.length === 0} />
            <Label htmlFor="wf-fail">Failure injection</Label>
            <Badge variant="outline" className="border-amber-500/50 text-amber-700 dark:text-amber-300">
              Simulated
            </Badge>
          </div>
          {failOn ? (
            <Select value={chosen} onValueChange={setFailNode}>
              <SelectTrigger size="sm" className="w-64" aria-label="Node that fails">
                <SelectValue placeholder="Node that fails" />
              </SelectTrigger>
              <SelectContent>
                {failable.map((n) => (
                  <SelectItem key={n.id} value={n.id}>
                    {n.label ?? n.id}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          ) : null}
        </div>
        <Button onClick={run} disabled={m.isPending}>
          {m.isPending ? <Spinner data-icon="inline-start" /> : <PlayIcon data-icon="inline-start" />}
          Simulate
        </Button>
      </div>

      {!sim ? (
        <EmptyPanel
          icon={<WorkflowIcon className="size-6" />}
          title="No simulation yet"
          hint="Simulate walks each proposal through the workflow and shows the path, the evidence at every node, and what would be posted. It is read only: nothing is written to SAP or Maximo and nothing is sent."
          className="py-8"
        />
      ) : (
        <div className="flex flex-col gap-4">
          <div className="flex flex-wrap items-center gap-2 text-sm">
            <span className="text-muted-foreground">
              {sim.summary?.routed ?? results.length} routed of {sim.summary?.total ?? results.length}
              {sim.summary?.unrouted ? `, ${sim.summary.unrouted} not routed to any workflow` : ""}:
            </span>
            {Object.entries(sim.summary?.by_result ?? {}).map(([k, n]) => (
              <StatusBadge key={k} status={outcomeStatus(k)} label={`${titleCase(k)} ${n}`} />
            ))}
          </div>

          <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_minmax(0,1fr)]">
            <div className="max-h-[28rem] overflow-auto rounded-lg border">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-muted text-xs uppercase tracking-wide text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2 text-left font-medium">Proposal</th>
                    <th className="px-3 py-2 text-left font-medium">Item</th>
                    <th className="px-3 py-2 text-left font-medium">Outcome</th>
                    <th className="px-3 py-2 text-left font-medium">Approvers</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {results.map((r) => (
                    <tr
                      key={r.proposal}
                      tabIndex={0}
                      aria-selected={r.proposal === selectedProposal}
                      onClick={() => r.proposal && setSelectedProposal(r.proposal)}
                      onKeyDown={(e) => (e.key === "Enter" && r.proposal ? setSelectedProposal(r.proposal) : undefined)}
                      className={cn("cursor-pointer hover:bg-muted/50 focus-visible:bg-muted focus-visible:outline-none", r.proposal === selectedProposal && "bg-primary/5")}
                    >
                      <td className="px-3 py-2">
                        <Mono>{r.proposal}</Mono>
                        {r.workflow && r.workflow !== wf.id ? <div className="text-xs text-muted-foreground">via {r.workflow}</div> : null}
                      </td>
                      <td className="px-3 py-2">
                        <Mono>{r.item}</Mono>
                        <div className="text-xs text-muted-foreground">{titleCase(r.type ?? "")}</div>
                      </td>
                      <td className="px-3 py-2">
                        <StatusBadge status={outcomeStatus(r.outcome.result)} label={r.outcome.label ?? titleCase(r.outcome.result)} />
                      </td>
                      <td className="px-3 py-2 text-xs text-muted-foreground">{(r.outcome.approvers ?? []).map((a) => titleCase(a)).join(", ") || "none"}</td>
                    </tr>
                  ))}
                  {results.length === 0 ? (
                    <tr>
                      <td colSpan={4} className="px-3 py-8 text-center text-muted-foreground">
                        No proposal matched this workflow.
                      </td>
                    </tr>
                  ) : null}
                </tbody>
              </table>
            </div>

            <div className="flex flex-col gap-2">
              {selected ? (
                <>
                  <div className="flex flex-wrap items-center gap-2">
                    <h3 className="text-sm font-semibold">Evidence for</h3>
                    <Link href={proposalHref(selected.proposal ?? "")} className="font-mono text-sm underline-offset-4 hover:underline">
                      {selected.proposal}
                    </Link>
                    <StatusBadge status={outcomeStatus(selected.outcome.result)} label={selected.outcome.label ?? undefined} />
                    {selected.workflow !== wf.id ? <span className="text-xs text-muted-foreground">Ran through {selected.workflow}, so no path is drawn on this canvas.</span> : null}
                  </div>
                  {(selected.outcome.unreversed ?? []).length ? (
                    <Alert variant="destructive">
                      <AlertTriangleIcon />
                      <AlertTitle>Not reversed</AlertTitle>
                      <AlertDescription>{(selected.outcome.unreversed ?? []).join(", ")} stay posted after the failure.</AlertDescription>
                    </Alert>
                  ) : null}
                  <div className="max-h-[26rem] overflow-auto">
                    <EvidenceList steps={selected.steps} />
                  </div>
                </>
              ) : (
                <EmptyPanel title="Pick a proposal" hint="Select a row to light up its path on the canvas and read the evidence at each node." className="py-10" />
              )}
            </div>
          </div>

          {(sim.caveats ?? []).length ? (
            <ul className="list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">
              {(sim.caveats ?? []).map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          ) : null}
        </div>
      )}
    </div>
  )
}

function ReplayPanel() {
  const [threshold, setThreshold] = React.useState("")
  const [approvals, setApprovals] = React.useState<ReplayBody["approvals"]>("approve")
  const [source, setSource] = React.useState<ReplayBody["source"]>("store")
  const [changedOnly, setChangedOnly] = React.useState(true)
  const [data, setData] = React.useState<ReplayResponse | null>(null)
  const m = useApiMutation<ReplayBody, ReplayResponse>("/workflows/replay", replayResponse, [])

  const n = Number(threshold)
  const invalid = threshold.trim() !== "" && (Number.isNaN(n) || n < 0)

  function run() {
    const policy: Record<string, unknown> = {}
    if (threshold.trim() !== "") policy.approval_value_threshold = n
    m.mutate(
      { policy, approvals, source },
      {
        onSuccess: (r) => {
          setData(r)
          toast.success(`${r.summary?.changed ?? 0} of ${r.summary?.total ?? r.rows.length} proposals would route differently`)
        },
        onError: (e) => toast.error("Replay failed", { description: e.message }),
      }
    )
  }

  const rows = (data?.rows ?? []).filter((r) => !changedOnly || r.changed)
  return (
    <div className="flex flex-col gap-4">
      <p className="max-w-3xl text-sm text-muted-foreground">
        Replay runs the stored proposals through the saved workflows under the current policy (before) and under the policy you change here (after), then lists the proposals whose route, approvers or writes differ.
      </p>
      <div className="flex flex-wrap items-end gap-x-4 gap-y-3">
        <div className="flex flex-col gap-1.5">
          <Label htmlFor="rp-threshold">Approval threshold (USD)</Label>
          <Input id="rp-threshold" inputMode="decimal" value={threshold} onChange={(e) => setThreshold(e.target.value)} placeholder="Current policy" className="w-44" aria-invalid={invalid} />
        </div>
        <div className="flex flex-col gap-1.5">
          <Label>Approvals</Label>
          <Select value={approvals} onValueChange={(v) => setApprovals(v as ReplayBody["approvals"])}>
            <SelectTrigger size="sm" className="w-40">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="approve">Approve all</SelectItem>
              <SelectItem value="reject">Reject all</SelectItem>
              <SelectItem value="recorded">As recorded</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <div className="flex flex-col gap-1.5">
          <Label>Proposals from</Label>
          <Select value={source} onValueChange={(v) => setSource(v as ReplayBody["source"])}>
            <SelectTrigger size="sm" className="w-40">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="store">Stored proposals</SelectItem>
              <SelectItem value="live">Live scan</SelectItem>
            </SelectContent>
          </Select>
        </div>
        <Button onClick={run} disabled={m.isPending || invalid}>
          {m.isPending ? <Spinner data-icon="inline-start" /> : <RefreshCwIcon data-icon="inline-start" />}
          Replay
        </Button>
      </div>

      {data ? (
        <div className="flex flex-col gap-3">
          <div className="grid grid-cols-2 divide-x rounded-lg border sm:grid-cols-5 [&>div]:px-4 [&>div]:py-2.5">
            {[
              ["Proposals", data.summary?.total ?? data.rows.length],
              ["Changed", data.summary?.changed ?? 0],
              ["Path only", data.summary?.path_only ?? 0],
              ["Unchanged", data.summary?.unchanged ?? 0],
              ["Not routed", data.summary?.unrouted ?? 0],
            ].map(([label, v]) => (
              <div key={String(label)}>
                <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</div>
                <div className="text-3xl font-semibold tabular-nums">{v}</div>
              </div>
            ))}
          </div>
          <div className="flex items-center gap-2">
            <Switch id="rp-changed" checked={changedOnly} onCheckedChange={setChangedOnly} />
            <Label htmlFor="rp-changed">Changed rows only</Label>
          </div>
          <div className="max-h-[28rem] overflow-auto rounded-lg border">
            <table className="w-full text-sm">
              <thead className="sticky top-0 bg-muted text-xs uppercase tracking-wide text-muted-foreground">
                <tr>
                  <th className="px-3 py-2 text-left font-medium">Proposal</th>
                  <th className="px-3 py-2 text-right font-medium">Value</th>
                  <th className="px-3 py-2 text-left font-medium">Before</th>
                  <th className="px-3 py-2 text-left font-medium">After</th>
                  <th className="px-3 py-2 text-left font-medium">What changed</th>
                </tr>
              </thead>
              <tbody className="divide-y">
                {rows.map((r) => (
                  <tr key={r.proposal} className={cn("align-top", r.changed && "bg-amber-500/5")}>
                    <td className="px-3 py-2">
                      <Link href={proposalHref(r.proposal)} className="font-mono text-[0.8125rem] underline-offset-4 hover:underline">
                        {r.proposal}
                      </Link>
                      <div className="text-xs text-muted-foreground">{r.item}</div>
                    </td>
                    <td className="px-3 py-2 text-right tabular-nums">{r.value !== null && r.value !== undefined ? fmtUsd(r.value, true) : ""}</td>
                    <td className="px-3 py-2 text-xs">
                      <div>{r.before?.workflow}</div>
                      <div className="text-muted-foreground">{titleCase(r.before?.result ?? "")}</div>
                    </td>
                    <td className="px-3 py-2 text-xs">
                      <div>{r.after?.workflow}</div>
                      <div className="text-muted-foreground">{titleCase(r.after?.result ?? "")}</div>
                    </td>
                    <td className="px-3 py-2 text-xs">
                      {(r.changes ?? []).length ? (
                        <ul className="flex flex-col gap-0.5">
                          {(r.changes ?? []).map((c, i) => (
                            <li key={i}>
                              <span className="font-medium">{titleCase(c.field)}</span>
                              {c.field === "path" ? (
                                <span className="text-muted-foreground">
                                  {" "}
                                  {(c.added ?? []).length ? `+${(c.added ?? []).join(", ")}` : ""} {(c.removed ?? []).length ? `-${(c.removed ?? []).join(", ")}` : ""}
                                </span>
                              ) : (
                                <span className="text-muted-foreground">
                                  {" "}
                                  {fmtValue(c.before)} to {fmtValue(c.after)}
                                </span>
                              )}
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <span className="text-muted-foreground">No change</span>
                      )}
                    </td>
                  </tr>
                ))}
                {rows.length === 0 ? (
                  <tr>
                    <td colSpan={5} className="px-3 py-8 text-center text-muted-foreground">
                      {changedOnly ? "No proposal would route differently." : "No rows."}
                    </td>
                  </tr>
                ) : null}
              </tbody>
            </table>
          </div>
          {(data.caveats ?? []).length ? (
            <ul className="list-disc space-y-0.5 pl-5 text-xs text-muted-foreground">
              {(data.caveats ?? []).map((c, i) => (
                <li key={i}>{c}</li>
              ))}
            </ul>
          ) : null}
        </div>
      ) : null}
    </div>
  )
}

function ValidationPanel({ detail, onSelect }: { detail: WorkflowDetail; onSelect: (id: string) => void }) {
  const errors = (detail.validation?.errors ?? []).map(normalizeIssue)
  const warnings = (detail.validation?.warnings ?? []).map(normalizeIssue)
  if (!errors.length && !warnings.length) {
    return <EmptyPanel title="No validation errors or warnings" hint="Every action has a compensation, every write sits behind an approval or policy gate, and every failure reaches its reversal." className="py-8" />
  }
  const row = (i: ReturnType<typeof normalizeIssue>, bad: boolean, idx: number) => (
    <Alert key={`${bad}-${idx}`} variant={bad ? "destructive" : "default"}>
      <AlertTriangleIcon />
      <AlertTitle className="flex flex-wrap items-center gap-2">
        {i.code ? <span className="font-mono text-xs">{i.code}</span> : null}
        {i.node ? (
          <button type="button" className="font-mono text-xs underline underline-offset-4" onClick={() => onSelect(i.node)}>
            {i.node}
          </button>
        ) : null}
      </AlertTitle>
      <AlertDescription>{i.message}</AlertDescription>
    </Alert>
  )
  return (
    <div className="flex flex-col gap-2">
      {errors.map((e, i) => row(e, true, i))}
      {warnings.map((e, i) => row(e, false, i))}
    </div>
  )
}

function Inspector({
  detail,
  meta,
  nodeId,
  onClose,
  result,
}: {
  detail: WorkflowDetail
  meta: WorkflowMeta | undefined
  nodeId: string | null
  onClose: () => void
  result: SimResult | null
}) {
  const wf = detail.workflow
  const node: WfNode | undefined = wf.nodes.find((n) => n.id === nodeId)
  const params = node ? Object.entries(node).filter(([k]) => !["id", "type", "label"].includes(k)) : []
  const action = node && typeof node.action === "string" ? node.action : null
  const actionMeta = action ? meta?.actions?.[action] : null
  const gateKind = node && node.type === "gate" && typeof node.kind === "string" ? node.kind : null
  const gateMeta = gateKind ? meta?.gates?.[gateKind] : null
  const incoming = wf.edges.filter((e) => e.to === nodeId)
  const outgoing = wf.edges.filter((e) => e.from === nodeId)
  const step = result && result.workflow === wf.id ? result.steps.find((s) => s.node === nodeId) : undefined
  const label = (id: string) => wf.nodes.find((n) => n.id === id)?.label ?? id
  return (
    <Sheet open={!!node} onOpenChange={(o) => (o ? undefined : onClose())}>
      <SheetContent className="sm:max-w-lg">
        {node ? (
          <>
            <SheetHeader>
              <SheetTitle>{node.label ?? node.id}</SheetTitle>
              <SheetDescription className="flex flex-wrap items-center gap-2">
                <Badge variant="secondary">{titleCase(node.type)}</Badge>
                <Mono>{node.id}</Mono>
                {actionMeta?.system ? <SystemBadge system={actionMeta.system} /> : null}
              </SheetDescription>
            </SheetHeader>
            <div className="flex flex-1 flex-col gap-5 overflow-auto px-4 pb-4">
              {actionMeta ? (
                <section className="flex flex-col gap-1">
                  <h3 className="text-sm font-semibold">{actionMeta.title ?? action}</h3>
                  {actionMeta.reversal ? <p className="text-sm text-muted-foreground">Reversal: {actionMeta.reversal}</p> : null}
                </section>
              ) : null}
              {gateMeta?.description ? (
                <p className="text-sm text-muted-foreground">
                  {gateMeta.description}
                  {gateMeta.policy ? " Reads the live policy." : ""}
                </p>
              ) : null}

              <section className="flex flex-col gap-1.5">
                <h3 className="text-sm font-semibold">Parameters</h3>
                {params.length ? (
                  <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-4 gap-y-1.5 text-sm">
                    {params.map(([k, v]) => (
                      <React.Fragment key={k}>
                        <dt className="font-mono text-xs text-muted-foreground">{k}</dt>
                        <dd className="break-words">{fmtValue(v)}</dd>
                      </React.Fragment>
                    ))}
                  </dl>
                ) : (
                  <p className="text-sm text-muted-foreground">This node has no parameters.</p>
                )}
              </section>

              <section className="flex flex-col gap-1.5">
                <h3 className="text-sm font-semibold">Connections</h3>
                <ul className="flex flex-col gap-1 text-sm">
                  {incoming.map((e, i) => (
                    <li key={`in-${i}`} className="flex items-center gap-2">
                      <span className="text-xs text-muted-foreground">from</span>
                      <span>{label(e.from)}</span>
                      <CondBadge c={e.condition} />
                    </li>
                  ))}
                  {outgoing.map((e, i) => (
                    <li key={`out-${i}`} className="flex items-center gap-2">
                      <span className="text-xs text-muted-foreground">to</span>
                      <span>{label(e.to)}</span>
                      <CondBadge c={e.condition} />
                    </li>
                  ))}
                </ul>
              </section>

              <section className="flex flex-col gap-1.5">
                <h3 className="text-sm font-semibold">Last simulation</h3>
                {step ? (
                  <div className="flex flex-col gap-2 rounded-lg border p-3">
                    <div className="flex items-center gap-2">
                      <span className="text-xs text-muted-foreground">Took</span>
                      <CondBadge c={step.condition} />
                      <Link href={proposalHref(result?.proposal ?? "")} className="ml-auto font-mono text-xs underline-offset-4 hover:underline">
                        {result?.proposal}
                      </Link>
                    </div>
                    {step.summary ? <p className="text-sm">{step.summary}</p> : null}
                    <dl className="grid grid-cols-[max-content_minmax(0,1fr)] gap-x-3 gap-y-0.5 text-xs">
                      {Object.entries(step.evidence ?? {}).map(([k, v]) => (
                        <React.Fragment key={k}>
                          <dt className="font-mono text-muted-foreground">{k}</dt>
                          <dd>
                            <EvidenceValue k={k} v={v} />
                          </dd>
                        </React.Fragment>
                      ))}
                    </dl>
                  </div>
                ) : (
                  <p className="text-sm text-muted-foreground">The selected simulation did not reach this node. Run a simulation and pick a proposal to see its evidence here.</p>
                )}
              </section>
            </div>
          </>
        ) : null}
      </SheetContent>
    </Sheet>
  )
}

function Body({ detail, meta }: { detail: WorkflowDetail; meta: WorkflowMeta | undefined }) {
  const wf = detail.workflow
  const [sim, setSim] = React.useState<SimulateResponse | null>(null)
  const [selectedProposal, setSelectedProposal] = React.useState<string | null>(null)
  const [node, setNode] = React.useState<string | null>(null)
  const [failOn, setFailOn] = React.useState(false)
  const [failNode, setFailNode] = React.useState("")

  const result = sim?.results.find((r) => r.proposal === selectedProposal) ?? null
  const onCanvas = result && result.workflow === wf.id ? result : null
  const failList = failOn ? [failNode || (wf.nodes.find((n) => n.type === "action" || n.type === "reconcile")?.id ?? "")].filter(Boolean) : []
  const applies = appliesToText(wf.applies_to)
  const errors = detail.validation?.errors?.length ?? 0
  const warnings = detail.validation?.warnings?.length ?? 0

  return (
    <div className="flex flex-col gap-5">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 text-sm">
        <StatusBadge status={detail.validation?.valid === false ? "failed" : "reconciled"} label={detail.validation?.valid === false ? `${errors} errors` : "Valid"} />
        {warnings ? <StatusBadge status="proposed" label={`${warnings} warnings`} /> : null}
        <span className="text-muted-foreground">
          {wf.nodes.length} nodes, {wf.edges.length} edges
        </span>
        {applies.map((a) => (
          <span key={a} className="rounded-md border bg-muted px-2 py-0.5 text-xs">
            {a}
          </span>
        ))}
        <span className="text-xs text-muted-foreground">
          Read only. Click a node to inspect it. Numbers on nodes show the order of the simulated path.
        </span>
      </div>

      <div className="h-[28rem] overflow-hidden rounded-lg border bg-muted/20">
        <WorkflowCanvas detail={detail} meta={meta} result={onCanvas} failNodes={failList} selected={node} onSelect={setNode} />
      </div>

      <Tabs defaultValue="simulate">
        <TabsList>
          <TabsTrigger value="simulate">Simulate</TabsTrigger>
          <TabsTrigger value="replay">Replay</TabsTrigger>
          <TabsTrigger value="validation">
            Validation
            {errors + warnings > 0 ? <span className="ml-1 rounded bg-primary/10 px-1.5 text-xs tabular-nums">{errors + warnings}</span> : null}
          </TabsTrigger>
        </TabsList>
        <TabsContent value="simulate" className="pt-3">
          <SimulationPanel
            wf={wf}
            failOn={failOn}
            setFailOn={setFailOn}
            failNode={failNode}
            setFailNode={setFailNode}
            sim={sim}
            onResult={(r) => {
              setSim(r)
              setSelectedProposal(r.results.find((x) => x.workflow === wf.id)?.proposal ?? r.results[0]?.proposal ?? null)
            }}
            selectedProposal={selectedProposal}
            setSelectedProposal={setSelectedProposal}
          />
        </TabsContent>
        <TabsContent value="replay" className="pt-3">
          <ReplayPanel />
        </TabsContent>
        <TabsContent value="validation" className="pt-3">
          <ValidationPanel detail={detail} onSelect={setNode} />
        </TabsContent>
      </Tabs>

      <Inspector detail={detail} meta={meta} nodeId={node} onClose={() => setNode(null)} result={result} />
    </div>
  )
}

export function WorkflowDetailView() {
  const params = useParams<{ id: string }>()
  const id = decodeURIComponent(String(params.id ?? ""))
  const q = useApiQuery(`/workflows/${encodeURIComponent(id)}`, workflowDetail)
  const meta = useApiQuery("/workflows/meta", workflowMeta)
  const unavailable = q.isError && isNotFound(q.error)
  return (
    <Page
      wide
      title={q.data?.workflow.name ?? `Workflow ${id}`}
      description={q.data?.workflow.description ?? "Typed nodes joined by conditional edges. The simulator walks real proposals through the graph without writing anything."}
      actions={
        <Button asChild variant="outline">
          <Link href="/workflows">
            <ArrowLeftIcon data-icon="inline-start" />
            All workflows
          </Link>
        </Button>
      }
    >
      {unavailable ? (
        <EmptyPanel icon={<WorkflowIcon className="size-6" />} title="Workflow not found" hint={`The console has no workflow with the id ${id}.`} />
      ) : (
        <Query q={q}>{(d) => <Body key={d.workflow.id} detail={d} meta={meta.data} />}</Query>
      )}
    </Page>
  )
}
