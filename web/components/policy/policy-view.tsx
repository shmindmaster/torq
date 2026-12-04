"use client"

import * as React from "react"
import Link from "next/link"
import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { zodResolver } from "@hookform/resolvers/zod"
import { ArrowRightIcon, ShieldCheckIcon } from "lucide-react"
import { useForm } from "react-hook-form"
import { toast } from "sonner"
import { z } from "zod"

import { Panel } from "@/components/overview/panel"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, ErrorPanel, Query, SkeletonRows } from "@/components/shared/states"
import { CriticalityBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { useApp } from "@/components/shell/providers"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field"
import { Input } from "@/components/ui/input"
import { Skeleton } from "@/components/ui/skeleton"
import { Switch } from "@/components/ui/switch"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Textarea } from "@/components/ui/textarea"
import { PROPOSAL_TYPES } from "@/lib/domain"
import { fmtUsd, titleCase } from "@/lib/fmt"
import { cn } from "@/lib/utils"
import { apiPost } from "@/lib/api/core"
import { useApiMutation, useApiQuery } from "@/lib/api/hooks"
import {
  ROUTES,
  getPath,
  guardrailsSchema,
  nestChanges,
  policySchema,
  previewSchema,
  saveSchema,
  type ChangeRow,
  type GuardrailField,
  type GuardrailsData,
  type PreviewData,
} from "@/lib/api/policy"

// ---------------------------------------------------------------- helpers

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = React.useState(value)
  React.useEffect(() => {
    const t = window.setTimeout(() => setV(value), ms)
    return () => window.clearTimeout(t)
  }, [value, ms])
  return v
}

function fmtValue(v: unknown, key?: string): string {
  if (v === null || v === undefined) return "n/a"
  if (typeof v === "boolean") return v ? "Yes" : "No"
  if (typeof v === "number") return key && /value|cost|threshold/i.test(key) ? fmtUsd(v, v % 1 !== 0) : v.toLocaleString("en-US")
  if (Array.isArray(v)) return v.length ? v.map(String).join(", ") : "none"
  if (typeof v === "object") return JSON.stringify(v)
  return String(v)
}

const ROUTE_TONE: Record<string, string> = {
  "auto-approve": "bg-blue-500/10 text-blue-700 border-blue-500/25 dark:text-blue-300",
  "human approval (mandatory)": "bg-amber-500/10 text-amber-700 border-amber-500/30 dark:text-amber-300",
  "human approval (default review)": "bg-muted text-muted-foreground border-border",
  informational: "bg-muted text-muted-foreground border-border",
}
const ROUTE_BAR: Record<string, string> = {
  "auto-approve": "bg-blue-500",
  "human approval (mandatory)": "bg-amber-500",
  "human approval (default review)": "bg-muted-foreground/60",
  informational: "bg-muted-foreground/30",
}

function RouteChip({ route }: { route: string | null | undefined }) {
  const r = route ?? "n/a"
  return <span className={cn("inline-flex whitespace-nowrap rounded-md border px-2 py-0.5 text-xs font-medium", ROUTE_TONE[r] ?? ROUTE_TONE.informational)}>{titleCase(r)}</span>
}

// ---------------------------------------------------------------- effective policy

const GROUPS: { title: string; keys: string[] }[] = [
  { title: "Approval", keys: ["approval_value_threshold", "always_approve_criticality", "requisition_requires_approval", "auto_approve"] },
  { title: "Detection", keys: ["eo_idle_months", "reconcile_tolerance", "active_wo_statuses", "harmonize"] },
  { title: "Execution", keys: ["sto_mode", "requisition_system", "transfer_days", "transfer_cost"] },
  { title: "Risk scoring", keys: ["risk_weights", "risk_levels"] },
]

