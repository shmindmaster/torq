import { z } from "zod"

import { ApiError, loose } from "./core"

/** True when the console does not serve the route (an older console build). */
export const isNotFound = (e: unknown) => e instanceof ApiError && e.status === 404

const idish = z.union([z.string(), z.number()])

/** One piece of pair evidence: the rule that fired (`type`), its score and the sentence that explains it. */
export const evidenceItem = loose({
  type: z.string().nullish(),
  score: z.number().nullish(),
  detail: z.string().nullish(),
  a: z.string().nullish(),
  b: z.string().nullish(),
  against: z.string().nullish(),
})
export type EvidenceItem = z.infer<typeof evidenceItem>

// ---------------------------------------------------------------- GET /api/harmonize

const listStock = loose({
  plant: idish.nullish(),
  storeroom: z.string().nullish(),
  qty: z.number().nullish(),
})

const listMember = loose({
  itemnum: z.string(),
  description: z.string().nullish(),
  role: z.string().nullish(),
  on_hand: z.number().nullish(),
  value: z.number().nullish(),
  stock: z.array(listStock).nullish(),
})

export const clusterListRow = loose({
  id: z.string(),
  kind: z.string().nullish(),
  survivor: z.string().nullish(),
  members: z.array(z.union([z.string(), listMember])),
  confidence: z.number().nullish(),
  on_hand: z.number().nullish(),
  value: z.number().nullish(),
  duplicate_value: z.number().nullish(),
  retire: z.array(z.string()).nullish(),
  review: z.array(z.string()).nullish(),
  warnings: z.array(z.string()).nullish(),
  proposal: z.string().nullish(),
  proposal_status: z.string().nullish(),
})
export type ClusterListRow = z.infer<typeof clusterListRow>

export const harmonizeResponse = loose({
  as_of: z.string().nullish(),
  clusters: z.array(clusterListRow),
  merged: z
    .array(
      loose({
        proposal: z.string(),
        survivor: z.string().nullish(),
        retired: z.array(z.string()).nullish(),
        value: z.number().nullish(),
        qty: z.number().nullish(),
      })
    )
    .nullish(),
  summary: loose({
    clusters: z.number().nullish(),
    review: z.number().nullish(),
    duplicate_items: z.number().nullish(),
    duplicate_value: z.number().nullish(),
    merged: z.number().nullish(),
  }).nullish(),
})
export type HarmonizeResponse = z.infer<typeof harmonizeResponse>

/** A flat row for the cluster grid. */
export type ClusterGridRow = {
  id: string
  kind: string
  survivor: string
  members: string[]
  plants: string[]
  onHand: number
  value: number
  duplicateValue: number
  confidence: number | null
  proposal: string | null
  proposalStatus: string | null
}

export function toGridRows(clusters: ClusterListRow[]): ClusterGridRow[] {
  return clusters.map((c) => {
    const members = c.members.map((m) => (typeof m === "string" ? m : m.itemnum))
    const plants = new Set<string>()
    for (const m of c.members) {
      if (typeof m === "string") continue
      for (const s of m.stock ?? []) if (s.plant !== null && s.plant !== undefined && (s.qty ?? 0) > 0) plants.add(String(s.plant))
    }
    return {
      id: c.id,
      kind: c.kind ?? "confirmed",
      survivor: c.survivor ?? "",
      members,
      plants: [...plants].sort(),
      onHand: c.on_hand ?? 0,
      value: c.value ?? 0,
      duplicateValue: c.duplicate_value ?? 0,
      confidence: c.confidence ?? null,
      proposal: c.proposal ?? null,
      proposalStatus: c.proposal_status ?? null,
    }
  })
}

// ---------------------------------------------------------------- GET /api/personas/steward/cluster/{id}

const reservation = loose({
  wonum: z.string().nullish(),
  qty: z.number().nullish(),
  due_date: z.string().nullish(),
  days_to_due: z.number().nullish(),
  status: z.string().nullish(),
})

const stockRow = loose({
  storeroom: z.string().nullish(),
  place: z.string().nullish(),
  qty: z.number().nullish(),
  unit_cost: z.number().nullish(),
  value: z.number().nullish(),
  sap_qty: z.number().nullish(),
  reserved: z.number().nullish(),
  in_transit: z.number().nullish(),
  in_sync: z.boolean().nullish(),
  reservations: z.array(reservation).nullish(),
})
export type StockRow = z.infer<typeof stockRow>

