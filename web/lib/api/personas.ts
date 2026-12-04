import { z } from "zod"

import { loose } from "@/lib/api/core"

const str = z.string()
const num = z.number()
/** SAP and Maximo identifiers arrive as strings or numbers depending on the route. */
const idLike = z.union([z.string(), z.number()])

export const personSchema = loose({
  id: str.nullish(),
  name: str,
  role: str.nullish(),
  title: str.nullish(),
  site: str.nullish(),
  plant: str.nullish(),
  email: str.nullish(),
})

// ------------------------------------------------------------------ planner
export const inboundSchema = loose({
  kind: str,
  state: str,
  state_text: str.nullish(),
  qty: num,
  eta: str.nullish(),
  eta_known: z.boolean().nullish(),
  from: str.nullish(),
  invuse: idLike.nullish(),
  proposal: str.nullish(),
  approver: str.nullish(),
  docs: z.record(z.string(), z.unknown()).nullish(),
  lead_time_days: num.nullish(),
  value: num.nullish(),
  status: str.nullish(),
})

export const activitySchema = loose({
  ts: str.nullish(),
  actor: str.nullish(),
  role: str.nullish(),
  event: str.nullish(),
  proposal: str.nullish(),
  status: str.nullish(),
  text: str.nullish(),
  why: z.array(str).nullish(),
})

export const plannerPartSchema = loose({
  item: str,
  description: str.nullish(),
  storeroom: str.nullish(),
  place: str.nullish(),
  needed: num,
  on_hand: num,
  reserved: num,
  available: num,
  shortfall: num.nullish(),
  readiness: str,
  reason: str.nullish(),
  inbound: z.array(inboundSchema).nullish(),
  agent_activity: z.array(activitySchema).nullish(),
})

export const plannerWorkOrderSchema = loose({
  wonum: str,
  description: str.nullish(),
  status: str.nullish(),
  priority: idLike.nullish(),
  asset: loose({
    tag: str.nullish(),
    description: str.nullish(),
    unit: str.nullish(),
    criticality: str.nullish(),
  }).nullish(),
  crew: str.nullish(),
  due_date: str.nullish(),
  days_to_due: num.nullish(),
  parts: z.array(plannerPartSchema).nullish(),
  readiness: str,
  reasons: z.array(str).nullish(),
})

export const plannerSchema = loose({
  person: personSchema.nullish(),
  place: str.nullish(),
  as_of: str.nullish(),
  days: num.nullish(),
  window: loose({ from: str.nullish(), to: str.nullish() }).nullish(),
  work_orders: z.array(plannerWorkOrderSchema),
  summary: loose({
    red: num.nullish(),
    amber: num.nullish(),
    green: num.nullish(),
    work_orders: num.nullish(),
    parts: num.nullish(),
    parts_at_risk: num.nullish(),
  }).nullish(),
})
export type PlannerWorkspace = z.infer<typeof plannerSchema>
export type PlannerWorkOrder = z.infer<typeof plannerWorkOrderSchema>
export type PlannerPart = z.infer<typeof plannerPartSchema>

// ------------------------------------------------------------------ approver
export const approverCardSchema = loose({
  id: str,
  type: str.nullish(),
  type_label: str.nullish(),
  item: str,
  description: str.nullish(),
  qty: num.nullish(),
  uom: str.nullish(),
  value: num,
  criticality: str.nullish(),
  critical: z.boolean().nullish(),
  scope: str.nullish(),
  from: str.nullish(),
  to: str.nullish(),
  asset: loose({
    tag: str.nullish(),
    description: str.nullish(),
    unit: str.nullish(),
    criticality: str.nullish(),
    wonum: str.nullish(),
    wo_description: str.nullish(),
    priority: idLike.nullish(),
    due_date: str.nullish(),
    days_to_due: num.nullish(),
  }).nullish(),
  rules: z.array(loose({ code: str, text: str })).nullish(),
  evidence: z.array(str).nullish(),
  summary: str.nullish(),
  approver: str.nullish(),
  escalated: z.boolean().nullish(),
  created_at: str.nullish(),
})

export const approverSchema = loose({
  person: personSchema.nullish(),
  as_of: str.nullish(),
  cards: z.array(approverCardSchema),
  summary: loose({
    waiting: num,
    critical: num,
    value: num,
    headline: str,
  }),
})
export type ApproverQueue = z.infer<typeof approverSchema>
export type ApproverCard = z.infer<typeof approverCardSchema>

export const decideResultSchema = loose({
  decision: str,
  proposal: str,
  status: str.nullish(),
  item: str.nullish(),
  next_step: str.nullish(),
  queue: z.unknown().nullish(),
})
export type DecideBody = { person: string; decision: "approve" | "approve_with_comment" | "reject"; comment?: string; id: string }

// ------------------------------------------------------------------ storeroom
export const pickLineSchema = loose({
  proposal: str,
  item: str,
  description: str.nullish(),
  qty: num,
  uom: str.nullish(),
  storeroom: str.nullish(),
  bin: str.nullish(),
  from_plant: str.nullish(),
  from_place: str.nullish(),
  to_place: str.nullish(),
  mode: str.nullish(),
  mode_text: str.nullish(),
  status: str,
  status_text: str.nullish(),
  can_confirm: z.boolean(),
  delivery: idLike.nullish(),
  delivery_note: str.nullish(),
  sto: idLike.nullish(),
  gi_641: idLike.nullish(),
  gi_year: idLike.nullish(),
  gr_101: idLike.nullish(),
  mat_311: idLike.nullish(),
  mat_311_year: idLike.nullish(),
  invuse: idLike.nullish(),
  documents: z.array(loose({ name: str, title: str.nullish(), url: str })).nullish(),
  wonum: str.nullish(),
  due_in_days: num.nullish(),
  criticality: str.nullish(),
  approver: str.nullish(),
  value: num.nullish(),
})

