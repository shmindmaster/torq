"use client"

import * as React from "react"
import { zodResolver } from "@hookform/resolvers/zod"
import { CheckCircle2Icon } from "lucide-react"
import { useForm } from "react-hook-form"
import { z } from "zod"

import { FormRow, RouteError, StepFrame } from "@/components/onboarding/common"
import { Mono } from "@/components/shared/system-badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { Spinner } from "@/components/ui/spinner"
import { Switch } from "@/components/ui/switch"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useApiMutation } from "@/lib/api/hooks"
import { policySchema, valueText, type Draft, type OnboardingState, type PolicyResult } from "@/lib/api/onboarding"
import { titleCase } from "@/lib/fmt"

const CRIT = ["A", "B", "C"] as const
type Crit = (typeof CRIT)[number]

/** A text field that holds a number in a range. Blank means "leave this setting as it is". */
function numberField(label: string, min: number, max: number, integer = false) {
  return z.string().refine(
    (s) => {
      const t = s.trim()
      if (t === "") return true
      const n = Number(t)
      return Number.isFinite(n) && n >= min && n <= max && (!integer || Number.isInteger(n))
    },
    `${label} must be ${integer ? "a whole number" : "a number"} from ${min} to ${max}`
  )
}

const schema = z.object({
  approval_value_threshold: numberField("The approval threshold", 0, 1_000_000_000),
  reconcile_tolerance: numberField("The reconcile tolerance", 0, 1_000_000),
  eo_idle_months: numberField("Idle months", 1, 120, true),
  sto_mode: z.enum(["one_step", "two_step"]),
  requisition_requires_approval: z.boolean(),
  always_crit: z.array(z.enum(CRIT)),
  auto_enabled: z.boolean(),
  auto_crit: z.array(z.enum(CRIT)),
  auto_max_value: numberField("The auto-approve limit", 0, 1_000_000_000),
  merge_min: numberField("The merge threshold", 0, 1),
  block_min: numberField("The block threshold", 0, 1),
  warn_text_min: numberField("The warning threshold", 0, 1),
})
type Values = z.infer<typeof schema>

function pick(obj: unknown, path: string[]): unknown {
  let cur: unknown = obj
  for (const k of path) {
    if (!cur || typeof cur !== "object") return undefined
    cur = (cur as Record<string, unknown>)[k]
  }
  return cur
}
const text = (v: unknown) => (v === undefined || v === null ? "" : String(v))
const crits = (v: unknown): Crit[] => (Array.isArray(v) ? v.filter((x): x is Crit => x === "A" || x === "B" || x === "C") : [])

function defaultsFrom(policy: OnboardingState["policy"]): Values {
  return {
    approval_value_threshold: text(pick(policy, ["approval_value_threshold"])),
    reconcile_tolerance: text(pick(policy, ["reconcile_tolerance"])),
    eo_idle_months: text(pick(policy, ["eo_idle_months"])),
    sto_mode: pick(policy, ["sto_mode"]) === "two_step" ? "two_step" : "one_step",
    requisition_requires_approval: Boolean(pick(policy, ["requisition_requires_approval"])),
    always_crit: crits(pick(policy, ["always_approve_criticality"])),
    auto_enabled: Boolean(pick(policy, ["auto_approve", "enabled"])),
    auto_crit: crits(pick(policy, ["auto_approve", "criticality"])),
    auto_max_value: text(pick(policy, ["auto_approve", "max_value"])),
    merge_min: text(pick(policy, ["harmonize", "merge_min"])),
    block_min: text(pick(policy, ["harmonize", "block_min"])),
    warn_text_min: text(pick(policy, ["harmonize", "warn_text_min"])),
  }
}

function editsFrom(v: Values): Record<string, unknown> {
  const num = (s: string) => (s.trim() === "" ? undefined : Number(s))
  const edits: Record<string, unknown> = {
    sto_mode: v.sto_mode,
    requisition_requires_approval: v.requisition_requires_approval,
    always_approve_criticality: v.always_crit,
  }
  const flat: [string, number | undefined][] = [
    ["approval_value_threshold", num(v.approval_value_threshold)],
    ["reconcile_tolerance", num(v.reconcile_tolerance)],
    ["eo_idle_months", num(v.eo_idle_months)],
  ]
  for (const [k, n] of flat) if (n !== undefined) edits[k] = n
  const auto: Record<string, unknown> = { enabled: v.auto_enabled, criticality: v.auto_crit }
  const max = num(v.auto_max_value)
  if (max !== undefined) auto.max_value = max
  edits.auto_approve = auto
  const harmonize: Record<string, unknown> = {}
  const nested: [string, number | undefined][] = [
    ["merge_min", num(v.merge_min)],
    ["block_min", num(v.block_min)],
    ["warn_text_min", num(v.warn_text_min)],
  ]
  for (const [k, n] of nested) if (n !== undefined) harmonize[k] = n
  if (Object.keys(harmonize).length > 0) edits.harmonize = harmonize
  return edits
}