const LABELS: Record<string, string> = {
  approval_value_threshold: "Approval value threshold",
  always_approve_criticality: "Criticality that always needs a person",
  requisition_requires_approval: "Purchases need approval",
  "auto_approve.enabled": "Auto-approve switched on",
  "auto_approve.criticality": "Auto-approve criticality",
  "auto_approve.max_value": "Auto-approve maximum value",
  "auto_approve.types": "Auto-approve proposal types",
  "auto_approve.scopes": "Auto-approve scopes",
  eo_idle_months: "Excess and obsolete after (months idle)",
  reconcile_tolerance: "Reconciliation tolerance (units)",
  active_wo_statuses: "Work order statuses that create demand",
  sto_mode: "Stock transport order mode",
  requisition_system: "Purchase requisition system",
  "transfer_days.intra_plant": "Transit days, inside a plant",
  "transfer_days.cross_plant": "Transit days, between plants",
  "transfer_cost.intra_plant": "Transfer cost, inside a plant",
  "transfer_cost.cross_plant": "Transfer cost, between plants",
  "harmonize.merge_min": "Duplicate merge threshold",
  "harmonize.block_min": "Duplicate block threshold",
  "harmonize.warn_text_min": "Duplicate warning threshold",
  "risk_levels.high": "High risk from score",
  "risk_levels.medium": "Medium risk from score",
}

function flatten(value: unknown, path: string): { path: string; value: unknown }[] {
  if (value && typeof value === "object" && !Array.isArray(value)) {
    return Object.entries(value as Record<string, unknown>).flatMap(([k, v]) => flatten(v, path ? `${path}.${k}` : k))
  }
  return [{ path, value }]
}

function labelOf(path: string) {
  return LABELS[path] ?? titleCase(path.replace(/\./g, " "))
}

function ValueChips({ path, value }: { path: string; value: unknown }) {
  if (Array.isArray(value)) {
    if (!value.length) return <span className="text-muted-foreground">none</span>
    return (
      <span className="flex flex-wrap justify-end gap-1">
        {value.map((x) =>
          /criticality/.test(path) ? <CriticalityBadge key={String(x)} value={String(x)} /> : (
            <span key={String(x)} className="rounded-md border bg-muted/50 px-1.5 py-0.5 font-mono text-xs">
              {PROPOSAL_TYPES[String(x)]?.label ?? String(x)}
            </span>
          )
        )}
      </span>
    )
  }
  if (typeof value === "boolean") {
    return <span className={cn("rounded-md px-1.5 py-0.5 text-xs font-medium", value ? "bg-emerald-500/10 text-emerald-700 dark:text-emerald-300" : "bg-muted text-muted-foreground")}>{value ? "On" : "Off"}</span>
  }
  return <Mono>{fmtValue(value, path)}</Mono>
}

function EffectivePolicy({ policy }: { policy: Record<string, unknown> }) {
  const known = new Set(GROUPS.flatMap((g) => g.keys))
  const other = Object.keys(policy).filter((k) => !known.has(k) && !k.startsWith("_"))
  const groups = [...GROUPS, ...(other.length ? [{ title: "Other", keys: other }] : [])]
  const note = typeof policy["_note"] === "string" ? (policy["_note"] as string) : null
  return (
    <Panel title="Effective policy" description={note ?? "The shipped policy file with any saved guardrails on top."}>
      <div className="flex flex-col divide-y">
        {groups.map((g) => {
          const rows = g.keys.filter((k) => k in policy).flatMap((k) => flatten(policy[k], k))
          if (!rows.length) return null
          return (
            <section key={g.title} className="px-4 py-3">
              <h3 className="mb-2 text-xs font-medium uppercase tracking-wide text-muted-foreground">{g.title}</h3>
              <dl className="flex flex-col gap-1.5">
                {rows.map((r) => (
                  <div key={r.path} className="flex items-start justify-between gap-4 text-sm">
                    <dt className="text-muted-foreground">{labelOf(r.path)}</dt>
                    <dd className="text-right">
                      <ValueChips path={r.path} value={r.value} />
                    </dd>
                  </div>
                ))}
              </dl>
            </section>
          )
        })}
      </div>
    </Panel>
  )
}

// ---------------------------------------------------------------- guardrails editor

type DraftVal = string | boolean | string[]
type Draft = Record<string, DraftVal>

const CHIPS: Record<string, { value: string; label: string }[]> = {
  criticality: [
    { value: "A", label: "A" },
    { value: "B", label: "B" },
    { value: "C", label: "C" },
  ],
  types: [
    { value: "transfer", label: "Transfer" },
    { value: "requisition", label: "Purchase requisition" },
  ],
  scopes: [
    { value: "intra_plant", label: "Inside one plant" },
    { value: "cross_plant", label: "Between plants" },
  ],
}

