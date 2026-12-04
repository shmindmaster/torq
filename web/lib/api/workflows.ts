import { z } from "zod"

import { ApiError, loose } from "./core"

export const isNotFound = (e: unknown) => e instanceof ApiError && e.status === 404

const appliesTo = z.record(z.string(), z.unknown())

// ---------------------------------------------------------------- GET /api/workflows

export const workflowListItem = loose({
  id: z.string(),
  name: z.string().nullish(),
  description: z.string().nullish(),
  priority: z.number().nullish(),
  applies_to: appliesTo.nullish(),
  nodes: z.number().nullish(),
  edges: z.number().nullish(),
  actions: z.array(loose({ action: z.string().nullish(), system: z.string().nullish() })).nullish(),
  valid: z.boolean().nullish(),
  errors: z.number().nullish(),
  warnings: z.number().nullish(),
})
export type WorkflowListItem = z.infer<typeof workflowListItem>

export const workflowList = loose({
  workflows: z.array(workflowListItem),
  store_count: z.number().nullish(),
  skipped: z.array(loose({ file: z.string().nullish(), error: z.string().nullish() })).nullish(),
})

// ---------------------------------------------------------------- GET /api/workflows/meta

export const workflowMeta = loose({
  actions: z.record(z.string(), loose({ system: z.string().nullish(), title: z.string().nullish(), reversal: z.string().nullish() })).nullish(),
  gates: z.record(z.string(), loose({ description: z.string().nullish(), policy: z.boolean().nullish() })).nullish(),
  people: z.record(z.string(), z.string()).nullish(),
})
export type WorkflowMeta = z.infer<typeof workflowMeta>

// ---------------------------------------------------------------- GET /api/workflows/{id}

export const wfNode = loose({
  id: z.string(),
  type: z.string(),
  label: z.string().nullish(),
})
export type WfNode = z.infer<typeof wfNode>

export const wfEdge = loose({
  from: z.string(),
  to: z.string(),
  condition: z.string().nullish(),
})
export type WfEdge = z.infer<typeof wfEdge>

const issue = z.union([
  z.string(),
  loose({ code: z.string().nullish(), node: z.string().nullish(), message: z.string().nullish() }),
])

export const workflowDetail = loose({
  workflow: loose({
    id: z.string(),
    name: z.string().nullish(),
    description: z.string().nullish(),
    priority: z.number().nullish(),
    applies_to: appliesTo.nullish(),
    nodes: z.array(wfNode),
    edges: z.array(wfEdge),
  }),
  validation: loose({
    valid: z.boolean().nullish(),
    errors: z.array(issue).nullish(),
    warnings: z.array(issue).nullish(),
  }).nullish(),
  layout: loose({
    nodes: z.record(z.string(), loose({ x: z.number(), y: z.number(), w: z.number().nullish(), h: z.number().nullish(), layer: z.number().nullish() })),
    edges: z.array(
      loose({
        from: z.string(),
        to: z.string(),
        condition: z.string().nullish(),
        d: z.string().nullish(),
        lx: z.number().nullish(),
        ly: z.number().nullish(),
        back: z.boolean().nullish(),
      })
    ),
    width: z.number().nullish(),
    height: z.number().nullish(),
  }).nullish(),
})
export type WorkflowDetail = z.infer<typeof workflowDetail>

export type Issue = { code: string; node: string; message: string }

export function normalizeIssue(i: z.infer<typeof issue>): Issue {
  if (typeof i === "string") return { code: "", node: "", message: i }
  return { code: i.code ?? "", node: i.node ?? "", message: i.message ?? "" }
}

// ---------------------------------------------------------------- POST simulate and replay

export const simStep = loose({
  node: z.string(),
  type: z.string().nullish(),
  label: z.string().nullish(),
  condition: z.string().nullish(),
  evidence: z.record(z.string(), z.unknown()).nullish(),
  summary: z.string().nullish(),
})
export type SimStep = z.infer<typeof simStep>