function CriticalityPicker({ label, value, onChange }: { label: string; value: Crit[]; onChange: (v: Crit[]) => void }) {
  return (
    <fieldset>
      <legend className="mb-1 text-xs font-medium text-muted-foreground">{label}</legend>
      <div className="flex gap-2">
        {CRIT.map((c) => {
          const on = value.includes(c)
          return (
            <label
              key={c}
              className="inline-flex cursor-pointer items-center gap-2 rounded-md border px-3 py-1.5 text-sm has-[:checked]:border-primary has-[:checked]:bg-primary/5 has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ring"
            >
              <input
                type="checkbox"
                className="size-4 accent-[var(--primary)]"
                checked={on}
                onChange={() => onChange(on ? value.filter((x) => x !== c) : [...value, c])}
              />
              {c}
            </label>
          )
        })}
      </div>
    </fieldset>
  )
}

export function StepPolicy({
  initial,
  setDraft,
  onBack,
  onNext,
}: {
  initial: OnboardingState
  setDraft: (fn: (d: Draft) => Draft) => void
  onBack: () => void
  onNext: () => void
}) {
  const [result, setResult] = React.useState<PolicyResult | null>(null)
  const form = useForm<Values>({ resolver: zodResolver(schema), defaultValues: defaultsFrom(initial.policy), mode: "onTouched" })
  const validate = useApiMutation<{ policy: Record<string, unknown> }, PolicyResult>("/onboarding/policy/validate", policySchema)
  const errors = form.formState.errors
  const v = form.watch()

  const submit = form.handleSubmit((values) => {
    const edits = editsFrom(values)
    setResult(null)
    validate.mutate(
      { policy: edits },
      {
        onSuccess: (r) => {
          setResult(r)
          if ((r.errors ?? []).length === 0) setDraft((d) => ({ ...d, policy: edits }))
        },
      }
    )
  })

  const problems = result?.errors ?? []
  const changes = result?.changes ?? []
  const approvers = result?.approvers ?? initial.approvers ?? []
  const valid = result !== null && problems.length === 0

  return (
    <StepFrame
      index={4}
      title="Review the approval policy"
      description="These rules decide what the agent proposes, what a person must approve and what it may auto-approve. Change what differs for this site, then validate. The result shows each change against the current policy."
      onBack={onBack}
      onNext={onNext}
      nextDisabled={!valid}
      nextHint="Validate the policy to continue"
    >
      <form onSubmit={submit} noValidate className="space-y-6">
        <div className="grid gap-4 md:grid-cols-3">
          <FormRow id="pol-threshold" label="Approval value threshold (USD)" error={errors.approval_value_threshold?.message} hint="Proposals above this value always need a person.">
            <Input id="pol-threshold" inputMode="decimal" className="tabular-nums" {...form.register("approval_value_threshold")} />
          </FormRow>
          <FormRow id="pol-tolerance" label="Reconcile tolerance" error={errors.reconcile_tolerance?.message} hint="Allowed difference when checking stock after a posting.">
            <Input id="pol-tolerance" inputMode="decimal" className="tabular-nums" {...form.register("reconcile_tolerance")} />
          </FormRow>
          <FormRow id="pol-eo" label="Excess and obsolete idle months" error={errors.eo_idle_months?.message} hint="Months without movement before an item is reviewed.">
            <Input id="pol-eo" inputMode="numeric" className="tabular-nums" {...form.register("eo_idle_months")} />
          </FormRow>
          <FormRow id="pol-sto" label="Stock transfer mode" hint="One step posts issue and receipt together. Two step waits for the receiving plant.">
            <NativeSelect id="pol-sto" className="w-full" {...form.register("sto_mode")}>
              <NativeSelectOption value="one_step">One step</NativeSelectOption>
              <NativeSelectOption value="two_step">Two step</NativeSelectOption>
            </NativeSelect>
          </FormRow>
          <div className="md:col-span-2">
            <CriticalityPicker
              label="Always needs a person, whatever the value (criticality)"
              value={v.always_crit}
              onChange={(next) => form.setValue("always_crit", next, { shouldDirty: true })}
            />
          </div>
        </div>

        <label className="flex items-center gap-3 text-sm">
          <Switch
            checked={v.requisition_requires_approval}
            onCheckedChange={(on) => form.setValue("requisition_requires_approval", on, { shouldDirty: true })}
            aria-label="Purchase requisitions require approval"
          />
          Purchase requisitions always require approval
        </label>

        <fieldset className="space-y-3 rounded-lg border p-4">
          <legend className="px-1 text-sm font-medium">Auto-approval</legend>
          <label className="flex items-center gap-3 text-sm">
            <Switch
              checked={v.auto_enabled}
              onCheckedChange={(on) => form.setValue("auto_enabled", on, { shouldDirty: true })}
              aria-label="Auto-approval enabled"
            />
            The agent may approve low-risk proposals by policy
          </label>
          <div className="grid gap-4 md:grid-cols-3">
            <CriticalityPicker label="Eligible criticality" value={v.auto_crit} onChange={(next) => form.setValue("auto_crit", next, { shouldDirty: true })} />
            <FormRow id="pol-auto-max" label="Largest value it may approve (USD)" error={errors.auto_max_value?.message}>
              <Input id="pol-auto-max" inputMode="decimal" className="tabular-nums" {...form.register("auto_max_value")} />
            </FormRow>
          </div>
        </fieldset>

        <fieldset className="space-y-3 rounded-lg border p-4">
          <legend className="px-1 text-sm font-medium">Duplicate item matching (similarity from 0 to 1)</legend>
          <div className="grid gap-4 md:grid-cols-3">
            <FormRow id="pol-merge" label="Merge at or above" error={errors.merge_min?.message}>
              <Input id="pol-merge" inputMode="decimal" className="tabular-nums" {...form.register("merge_min")} />
            </FormRow>
            <FormRow id="pol-block" label="Block at or above" error={errors.block_min?.message}>
              <Input id="pol-block" inputMode="decimal" className="tabular-nums" {...form.register("block_min")} />
            </FormRow>
            <FormRow id="pol-warn" label="Warn on text similarity at or above" error={errors.warn_text_min?.message}>
              <Input id="pol-warn" inputMode="decimal" className="tabular-nums" {...form.register("warn_text_min")} />
            </FormRow>
          </div>
        </fieldset>

        <Button type="submit" disabled={validate.isPending}>
          {validate.isPending ? <Spinner data-icon="inline-start" /> : null}
          {validate.isPending ? "Validating" : "Validate policy"}
        </Button>
      </form>

      <RouteError error={validate.error} />

      {problems.length > 0 ? (
        <div role="alert" className="rounded-md border border-red-500/30 bg-red-500/5 p-3 text-sm">
          <div className="mb-1 font-medium text-red-700 dark:text-red-300">The policy is not valid</div>
          <ul className="list-inside list-disc text-muted-foreground">
            {problems.map((p, i) => (
              <li key={`${p.key ?? "error"}-${i}`}>
                {p.key ? <span className="font-mono text-xs">{p.key}: </span> : null}
                {p.message}
              </li>
            ))}
          </ul>
        </div>
      ) : null}

      {valid ? (
        <div className="space-y-4" aria-live="polite">
          <div className="flex items-center gap-2 text-sm font-medium">
            <CheckCircle2Icon className="size-4 text-emerald-600 dark:text-emerald-400" />
            {changes.length === 0 ? "The policy is valid and matches the current one." : `The policy is valid. ${changes.length} ${changes.length === 1 ? "setting changes" : "settings change"}.`}
          </div>
          {changes.length > 0 ? (
            <div className="overflow-x-auto rounded-lg border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Setting</TableHead>
                    <TableHead>Before</TableHead>
                    <TableHead>After</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {changes.map((c) => (
                    <TableRow key={c.key}>
                      <TableCell className="font-medium">{titleCase(c.key.replace(/\./g, " "))}</TableCell>
                      <TableCell>
                        <Mono className="text-muted-foreground line-through decoration-muted-foreground/50">{valueText(c.before)}</Mono>
                      </TableCell>
                      <TableCell>
                        <Mono className="font-medium">{valueText(c.after)}</Mono>
                      </TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          ) : null}
        </div>
      ) : null}

      {approvers.length > 0 ? (
        <section aria-label="Approvers" className="space-y-2">
          <h3 className="text-sm font-medium">Who approves what</h3>
          <div className="overflow-x-auto rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Category</TableHead>
                  <TableHead>Role</TableHead>
                  <TableHead>Person</TableHead>
                  <TableHead>Email</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {approvers.map((a, i) => (
                  <TableRow key={`${a.category ?? "approver"}-${i}`}>
                    <TableCell>{a.label ?? a.category ?? "n/a"}</TableCell>
                    <TableCell>{a.title ?? a.role ?? "n/a"}</TableCell>
                    <TableCell>{a.person ?? "n/a"}</TableCell>
                    <TableCell className="font-mono text-xs text-muted-foreground">{a.email ?? "n/a"}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </section>
      ) : null}
    </StepFrame>
  )
}