function draftFrom(fields: GuardrailField[], values: Record<string, unknown>): Draft {
  const d: Draft = {}
  for (const f of fields) {
    const v = getPath(values, f.key)
    d[f.key] = f.kind === "number" ? String(v ?? "") : f.kind === "bool" ? v === true : Array.isArray(v) ? v.map(String) : []
  }
  return d
}

const sameList = (a: unknown[], b: unknown[]) => [...a].map(String).sort().join("|") === [...b].map(String).sort().join("|")

function parseDraft(fields: GuardrailField[], values: Record<string, unknown>, draft: Draft) {
  const edits: Record<string, unknown> = {}
  const errors: Record<string, string> = {}
  for (const f of fields) {
    const cur = getPath(values, f.key)
    const d = draft[f.key]
    if (f.kind === "number") {
      const s = String(d ?? "").trim()
      const n = Number(s)
      if (s === "" || Number.isNaN(n)) errors[f.key] = "Enter a number."
      else if (n < 0) errors[f.key] = "Must be zero or more."
      else if (f.key === "eo_idle_months" && n === 0) errors[f.key] = "Must be above zero."
      else if (n !== cur) edits[f.key] = n
    } else if (f.kind === "bool") {
      if (d !== cur) edits[f.key] = d
    } else if (Array.isArray(d)) {
      if (!Array.isArray(cur) || !sameList(d, cur)) edits[f.key] = d
    }
  }
  return { edits, errors }
}

function ChipSet({ options, value, onChange, label }: { options: { value: string; label: string }[]; value: string[]; onChange: (v: string[]) => void; label: string }) {
  return (
    <div role="group" aria-label={label} className="flex flex-wrap justify-end gap-1.5">
      {options.map((o) => {
        const on = value.includes(o.value)
        return (
          <button
            key={o.value}
            type="button"
            aria-pressed={on}
            onClick={() => onChange(on ? value.filter((x) => x !== o.value) : [...value, o.value])}
            className={cn(
              "rounded-md border px-2.5 py-1 text-sm transition-colors focus-visible:ring-2 focus-visible:ring-ring focus-visible:outline-none",
              on ? "border-primary/50 bg-primary/10 font-medium text-primary" : "bg-background text-muted-foreground hover:bg-muted"
            )}
          >
            {o.label}
          </button>
        )
      })}
    </div>
  )
}

const saveForm = z.object({ reason: z.string().trim().min(1, "A reason is required to change a guardrail.") })
type SaveValues = z.infer<typeof saveForm>