export const storeroomInboundSchema = loose({
  kind: str,
  system: str.nullish(),
  item: str,
  description: str.nullish(),
  qty: num,
  eta: str.nullish(),
  reference: idLike.nullish(),
  state: str.nullish(),
  state_text: str.nullish(),
  to_plant: str.nullish(),
  to_place: str.nullish(),
  from_place: str.nullish(),
  proposal: str.nullish(),
})

export const storeroomSchema = loose({
  person: personSchema.nullish(),
  plant: str.nullish(),
  place: str.nullish(),
  as_of: str.nullish(),
  pick_list: z.array(pickLineSchema),
  inbound: z.array(storeroomInboundSchema),
  summary: loose({
    ready: num,
    waiting: num,
    shipped: num,
    inbound: num,
  }),
})
export type StoreroomWorkspace = z.infer<typeof storeroomSchema>
export type PickLine = z.infer<typeof pickLineSchema>
export type StoreroomInbound = z.infer<typeof storeroomInboundSchema>

export const confirmResultSchema = loose({
  proposal: str,
  status: str.nullish(),
  workspace: z.unknown().nullish(),
})

// ------------------------------------------------------------------ steward
export const clusterRowSchema = loose({
  id: str,
  kind: str.nullish(),
  survivor: str.nullish(),
  members: z.array(str).nullish(),
  confidence: num.nullish(),
  on_hand: num.nullish(),
  value: num.nullish(),
  duplicate_value: num.nullish(),
  retire: z.array(str).nullish(),
  review: z.array(str).nullish(),
  warnings: z.array(str).nullish(),
  proposal: str.nullish(),
  proposal_status: str.nullish(),
})

export const materialRequestSchema = loose({
  request: str,
  ts: str.nullish(),
  requester: str.nullish(),
  description: str.nullish(),
  manufacturer: str.nullish(),
  mpn: str.nullish(),
  decision: str.nullish(),
  state: str.nullish(),
  matches: z.array(str).nullish(),
})

export const stewardSchema = loose({
  person: personSchema.nullish(),
  as_of: str.nullish(),
  summary: loose({
    clusters: num.nullish(),
    duplicate_items: num.nullish(),
    duplicate_value: num.nullish(),
  }).nullish(),
  clusters: z.array(clusterRowSchema),
  merged: z.array(z.unknown()).nullish(),
  requests: z.array(materialRequestSchema).nullish(),
})
export type StewardWorkbench = z.infer<typeof stewardSchema>
export type ClusterRow = z.infer<typeof clusterRowSchema>

export const checkResultSchema = loose({
  decision: str,
  reasons: z.array(str).nullish(),
  use_instead: str.nullish(),
  matches: z
    .array(
      loose({
        itemnum: str,
        score: num.nullish(),
        evidence: z.array(str).nullish(),
        on_hand: num.nullish(),
      })
    )
    .nullish(),
})
export type CheckResult = z.infer<typeof checkResultSchema>
export type CheckBody = { description: string; manufacturer: string; mpn: string; unspsc: string }

// ------------------------------------------------------------------ controller
const docSchema = loose({
  system: str.nullish(),
  type: str.nullish(),
  number: idLike.nullish(),
  year: idLike.nullish(),
  step: str.nullish(),
})

export const controllerMoveSchema = loose({
  proposal: str,
  kind: str.nullish(),
  kind_text: str.nullish(),
  item: str,
  description: str.nullish(),
  qty: num.nullish(),
  uom: str.nullish(),
  from_place: str.nullish(),
  to_place: str.nullish(),
  executed_on: str.nullish(),
  executed_by: str.nullish(),
  category: str.nullish(),
  category_label: str.nullish(),
  counted: z.boolean().nullish(),
  counted_value: num.nullish(),
  valuation: loose({
    unit_price_from: num.nullish(),
    unit_price_to: num.nullish(),
    value_out: num.nullish(),
    value_in: num.nullish(),
    price_difference: num.nullish(),
    source: str.nullish(),
    note: str.nullish(),
  }),
  sap_docs: z.array(docSchema).nullish(),
  maximo_docs: z.array(docSchema).nullish(),
  links: loose({ proposal: str.nullish(), audit: str.nullish() }).nullish(),
})

const countValue = loose({ count: num.nullish(), value: num.nullish() })

export const controllerSchema = loose({
  person: personSchema.nullish(),
  as_of: str.nullish(),
  period: loose({ key: str.nullish(), label: str, from: str.nullish(), to: str.nullish() }),
  kpis: loose({
    released: countValue,
    avoided: countValue,
    moves: num,
    value_moved: num.nullish(),
    price_difference: num,
  }),
  categories: z.array(
    loose({
      key: str,
      label: str,
      definition: str.nullish(),
      group: str.nullish(),
      executed: countValue.nullish(),
      recommended: countValue.nullish(),
    })
  ),
  moves: z.array(controllerMoveSchema),
  basis: z.unknown().nullish(),
})
export type ControllerView = z.infer<typeof controllerSchema>
export type ControllerMove = z.infer<typeof controllerMoveSchema>

export const PERIOD_OPTIONS = [
  { value: "mtd", label: "Month to date" },
  { value: "last30", label: "Last 30 days" },
  { value: "all", label: "All executed moves" },
] as const
