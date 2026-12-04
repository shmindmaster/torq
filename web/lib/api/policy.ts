import { z } from "zod"

import { loose } from "./core"

/** GET /api/policy: the effective policy file. Free-form by design; the screen groups known keys and lists the rest. */
export const policySchema = z.record(z.string(), z.unknown())

export const guardrailField = loose({
  key: z.string(),
  label: z.string().nullish(),
  kind: z.string(),
  help: z.string().nullish(),
})
export type GuardrailField = z.infer<typeof guardrailField>

export const guardrailsSchema = loose({
  values: z.record(z.string(), z.unknown()),
  fields: z.array(guardrailField),
  defaults: z.record(z.string(), z.unknown()).nullish(),
  overridden: z.boolean().nullish(),
})
export type GuardrailsData = z.infer<typeof guardrailsSchema>

const routeCounts = z.record(z.string(), z.number())

const changeRow = loose({
  id: z.string(),
  item: z.string().nullish(),
  type: z.string().nullish(),
  scope: z.string().nullish(),
  value: z.number().nullish(),
  criticality: z.string().nullish(),
  from: z.string().nullish(),
  to: z.string().nullish(),
  route: z.string().nullish(),
  reasons_before: z.array(z.string()).nullish(),
  reasons_after: z.array(z.string()).nullish(),
})
export type ChangeRow = z.infer<typeof changeRow>

export const previewSchema = loose({
  changes: z.array(changeRow),
  gone: z.array(changeRow).nullish(),
  new: z.array(changeRow).nullish(),
  unchanged: z.number().nullish(),
  routes_before: routeCounts.nullish(),
  routes_after: routeCounts.nullish(),
})
export type PreviewData = z.infer<typeof previewSchema>

export const saveSchema = loose({
  changed: z.array(z.string()).nullish(),
  overridden: z.boolean().nullish(),
})

export const ROUTES = [
  "human approval (mandatory)",
  "human approval (default review)",
  "auto-approve",
  "informational",
]

/** Value of a dotted key such as "auto_approve.enabled" in a nested object. */
export function getPath(obj: Record<string, unknown>, key: string): unknown {
  let cur: unknown = obj
  for (const part of key.split(".")) {
    if (cur && typeof cur === "object") cur = (cur as Record<string, unknown>)[part]
    else return undefined
  }
  return cur
}

/** Nested `changes` body from dotted-key edits, as the guardrails API expects. */
export function nestChanges(edits: Record<string, unknown>): Record<string, unknown> {
  const out: Record<string, unknown> = {}
  for (const [key, value] of Object.entries(edits)) {
    const parts = key.split(".")
    let cur = out
    for (let i = 0; i < parts.length - 1; i++) {
      const next = cur[parts[i]]
      if (!next || typeof next !== "object") cur[parts[i]] = {}
      cur = cur[parts[i]] as Record<string, unknown>
    }
    cur[parts[parts.length - 1]] = value
  }
  return out
}