export const simResult = loose({
  proposal: z.string().nullish(),
  item: z.string().nullish(),
  description: z.string().nullish(),
  type: z.string().nullish(),
  scope: z.string().nullish(),
  criticality: z.string().nullish(),
  value: z.number().nullish(),
  status: z.string().nullish(),
  workflow: z.string().nullish(),
  path: z.array(z.string()),
  edges: z.array(z.array(z.string())).nullish(),
  steps: z.array(simStep),
  outcome: loose({
    result: z.string(),
    label: z.string().nullish(),
    mode: z.string().nullish(),
    approvers: z.array(z.string()).nullish(),
    writes: z.array(z.string()).nullish(),
    unreversed: z.array(z.string()).nullish(),
    terminal: z.string().nullish(),
  }),
})
export type SimResult = z.infer<typeof simResult>

export const simulateResponse = loose({
  results: z.array(simResult),
  unrouted: z.array(loose({ proposal: z.string().nullish(), type: z.string().nullish(), scope: z.string().nullish(), item: z.string().nullish(), reason: z.string().nullish() })).nullish(),
  summary: loose({
    total: z.number().nullish(),
    routed: z.number().nullish(),
    unrouted: z.number().nullish(),
    by_result: z.record(z.string(), z.number()).nullish(),
  }).nullish(),
  workflow: z.string().nullish(),
  source: z.string().nullish(),
  caveats: z.array(z.string()).nullish(),
})
export type SimulateResponse = z.infer<typeof simulateResponse>

export type SimulateBody = {
  workflow_id: string
  scope: "workflow" | "library"
  source: "store" | "live"
  approvals: "approve" | "reject" | "recorded"
  fail_nodes: string[]
}

const side = loose({
  workflow: z.string().nullish(),
  result: z.string().nullish(),
  approvers: z.array(z.string()).nullish(),
  writes: z.array(z.string()).nullish(),
  terminal: z.string().nullish(),
  path: z.array(z.string()).nullish(),
})

export const replayRow = loose({
  proposal: z.string(),
  item: z.string().nullish(),
  type: z.string().nullish(),
  scope: z.string().nullish(),
  criticality: z.string().nullish(),
  value: z.number().nullish(),
  before: side.nullish(),
  after: side.nullish(),
  changed: z.boolean().nullish(),
  material: z.boolean().nullish(),
  changes: z
    .array(
      loose({
        field: z.string(),
        before: z.unknown().nullish(),
        after: z.unknown().nullish(),
        removed: z.array(z.string()).nullish(),
        added: z.array(z.string()).nullish(),
      })
    )
    .nullish(),
})
export type ReplayRow = z.infer<typeof replayRow>

export const replayResponse = loose({
  rows: z.array(replayRow),
  caveats: z.array(z.string()).nullish(),
  policy_overrides: z.record(z.string(), z.unknown()).nullish(),
  summary: loose({
    total: z.number().nullish(),
    changed: z.number().nullish(),
    path_only: z.number().nullish(),
    unchanged: z.number().nullish(),
    unrouted: z.number().nullish(),
  }).nullish(),
  source: z.string().nullish(),
})
export type ReplayResponse = z.infer<typeof replayResponse>

export type ReplayBody = {
  policy: Record<string, unknown>
  approvals: "approve" | "reject" | "recorded"
  source: "store" | "live"
}

export function appliesToText(a: Record<string, unknown> | null | undefined): string[] {
  if (!a) return []
  const out: string[] = []
  for (const [k, v] of Object.entries(a)) {
    if (Array.isArray(v)) out.push(`${k.replace(/_/g, " ")}: ${v.join(", ")}`)
    else if (v !== null && v !== undefined) out.push(`${k.replace(/_/g, " ")}: ${String(v)}`)
  }
  return out
}

export function fmtValue(v: unknown): string {
  if (v === null || v === undefined) return "none"
  if (Array.isArray(v)) return v.length ? v.join(", ") : "none"
  if (typeof v === "object") return JSON.stringify(v)
  return String(v)
}