const openDocument = loose({
  kind: z.string().nullish(),
  proposal: z.string().nullish(),
  status: z.string().nullish(),
  qty: z.number().nullish(),
  reference: z.string().nullish(),
  system: z.string().nullish(),
  to_place: z.string().nullish(),
})

export const memberDetail = loose({
  itemnum: z.string(),
  role: z.string().nullish(),
  description: z.string().nullish(),
  manufacturer: z.string().nullish(),
  mpn: z.string().nullish(),
  normalized_mpn: z.string().nullish(),
  status: z.string().nullish(),
  unit_cost: z.number().nullish(),
  on_hand: z.number().nullish(),
  value: z.number().nullish(),
  reserved_total: z.number().nullish(),
  stock: z.array(stockRow).nullish(),
  evidence: z.array(evidenceItem).nullish(),
  open_documents: z.array(openDocument).nullish(),
})
export type MemberDetail = z.infer<typeof memberDetail>

export const attributeRow = loose({
  key: z.string(),
  label: z.string().nullish(),
  values: z.record(z.string(), z.unknown()),
  differs: z.boolean().nullish(),
})
export type AttributeRow = z.infer<typeof attributeRow>

export const mergePlan = loose({
  survivor: z.string().nullish(),
  retire: z.array(z.string()).nullish(),
  lines: z
    .array(
      loose({
        from_item: z.string().nullish(),
        to_item: z.string().nullish(),
        storeroom: z.string().nullish(),
        plant: idish.nullish(),
        sloc: z.string().nullish(),
        qty: z.number().nullish(),
        unit_cost: z.number().nullish(),
        value: z.number().nullish(),
      })
    )
    .nullish(),
  left_out: z.array(loose({ itemnum: z.string(), reason: z.string().nullish() })).nullish(),
  qty_moved: z.number().nullish(),
  value_moved: z.number().nullish(),
})

export const clusterDetail = loose({
  id: z.string(),
  default_survivor: z.string().nullish(),
  survivor: z.string(),
  confidence: z.number().nullish(),
  members: z.array(memberDetail),
  attributes: z.array(attributeRow).nullish(),
  plan: mergePlan,
  warnings: z.array(z.string()).nullish(),
  proposal: loose({
    id: z.string(),
    status: z.string().nullish(),
    approver: z.unknown().nullish(),
    submitted: z.boolean().nullish(),
  }).nullish(),
  totals: loose({ on_hand: z.number().nullish(), value: z.number().nullish() }).nullish(),
})
export type ClusterDetail = z.infer<typeof clusterDetail>

// ---------------------------------------------------------------- POST merge, check, request

export const mergeResult = loose({
  proposal: z.string(),
  status: z.string().nullish(),
  survivor: z.string().nullish(),
  approver: z.unknown().nullish(),
  already_submitted: z.boolean().nullish(),
  link: z.string().nullish(),
  value_moved: z.number().nullish(),
})
export type MergeResult = z.infer<typeof mergeResult>

export const checkMatch = loose({
  itemnum: z.string(),
  description: z.string().nullish(),
  manufacturer: z.string().nullish(),
  mpn: z.string().nullish(),
  score: z.number().nullish(),
  evidence: z.array(evidenceItem).nullish(),
  on_hand: z.number().nullish(),
})
export type CheckMatch = z.infer<typeof checkMatch>

export const checkResult = loose({
  decision: z.string(),
  reasons: z.array(z.string()).nullish(),
  matches: z.array(checkMatch).nullish(),
  use_instead: z.string().nullish(),
})
export type CheckResult = z.infer<typeof checkResult>

export const requestResult = loose({
  submitted: z.boolean(),
  request: z.string().nullish(),
  decision: z.string().nullish(),
  state: z.string().nullish(),
  use_instead: z.string().nullish(),
})
export type RequestResult = z.infer<typeof requestResult>

export type MaterialDraft = { description: string; manufacturer: string; mpn: string; unspsc: string }

export function approverName(a: unknown): string | null {
  if (!a) return null
  if (typeof a === "string") return a
  if (typeof a === "object" && "name" in a && typeof (a as { name: unknown }).name === "string") return (a as { name: string }).name
  return null
}
