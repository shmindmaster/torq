import { z } from "zod"

import { loose } from "./core"

const record = z.record(z.string(), z.unknown())
export const strOrNum = z.union([z.string(), z.number()])

const place = loose({
  plant: z.string().nullish(),
  sloc: z.string().nullish(),
  site: z.string().nullish(),
  storeroom: z.string().nullish(),
}).nullish()

const decision = loose({
  who: z.string().nullish(),
  ts: z.string().nullish(),
  decision: z.string().nullish(),
  reason: z.string().nullish(),
  role: z.string().nullish(),
})

const execution = loose({
  status: z.string().nullish(),
  dry_run: z.boolean().nullish(),
  started_at: z.string().nullish(),
  finished_at: z.string().nullish(),
  attempt: z.number().nullish(),
  steps: z.array(z.unknown()).nullish(),
  reconcile: loose({ ok: z.boolean().nullish() }).nullish(),
  notifications: z.array(record).nullish(),
})

const chainStep = loose({
  n: z.number().nullish(),
  title: z.string().nullish(),
  sub: z.string().nullish(),
  state: z.string().nullish(),
  note: z.string().nullish(),
})

const jobAssignee = loose({
  name: z.string().nullish(),
  title: z.string().nullish(),
}).nullish()

const jobDoc = loose({
  type: strOrNum.nullish(),
  number: strOrNum.nullish(),
  year: strOrNum.nullish(),
}).nullish()

export const jobStepSchema = loose({
  n: z.number(),
  id: z.string(),
  phase: z.string().nullish(),
  title: z.string(),
  owner_type: z.enum(["torq_agent", "planner", "storeroom", "purchasing", "technician"]),
  owner_label: z.string(),
  state: z.enum(["done", "now", "waiting", "failed", "undone", "left_open"]),
  state_label: z.string(),
  ts: z.string().nullish(),
  person: z.string().nullish(),
  role: z.string().nullish(),
  assigned_to: jobAssignee,
  system: z.string().nullish(),
  doc: jobDoc,
  detail: z.string().nullish(),
  recorded_in_torq: z.boolean().nullish(),
})

export const jobSchema = loose({
  proposal_id: z.string().nullish(),
  status: z.string().nullish(),
  turn: loose({
    line: z.string(),
    owner_type: z.enum(["torq_agent", "planner", "storeroom", "purchasing", "technician"]).nullish(),
    owner_label: z.string().nullish(),
    person: z.string().nullish(),
    role: z.string().nullish(),
    step_id: z.string().nullish(),
    recorded_in_torq: z.boolean().nullish(),
  }),
  counts: loose({
    total: z.number(),
    done: z.number(),
    now: z.number(),
    waiting: z.number(),
    failed: z.number(),
    undone: z.number(),
    left_open: z.number().nullish(),
  }),
  steps: z.array(jobStepSchema),
})
export type JobViewData = z.infer<typeof jobSchema>
export type JobStep = z.infer<typeof jobStepSchema>

const valuation = loose({
  qty: z.number().nullish(),
  uom: z.string().nullish(),
  from: loose({ plant: z.string().nullish(), price: z.number().nullish(), value: z.number().nullish(), source: z.string().nullish() }).nullish(),
  to: loose({ plant: z.string().nullish(), price: z.number().nullish(), value: z.number().nullish(), source: z.string().nullish() }).nullish(),
  value_out: z.number().nullish(),
  value_in: z.number().nullish(),
  price_difference: z.number().nullish(),
  source: z.string().nullish(),
  note: z.string().nullish(),
})

export const proposalSchema = loose({
  id: z.string(),
  type: z.string(),
  scope: z.string().nullish(),
  actionable: z.boolean().nullish(),
  status: z.string(),
  item: z.string().nullish(),
  description: z.string().nullish(),
  criticality: z.string().nullish(),
  uom: z.string().nullish(),
  qty: z.number().nullish(),
  value: z.number().nullish(),
  unit_cost: z.number().nullish(),
  manufacturer: z.string().nullish(),
  mpn: z.string().nullish(),
  created_at: z.string().nullish(),
  summary: z.string().nullish(),
  reasons: z.array(z.string()).nullish(),
  flags: z.array(z.string()).nullish(),
  from: place,
  to: place,
  cost: loose({ transfer_cost: z.number().nullish(), note: z.string().nullish() }).nullish(),
  approval: loose({
    required: z.boolean().nullish(),
    auto_approvable: z.boolean().nullish(),
    reasons: z.array(z.string()).nullish(),
    approver: loose({ name: z.string().nullish(), title: z.string().nullish() }).nullish(),
  }).nullish(),
  risk: loose({
    score: z.number().nullish(),
    level: z.string().nullish(),
    days_to_due: z.number().nullish(),
    wonum: z.string().nullish(),
    lead_time_days: z.number().nullish(),
  }).nullish(),
  decisions: z.array(decision).nullish(),
  execution: execution.nullish(),
  evidence: loose({
    to: record.nullish(),
    from: record.nullish(),
    work_orders: z.array(record).nullish(),
    network: z.array(record).nullish(),
    duplicate: record.nullish(),
    eo: record.nullish(),
    drift: record.nullish(),
    trigger: z.string().nullish(),
  }).nullish(),
  planned_documents: loose({ sap: z.array(z.string()).nullish(), maximo: z.array(z.string()).nullish() }).nullish(),
  chain: z.array(chainStep).nullish(),
  job: jobSchema.nullish(),
  fulfilment: record.nullish(),
  documents: z
    .array(loose({ name: z.string().nullish(), title: z.string().nullish(), file: z.string().nullish(), url: z.string().nullish() }))
    .nullish(),
  valuation: valuation.nullish(),
  merge_valuation: record.nullish(),
  merge: record.nullish(),
})
export type Proposal = z.infer<typeof proposalSchema>