function SaveDialog({
  edits,
  fields,
  values,
  onClose,
}: {
  edits: Record<string, unknown>
  fields: GuardrailField[]
  values: Record<string, unknown>
  onClose: () => void
}) {
  const { actor } = useApp()
  const form = useForm<SaveValues>({ resolver: zodResolver(saveForm), defaultValues: { reason: "" } })
  const save = useApiMutation("/guardrails", saveSchema, ["/guardrails", "/policy", "/proposals", "/exceptions", "/overview", "/audit", "/value", "/analyze"])
  const onSubmit = form.handleSubmit((v) => {
    save.mutate(
      { changes: nestChanges(edits), approver: actor, reason: v.reason.trim() },
      {
        onSuccess: (r) => {
          toast.success(`Guardrails saved${r.changed?.length ? `: ${r.changed.join(", ")}` : ""}. Proposals were re-scored. The shipped policy file is untouched.`)
          onClose()
        },
        onError: (e) => toast.error(`Could not save guardrails: ${e.message}`),
      }
    )
  })
  return (
    <Dialog open onOpenChange={(o) => (!o && !save.isPending ? onClose() : undefined)}>
      <DialogContent className="sm:max-w-lg">
        <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
          <DialogHeader>
            <DialogTitle>Save guardrails</DialogTitle>
            <DialogDescription>
              Recorded in the audit log under your name, {actor}, with the before and after values. Open proposals are re-scored under the new rules.
            </DialogDescription>
          </DialogHeader>
          <ul className="flex flex-col gap-1.5 rounded-lg border bg-muted/40 p-3 text-sm">
            {Object.entries(edits).map(([k, v]) => {
              const f = fields.find((x) => x.key === k)
              return (
                <li key={k} className="flex flex-wrap items-baseline gap-x-2">
                  <span className="font-medium">{f?.label ?? labelOf(k)}</span>
                  <span className="text-muted-foreground">
                    {fmtValue(getPath(values, k), k)} to <span className="font-medium text-foreground">{fmtValue(v, k)}</span>
                  </span>
                </li>
              )
            })}
          </ul>
          <Field data-invalid={!!form.formState.errors.reason}>
            <FieldLabel htmlFor="guardrail-reason">Reason (required)</FieldLabel>
            <Textarea id="guardrail-reason" rows={3} autoFocus aria-invalid={!!form.formState.errors.reason} placeholder="Why this change is justified" {...form.register("reason")} />
            <FieldError errors={[form.formState.errors.reason]} />
            <FieldDescription>Approver: {actor}</FieldDescription>
          </Field>
          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose} disabled={save.isPending}>
              Cancel
            </Button>
            <Button type="submit" disabled={save.isPending}>
              {save.isPending ? "Saving" : "Save guardrails"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

function ChangeTable({ rows, showRoute }: { rows: ChangeRow[]; showRoute?: boolean }) {
  return (
    <div className="max-h-96 overflow-auto">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Proposal</TableHead>
            <TableHead>Item</TableHead>
            <TableHead>Type</TableHead>
            <TableHead>Crit.</TableHead>
            <TableHead className="text-right">Value</TableHead>
            <TableHead>{showRoute ? "Route" : "Route change"}</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rows.map((r) => (
            <TableRow key={r.id}>
              <TableCell>
                <Link href={`/proposals/${r.id}`} className="text-primary hover:underline">
                  <Mono>{r.id}</Mono>
                </Link>
              </TableCell>
              <TableCell>
                <Mono>{r.item ?? "n/a"}</Mono>
              </TableCell>
              <TableCell>{PROPOSAL_TYPES[r.type ?? ""]?.label ?? r.type}</TableCell>
              <TableCell>{r.criticality ? <CriticalityBadge value={r.criticality} /> : null}</TableCell>
              <TableCell className="text-right tabular-nums">{fmtUsd(r.value)}</TableCell>
              <TableCell>
                {showRoute ? (
                  <RouteChip route={r.route} />
                ) : (
                  <span className="inline-flex items-center gap-2">
                    <RouteChip route={r.from} />
                    <ArrowRightIcon className="size-3.5 text-muted-foreground" />
                    <RouteChip route={r.to} />
                  </span>
                )}
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

function RouteBars({ preview }: { preview: PreviewData }) {
  const before = preview.routes_before ?? {}
  const after = preview.routes_after ?? {}
  const routes = [...ROUTES, ...Object.keys({ ...before, ...after }).filter((r) => !ROUTES.includes(r))]
  const max = Math.max(1, ...routes.map((r) => Math.max(before[r] ?? 0, after[r] ?? 0)))
  return (
    <div className="flex flex-col gap-3 p-4">
      <div className="flex items-center gap-4 text-xs text-muted-foreground">
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2 w-4 rounded-sm bg-muted-foreground/30" /> Current rules
        </span>
        <span className="inline-flex items-center gap-1.5">
          <span className="h-2 w-4 rounded-sm bg-primary" /> With your edits
        </span>
      </div>
      {routes.map((r) => {
        const b = before[r] ?? 0
        const a = after[r] ?? 0
        const d = a - b
        return (
          <div key={r} className="grid grid-cols-[11rem_minmax(0,1fr)_7rem] items-center gap-3 text-sm">
            <span className="text-muted-foreground">{titleCase(r)}</span>
            <div className="flex flex-col gap-1">
              <div className="h-2 overflow-hidden rounded-full bg-muted">
                <div className="h-full rounded-full bg-muted-foreground/40 transition-all" style={{ width: `${(b / max) * 100}%` }} />
              </div>
              <div className="h-2 overflow-hidden rounded-full bg-muted">
                <div className={cn("h-full rounded-full transition-all", ROUTE_BAR[r] ?? "bg-primary")} style={{ width: `${(a / max) * 100}%` }} />
              </div>
            </div>
            <span className="text-right tabular-nums">
              {b} to {a}{" "}
              <span className={cn("text-xs font-medium", d > 0 ? "text-emerald-600 dark:text-emerald-400" : d < 0 ? "text-red-600 dark:text-red-400" : "text-muted-foreground")}>
                {d > 0 ? `+${d}` : d}
              </span>
            </span>
          </div>
        )
      })}
    </div>
  )
}

function WhatIf({ editsKey, hasEdits, hasErrors }: { editsKey: string; hasEdits: boolean; hasErrors: boolean }) {
  const debounced = useDebounced(editsKey, 450)
  const q = useQuery<PreviewData, Error>({
    queryKey: ["api", "/guardrails/preview", debounced],
    queryFn: () => apiPost("/guardrails/preview", { changes: nestChanges(JSON.parse(debounced) as Record<string, unknown>) }, previewSchema),
    enabled: hasEdits && debounced !== "{}",
    placeholderData: keepPreviousData,
    retry: false,
    staleTime: 0,
  })
  const settling = hasEdits && (editsKey !== debounced || q.isFetching)

  if (!hasEdits) {
    return (
      <Panel title="What-if" description="Edit a guardrail to see where every proposal would go. Nothing is stored by a preview.">
        <EmptyPanel className="m-4 border-0" icon={<ShieldCheckIcon className="size-6" />} title="No edits yet" hint="Change a value on the left. The comparison updates as you type." />
      </Panel>
    )
  }
  const p = q.data
  return (
    <Panel
      title="What-if"
      description={settling ? "Updating the comparison" : "Live comparison against the current snapshot. Nothing is stored by a preview."}
      count={p ? `${p.changes.length} change route` : undefined}
    >
      {q.isError ? (
        <div className="p-4">
          <ErrorPanel error={q.error} onRetry={() => q.refetch()} />
        </div>
      ) : !p ? (
        <div className="p-4">
          <SkeletonRows rows={4} />
        </div>
      ) : (
        <div className={cn("flex flex-col divide-y transition-opacity", settling && "opacity-60")}>
          {hasErrors ? <p className="px-4 py-2 text-xs text-amber-700 dark:text-amber-300">Some fields have errors and are left out of this preview.</p> : null}
          <RouteBars preview={p} />
          <div className="px-4 py-3 text-sm text-muted-foreground">
            <span className="font-medium text-foreground">{p.changes.length}</span> proposals change route, <span className="font-medium text-foreground">{p.unchanged ?? 0}</span> stay put
            {p.gone?.length ? <>, {p.gone.length} drop out</> : null}
            {p.new?.length ? <>, {p.new.length} appear</> : null}.
          </div>
          {p.changes.length ? <ChangeTable rows={p.changes} /> : <p className="px-4 py-4 text-sm text-muted-foreground">No proposal changes route under these edits.</p>}
          {p.new?.length ? (
            <div>
              <h3 className="px-4 pt-3 text-xs font-medium uppercase tracking-wide text-muted-foreground">Appear under the new rules</h3>
              <ChangeTable rows={p.new} showRoute />
            </div>
          ) : null}
          {p.gone?.length ? (
            <div>
              <h3 className="px-4 pt-3 text-xs font-medium uppercase tracking-wide text-muted-foreground">Drop out under the new rules</h3>
              <ChangeTable rows={p.gone} showRoute />
            </div>
          ) : null}
        </div>
      )}
    </Panel>
  )
}

function GuardrailsEditor({ data }: { data: GuardrailsData }) {
  const [draft, setDraft] = React.useState<Draft>(() => draftFrom(data.fields, data.values))
  const [saving, setSaving] = React.useState(false)
  const { edits, errors } = React.useMemo(() => parseDraft(data.fields, data.values, draft), [data.fields, data.values, draft])
  const editsKey = JSON.stringify(edits)
  const hasEdits = Object.keys(edits).length > 0
  const hasErrors = Object.keys(errors).length > 0
  const defaults = data.defaults ?? null

  const set = (key: string, v: DraftVal) => setDraft((d) => ({ ...d, [key]: v }))

  return (
    <div className="flex min-w-0 flex-col gap-6">
      <Panel
        title="Guardrails"
        description="The few rules that decide who approves what. Edit, review the what-if below, then save with a reason."
        actions={
          <>
            <span
              className={cn(
                "rounded-md border px-2 py-0.5 text-xs font-medium",
                data.overridden ? "border-amber-500/30 bg-amber-500/10 text-amber-700 dark:text-amber-300" : "bg-muted text-muted-foreground"
              )}
            >
              {data.overridden ? "Saved override active" : "Shipped values"}
            </span>
            {defaults ? (
              <Button variant="ghost" size="sm" onClick={() => setDraft(draftFrom(data.fields, defaults))}>
                Restore shipped values
              </Button>
            ) : null}
          </>
        }
      >
        <ul className="flex flex-col divide-y">
          {data.fields.map((f) => {
            const d = draft[f.key]
            const changed = f.key in edits
            const err = errors[f.key]
            const def = defaults ? getPath(defaults, f.key) : undefined
            return (
              <li key={f.key} className={cn("grid items-center gap-x-6 gap-y-2 px-4 py-3 md:grid-cols-[minmax(0,1fr)_minmax(0,18rem)]", changed && "bg-primary/5")}>
                <div className="min-w-0">
                  <div className="flex flex-wrap items-center gap-2">
                    <label htmlFor={`g-${f.key}`} className="text-sm font-medium">
                      {f.label ?? labelOf(f.key)}
                    </label>
                    {changed ? <span className="rounded bg-primary/10 px-1.5 py-px text-[11px] font-semibold text-primary">Edited</span> : null}
                  </div>
                  {f.help ? <p className="text-xs text-muted-foreground">{f.help}</p> : null}
                  {def !== undefined && fmtValue(def, f.key) !== fmtValue(getPath(data.values, f.key), f.key) ? (
                    <p className="text-xs text-muted-foreground">Shipped value: {fmtValue(def, f.key)}</p>
                  ) : null}
                  {err ? (
                    <p role="alert" className="text-xs text-red-600 dark:text-red-400">
                      {err}
                    </p>
                  ) : null}
                </div>
                <div className="flex justify-start md:justify-end">
                  {f.kind === "number" ? (
                    <Input
                      id={`g-${f.key}`}
                      type="number"
                      inputMode="decimal"
                      min={0}
                      step="any"
                      className="w-40 text-right tabular-nums"
                      aria-invalid={!!err}
                      value={typeof d === "string" ? d : ""}
                      onChange={(e) => set(f.key, e.target.value)}
                    />
                  ) : f.kind === "bool" ? (
                    <Switch id={`g-${f.key}`} checked={d === true} onCheckedChange={(v) => set(f.key, v)} />
                  ) : (
                    <ChipSet
                      label={f.label ?? f.key}
                      options={CHIPS[f.kind] ?? []}
                      value={Array.isArray(d) ? d : []}
                      onChange={(v) => set(f.key, v)}
                    />
                  )}
                </div>
              </li>
            )
          })}
        </ul>
        <div className="flex flex-wrap items-center justify-between gap-3 border-t px-4 py-3">
          <p className="text-xs text-muted-foreground">
            Saving writes a runtime override and an audit event. The shipped policy file is not modified, and a data reset returns to it.
          </p>
          <div className="flex items-center gap-2">
            <Button variant="outline" size="sm" disabled={!hasEdits} onClick={() => setDraft(draftFrom(data.fields, data.values))}>
              Discard edits
            </Button>
            <Button size="sm" disabled={!hasEdits || hasErrors} onClick={() => setSaving(true)}>
              Save guardrails
            </Button>
          </div>
        </div>
      </Panel>

      <WhatIf editsKey={editsKey} hasEdits={hasEdits} hasErrors={hasErrors} />
      {saving ? <SaveDialog edits={edits} fields={data.fields} values={data.values} onClose={() => setSaving(false)} /> : null}
    </div>
  )
}

export function PolicyView() {
  const guardrails = useApiQuery("/guardrails", guardrailsSchema)
  const policy = useApiQuery("/policy", policySchema)
  return (
    <Page title="Policy" description="Who approves what, and how the agent scores risk. Change a guardrail and see its effect on every open proposal before you save.">
      <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_26rem]">
        <Query q={guardrails} skeleton={<Skeleton className="h-96 w-full" />}>
          {(g) => <GuardrailsEditor key={JSON.stringify(g.values)} data={g} />}
        </Query>
        <Query q={policy} skeleton={<Skeleton className="h-96 w-full" />}>
          {(p) => <EffectivePolicy policy={p} />}
        </Query>
      </div>
    </Page>
  )
}
