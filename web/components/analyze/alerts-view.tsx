"use client"

import * as React from "react"
import Link from "next/link"
import { PencilIcon, PlayIcon, PlusIcon, Trash2Icon } from "lucide-react"
import { toast } from "sonner"

import { LabeledSelect } from "@/components/analyze/controls"
import { TextBlock, toJsonText } from "@/components/analyze/json-block"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { CriticalityBadge, StatusBadge, StatusDot } from "@/components/shared/status-badge"
import type { StatusTone } from "@/lib/domain"
import { Mono } from "@/components/shared/system-badge"
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion"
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
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Sheet, SheetContent, SheetDescription, SheetFooter, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Switch } from "@/components/ui/switch"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Textarea } from "@/components/ui/textarea"
import {
  alertsSchema,
  describeRule,
  evaluateSchema,
  evidenceHref,
  okSchema,
  ruleSaveSchema,
  type AlertEvent,
  type AlertRule,
  type EvaluateResult,
  type OkResult,
  type RuleSaveResult,
} from "@/lib/api/analyze"
import { useApiMutation, useApiQuery } from "@/lib/api/hooks"
import { fmtDateTime, relTime, titleCase } from "@/lib/fmt"
import { proposalHref } from "@/lib/links"

const SEVERITY_TONE: Record<string, StatusTone> = { critical: "danger", high: "warning", medium: "info", low: "neutral" }
const HISTORY_PAGE = 40

function SeverityBadge({ severity }: { severity: string }) {
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-2 py-0.5 text-xs font-medium">
      <StatusDot tone={SEVERITY_TONE[severity] ?? "neutral"} />
      {titleCase(severity)}
    </span>
  )
}

function errMessage(e: unknown): string {
  return e instanceof Error ? e.message : "The request failed."
}

/* ------------------------------------------------------------------ rule editor */

type RuleBody = Record<string, unknown>

function RuleSheet({
  rule,
  types,
  severities,
  roles,
  saving,
  onClose,
  onSave,
}: {
  rule: AlertRule | null
  types: string[]
  severities: string[]
  roles: { role: string; title: string }[]
  saving: boolean
  onClose: () => void
  onSave: (body: RuleBody) => void
}) {
  const editing = rule !== null
  const [id, setId] = React.useState(rule?.id ?? "")
  const [name, setName] = React.useState(rule?.name ?? "")
  const [type, setType] = React.useState(rule?.type ?? types[0] ?? "")
  const [severity, setSeverity] = React.useState(rule?.severity ?? severities[0] ?? "")
  const [role, setRole] = React.useState(rule?.notify_role ?? roles[0]?.role ?? "")
  const [enabled, setEnabled] = React.useState(rule?.enabled ?? true)
  const [params, setParams] = React.useState(toJsonText(rule?.params ?? {}))
  const [error, setError] = React.useState("")

  function submit() {
    let parsed: unknown
    try {
      parsed = JSON.parse(params)
    } catch {
      setError("Parameters are not valid JSON.")
      return
    }
    if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
      setError("Parameters must be a JSON object.")
      return
    }
    if (!id.trim()) {
      setError("A rule needs an id.")
      return
    }
    setError("")
    const body: RuleBody = { id: id.trim(), name: name.trim() || id.trim(), severity, notify_role: role, enabled, params: parsed }
    if (!editing) body.type = type
    onSave(body)
  }

  return (
    <Sheet open onOpenChange={(o) => (o ? undefined : onClose())}>
      <SheetContent side="right" className="w-full sm:max-w-lg">
        <SheetHeader>
          <SheetTitle>{editing ? `Edit rule ${rule.id}` : "New alert rule"}</SheetTitle>
          <SheetDescription>
            Rules are checked when you press Evaluate now. A matching rule records an event and drafts a notification. Nothing is sent.
          </SheetDescription>
        </SheetHeader>
        <div className="flex flex-1 flex-col gap-4 overflow-y-auto px-4">
          <div>
            <label htmlFor="rule-id" className="mb-1 block text-xs font-medium text-muted-foreground">
              Rule id
            </label>
            <Input id="rule-id" value={id} onChange={(e) => setId(e.target.value)} disabled={editing} placeholder="critical_unapproved" className="font-mono" />
          </div>
          <div>
            <label htmlFor="rule-name" className="mb-1 block text-xs font-medium text-muted-foreground">
              Name
            </label>
            <Input id="rule-name" value={name} onChange={(e) => setName(e.target.value)} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <LabeledSelect
              label="Type"
              value={type}
              onChange={setType}
              options={types.map((t) => ({ value: t, label: titleCase(t) }))}
            />
            <LabeledSelect
              label="Severity"
              value={severity}
              onChange={setSeverity}
              options={severities.map((s) => ({ value: s, label: titleCase(s) }))}
            />
          </div>
          <LabeledSelect
            label="Notify role"
            value={role}
            onChange={setRole}
            options={roles.map((r) => ({ value: r.role, label: `${r.title} (${r.role})` }))}
          />
          <label className="flex items-center gap-2 text-sm">
            <Switch checked={enabled} onCheckedChange={setEnabled} aria-label="Rule enabled" />
            Rule is enabled
          </label>
          <div>
            <label htmlFor="rule-params" className="mb-1 block text-xs font-medium text-muted-foreground">
              Parameters (JSON)
            </label>
            <Textarea id="rule-params" value={params} onChange={(e) => setParams(e.target.value)} rows={8} className="font-mono text-[0.8125rem]" spellCheck={false} />
            <p className="mt-1 text-xs text-muted-foreground">
              Unapproved age: criticality list and hours. Error rate: system, threshold_pct, window_minutes, min_calls. Drift and compensation: criticality list.
            </p>
          </div>
          {error ? (
            <p role="alert" className="text-sm text-red-600 dark:text-red-400">
              {error}
            </p>
          ) : null}
        </div>
        <SheetFooter>
          <Button onClick={submit} disabled={saving}>
            {saving ? "Saving" : editing ? "Save changes" : "Create rule"}
          </Button>
          <Button variant="outline" onClick={onClose}>
            Cancel
          </Button>
        </SheetFooter>
      </SheetContent>
    </Sheet>
  )
}