export const proposalsSchema = loose({
  proposals: z.array(proposalSchema),
  counts: loose({
    total: z.number().nullish(),
    by_status: z.record(z.string(), z.number()).nullish(),
    by_type: z.record(z.string(), z.number()).nullish(),
  }).nullish(),
})

const traceCall = loose({
  protocol: z.string().nullish(),
  name: z.string().nullish(),
  method: z.string().nullish(),
  path: z.string().nullish(),
  status: strOrNum.nullish(),
  ms: z.number().nullish(),
  xblnr: z.string().nullish(),
  message: loose({
    type: z.string().nullish(),
    id: z.string().nullish(),
    number: z.string().nullish(),
    text: z.string().nullish(),
  }).nullish(),
  request_raw: z.string().nullish(),
  response_raw: z.string().nullish(),
})

export const traceSchema = loose({
  proposal: z.string().nullish(),
  runbook: loose({ id: z.string().nullish(), title: z.string().nullish() }).nullish(),
  attempt: z.number().nullish(),
  steps: z.array(
    loose({
      n: z.number().nullish(),
      step: z.string().nullish(),
      system: z.string().nullish(),
      action: z.string().nullish(),
      status: z.string().nullish(),
      detail: z.string().nullish(),
      ts: z.string().nullish(),
      doc: loose({ type: strOrNum.nullish(), number: strOrNum.nullish(), year: strOrNum.nullish() }).nullish(),
      runbook_step: loose({ title: z.string().nullish(), step: z.string().nullish() }).nullish(),
      calls: z.array(traceCall).nullish(),
    })
  ),
  unattached: z.array(z.unknown()).nullish(),
})
export type Trace = z.infer<typeof traceSchema>

/** Where a proposal goes under the approval policy. Mirrors the console's own routing. */
export type PolicyRoute = "auto" | "mandatory" | "default" | "informational"

export function policyRoute(p: Proposal): PolicyRoute {
  const a = p.approval
  if (p.actionable === false || (!a?.required && !a?.auto_approvable)) return "informational"
  if (a?.auto_approvable) return "auto"
  if ((a?.reasons?.[0] ?? "").startsWith("Default human")) return "default"
  return "mandatory"
}

export const POLICY_LABEL: Record<PolicyRoute, string> = {
  auto: "Auto-approvable",
  mandatory: "Human mandatory",
  default: "Default review",
  informational: "Informational",
}

/** Open for a decision: proposed or auto-approvable, and something a person can act on. */
export function isAwaiting(p: Proposal) {
  return p.actionable !== false && (p.status === "proposed" || p.status === "auto_approvable")
}

export function inSite(p: Proposal, site: string) {
  if (site === "all") return true
  return p.from?.plant === site || p.to?.plant === site
}

/** SAP movement shown for a proposal: 311 inside a plant, STO across plants, otherwise the type default. */
export function movementFor(p: Proposal): string {
  if (p.type === "transfer") return p.scope === "cross_plant" ? "STO" : "311"
  const map: Record<string, string> = {
    requisition: "PR",
    duplicate_item: "309",
    rebook: "311",
    reconciliation_drift: "Rebook",
    eo_review: "Review",
    covered_by_in_transit: "Info",
  }
  return map[p.type] ?? ""
}

export function placeText(l: Proposal["from"]) {
  if (!l) return ""
  return [l.plant, l.sloc].filter(Boolean).join("/")
}

/** Typed view of an execution step stored on the proposal. */
export type ExecStep = {
  n?: number
  step?: string
  system?: string
  action?: string
  status?: string
  detail?: string
  doc?: { type?: string | number | null; number?: string | number | null } | null
}

export function execSteps(p: Proposal): ExecStep[] {
  const raw = p.execution?.steps ?? []
  return raw.filter((s): s is ExecStep => !!s && typeof s === "object")
}

export type ApproveBody = { approver: string; reason: string; execute: boolean; dry_run: boolean }
export type RejectBody = { approver: string; reason: string }
export type ExecuteBody = { approver: string; dry_run: boolean }