/* ------------------------------------------------------------------ rules table */

function RulesTable({
  rules,
  severities,
  roles,
  onPatch,
  onEdit,
  onDelete,
  busy,
}: {
  rules: AlertRule[]
  severities: string[]
  roles: { role: string; title: string }[]
  onPatch: (id: string, patch: RuleBody) => void
  onEdit: (r: AlertRule) => void
  onDelete: (id: string) => void
  busy: boolean
}) {
  if (rules.length === 0) {
    return <EmptyPanel title="No alert rules" hint="Create a rule to be warned when approvals wait too long, calls fail or stock drifts." />
  }
  return (
    <div className="overflow-x-auto rounded-lg border">
      <Table>
        <TableHeader>
          <TableRow>
            <TableHead>Rule</TableHead>
            <TableHead>Watches</TableHead>
            <TableHead>Severity</TableHead>
            <TableHead>Notifies</TableHead>
            <TableHead>Enabled</TableHead>
            <TableHead className="text-right">Actions</TableHead>
          </TableRow>
        </TableHeader>
        <TableBody>
          {rules.map((r) => (
            <TableRow key={r.id} className={r.enabled === false ? "opacity-60" : undefined}>
              <TableCell>
                <div className="font-medium">{r.name}</div>
                <Mono className="text-muted-foreground">{r.id}</Mono>
              </TableCell>
              <TableCell className="max-w-md text-muted-foreground">{describeRule(r)}</TableCell>
              <TableCell>
                <LabeledSelect
                  label={`Severity of ${r.id}`}
                  value={r.severity}
                  onChange={(v) => onPatch(r.id, { id: r.id, severity: v })}
                  options={severities.map((s) => ({ value: s, label: titleCase(s) }))}
                  className="w-32 [&>label]:sr-only [&>label]:mb-0"
                />
              </TableCell>
              <TableCell>{roles.find((x) => x.role === r.notify_role)?.title ?? r.notify_role ?? "n/a"}</TableCell>
              <TableCell>
                <Switch
                  checked={r.enabled !== false}
                  disabled={busy}
                  onCheckedChange={(v) => onPatch(r.id, { id: r.id, enabled: v })}
                  aria-label={`${r.enabled === false ? "Enable" : "Disable"} ${r.name}`}
                />
              </TableCell>
              <TableCell>
                <div className="flex justify-end gap-1">
                  <Button size="icon-sm" variant="ghost" onClick={() => onEdit(r)} aria-label={`Edit ${r.name}`}>
                    <PencilIcon />
                  </Button>
                  <AlertDialog>
                    <AlertDialogTrigger asChild>
                      <Button size="icon-sm" variant="ghost" aria-label={`Delete ${r.name}`}>
                        <Trash2Icon />
                      </Button>
                    </AlertDialogTrigger>
                    <AlertDialogContent>
                      <AlertDialogHeader>
                        <AlertDialogTitle>Delete rule {r.id}?</AlertDialogTitle>
                        <AlertDialogDescription>Its past events stay in the history. The rule stops being checked.</AlertDialogDescription>
                      </AlertDialogHeader>
                      <AlertDialogFooter>
                        <AlertDialogCancel>Cancel</AlertDialogCancel>
                        <AlertDialogAction onClick={() => onDelete(r.id)}>Delete rule</AlertDialogAction>
                      </AlertDialogFooter>
                    </AlertDialogContent>
                  </AlertDialog>
                </div>
              </TableCell>
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

/* ------------------------------------------------------------------ history */

function DraftNotification({ n }: { n: NonNullable<AlertEvent["notification"]> }) {
  const to = n.to
  const text = [`To: ${[to?.name, to?.title ? `(${to.title})` : null, to?.email ? `<${to.email}>` : null].filter(Boolean).join(" ") || to?.role || "n/a"}`, `Subject: ${n.subject ?? ""}`, "", n.body ?? ""].join("\n")
  return (
    <div className="rounded-lg border bg-muted/30 p-3">
      <div className="mb-2 flex items-center gap-2">
        <Badge variant="outline">Draft, never sent</Badge>
        <span className="text-xs text-muted-foreground">The console drafts this message and does not send it.</span>
      </div>
      <TextBlock title={n.subject ?? "Notification"} text={text} contentClassName="whitespace-pre-wrap break-words" />
    </div>
  )
}

function EventRow({ e }: { e: AlertEvent }) {
  const proposal = e.subject?.proposal
  const run = e.subject?.run
  const evidence = e.evidence && Object.keys(e.evidence).length > 0 ? toJsonText(e.evidence) : ""
  return (
    <AccordionItem value={e.id}>
      <AccordionTrigger className="px-3 hover:no-underline">
        <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1 pr-3">
          <SeverityBadge severity={e.severity} />
          <span className="min-w-0 truncate font-medium">{e.title}</span>
          <span className="text-xs font-normal text-muted-foreground">
            {e.rule_name ?? e.rule_id ?? ""}
            {e.ts ? `, ${relTime(e.ts)}` : ""}
          </span>
        </span>
      </AccordionTrigger>
      <AccordionContent className="space-y-3 px-3">
        {e.detail ? <p className="text-sm">{e.detail}</p> : null}
        <div className="flex flex-wrap items-center gap-x-5 gap-y-2 text-sm">
          {e.ts ? <span className="text-muted-foreground">{fmtDateTime(e.ts)}</span> : null}
          {e.subject?.item ? (
            <span>
              Item <Mono>{e.subject.item}</Mono>
            </span>
          ) : null}
          {e.subject?.criticality ? <CriticalityBadge value={e.subject.criticality} /> : null}
          {e.proposal_status ? <StatusBadge status={e.proposal_status} /> : null}
          {proposal ? (
            <Link className="text-primary underline-offset-4 hover:underline" href={proposalHref(proposal)}>
              Proposal {proposal}
            </Link>
          ) : null}
          {run ? (
            <Link className="text-primary underline-offset-4 hover:underline" href={`/analyze/runs/${encodeURIComponent(run)}`}>
              Run {run}
            </Link>
          ) : null}
          {e.evidence_link ? (
            <Link className="text-primary underline-offset-4 hover:underline" href={evidenceHref(e.evidence_link)}>
              Open evidence
            </Link>
          ) : null}
        </div>
        {evidence ? <TextBlock title="Evidence" text={evidence} /> : null}
        {e.notification ? <DraftNotification n={e.notification} /> : null}
      </AccordionContent>
    </AccordionItem>
  )
}

function History({ events }: { events: AlertEvent[] }) {
  const [shown, setShown] = React.useState(HISTORY_PAGE)
  const sorted = React.useMemo(() => [...events].sort((a, b) => (b.ts ?? "").localeCompare(a.ts ?? "")), [events])
  if (sorted.length === 0) {
    return <EmptyPanel title="No alert events yet" hint="Press Evaluate now to check every enabled rule against the current proposals and run log." />
  }
  return (
    <div className="space-y-3">
      <Accordion type="multiple" className="rounded-lg border">
        {sorted.slice(0, shown).map((e) => (
          <EventRow key={e.id} e={e} />
        ))}
      </Accordion>
      {sorted.length > shown ? (
        <Button variant="outline" size="sm" onClick={() => setShown((s) => s + HISTORY_PAGE)}>
          Show more ({sorted.length - shown} older)
        </Button>
      ) : null}
    </div>
  )
}

/* ------------------------------------------------------------------ page */

export function AlertsView() {
  const q = useApiQuery("/analyze/alerts", alertsSchema, { refetchInterval: 30_000 })
  const [editing, setEditing] = React.useState<AlertRule | "new" | null>(null)

  const saveRule = useApiMutation<RuleBody, RuleSaveResult>("/analyze/alerts/rules", ruleSaveSchema, ["/analyze/alerts"])
  const deleteRule = useApiMutation<{ id: string }, OkResult>(
    (b) => `/analyze/alerts/rules/${encodeURIComponent(b.id)}/delete`,
    okSchema,
    ["/analyze/alerts"]
  )
  const evaluate = useApiMutation<Record<string, never>, EvaluateResult>("/analyze/alerts/evaluate", evaluateSchema, ["/analyze/alerts"])

  const patch = (id: string, body: RuleBody) =>
    saveRule.mutate(body, {
      onSuccess: () => toast.success(`Rule ${id} updated`),
      onError: (e) => toast.error(errMessage(e)),
    })

  const types = q.data?.types ?? []
  const severities = q.data?.severities ?? []
  const roles = q.data?.roles ?? []

  return (
    <Page
      wide
      title="Alerts"
      description="Rules that watch approval age, call error rates, stock drift and reversed executions. Evaluating records events and drafts a notification for the right role. The console never sends a notification."
      actions={
        <>
          <Button variant="outline" size="sm" onClick={() => setEditing("new")} disabled={!q.data}>
            <PlusIcon data-icon="inline-start" />
            New rule
          </Button>
          <Button
            size="sm"
            disabled={evaluate.isPending}
            onClick={() =>
              evaluate.mutate(
                {},
                {
                  onSuccess: (r) => toast.success(`Evaluated ${r.events?.length ?? 0} event(s), ${r.new ?? 0} new in the history`),
                  onError: (e) => toast.error(errMessage(e)),
                }
              )
            }
          >
            <PlayIcon data-icon="inline-start" />
            {evaluate.isPending ? "Evaluating" : "Evaluate now"}
          </Button>
        </>
      }
    >
      <Query q={q}>
        {(d) => (
          <>
            <section aria-label="Alert rules" className="space-y-3">
              <h2 className="text-sm font-medium">
                Rules <span className="ml-1 text-xs font-normal text-muted-foreground">{d.rules.length}</span>
              </h2>
              <RulesTable
                rules={d.rules}
                severities={d.severities ?? []}
                roles={d.roles ?? []}
                busy={saveRule.isPending}
                onPatch={patch}
                onEdit={(r) => setEditing(r)}
                onDelete={(id) =>
                  deleteRule.mutate(
                    { id },
                    {
                      onSuccess: () => toast.success(`Rule ${id} deleted`),
                      onError: (e) => toast.error(errMessage(e)),
                    }
                  )
                }
              />
            </section>
            <section aria-label="Event history" className="space-y-3">
              <h2 className="text-sm font-medium">
                Event history <span className="ml-1 text-xs font-normal text-muted-foreground">{d.history.length}</span>
              </h2>
              <History events={d.history} />
            </section>
          </>
        )}
      </Query>
      {editing !== null ? (
        <RuleSheet
          key={editing === "new" ? "new" : editing.id}
          rule={editing === "new" ? null : editing}
          types={types}
          severities={severities}
          roles={roles}
          saving={saveRule.isPending}
          onClose={() => setEditing(null)}
          onSave={(body) =>
            saveRule.mutate(body, {
              onSuccess: () => {
                toast.success(`Rule ${String(body.id)} saved`)
                setEditing(null)
              },
              onError: (e) => toast.error(errMessage(e)),
            })
          }
        />
      ) : null}
    </Page>
  )
}
