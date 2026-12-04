import { z } from "zod"

import { ApiError, loose } from "./core"

/** True when the console does not serve the route (the live routes ship on a separate branch). */
export const isNotFound = (e: unknown) => e instanceof ApiError && e.status === 404

const idish = z.union([z.string(), z.number()])

// ---------------------------------------------------------------- GET /api/live

export const liveListItem = loose({
  id: z.string(),
  type: z.string().nullish(),
  scope: z.string().nullish(),
  item: z.string().nullish(),
  qty: z.number().nullish(),
  status: z.string().nullish(),
  run_state: z.string().nullish(),
  value: z.number().nullish(),
  summary: z.string().nullish(),
})
export type LiveListItem = z.infer<typeof liveListItem>

export const liveList = loose({ proposals: z.array(liveListItem) })

// ---------------------------------------------------------------- GET /api/live/{id}

export const liveDoc = loose({
  type: z.string().nullish(),
  number: idish.nullish(),
  year: idish.nullish(),
})

export const liveStep = loose({
  n: z.number().nullish(),
  code: z.string(),
  label: z.string().nullish(),
  system: z.string().nullish(),
  status: z.string(),
  phase: z.string().nullish(),
  doc: liveDoc.nullish(),
  ts: z.string().nullish(),
  detail: z.string().nullish(),
  calls: z.number().nullish(),
  latency_ms: z.number().nullish(),
})
export type LiveStep = z.infer<typeof liveStep>

export const liveStock = loose({
  system: z.string().nullish(),
  item: z.string().nullish(),
  role: z.string().nullish(),
  location: z.string().nullish(),
  label: z.string().nullish(),
  before: z.number().nullish(),
  now: z.number().nullish(),
  delta: z.number().nullish(),
})
export type LiveStock = z.infer<typeof liveStock>

export const liveChainNode = loose({
  id: z.string(),
  label: z.string().nullish(),
  system: z.string().nullish(),
  state: z.string(),
  doc: idish.nullish(),
  year: idish.nullish(),
  docs: z.array(idish).nullish(),
})
export type LiveChainNode = z.infer<typeof liveChainNode>

export const liveSnapshot = loose({
  proposal: loose({
    id: z.string(),
    type: z.string().nullish(),
    scope: z.string().nullish(),
    item: z.string().nullish(),
    description: z.string().nullish(),
    qty: z.number().nullish(),
    status: z.string().nullish(),
    value: z.number().nullish(),
    criticality: z.string().nullish(),
    summary: z.string().nullish(),
    suggested_approver: z.string().nullish(),
  }),
  run: loose({
    state: z.string(),
    dry_run: z.boolean().nullish(),
    attempt: z.number().nullish(),
    xblnr: z.string().nullish(),
    started_at: z.string().nullish(),
    finished_at: z.string().nullish(),
    elapsed_s: z.number().nullish(),
    error: z.string().nullish(),
    by: z.string().nullish(),
  }),
  steps: z.array(liveStep),
  stock: z.array(liveStock).nullish(),
  chain: z.array(liveChainNode).nullish(),
  can_run: z.boolean().nullish(),
  modes: loose({ sap: z.string().nullish(), maximo: z.string().nullish() }).nullish(),
  polling: loose({ interval_ms: z.number().nullish(), done: z.boolean().nullish() }).nullish(),
})
export type LiveSnapshot = z.infer<typeof liveSnapshot>

// ---------------------------------------------------------------- run, inject, fault

export const runStarted = loose({ started: z.boolean().nullish(), poll: z.string().nullish() })

export const injectResult = loose({ ok: z.boolean().nullish(), system: z.string().nullish(), op: z.string().nullish() })

export const faultStatus = loose({
  armed: loose({ op: z.string().nullish(), armed_at: z.string().nullish(), by: z.string().nullish() }).nullish(),
  label: z.string().nullish(),
  ops: z.record(z.string(), z.string()).nullish(),
})
export type FaultStatus = z.infer<typeof faultStatus>

export type RunBody = { approver: string; dry_run: boolean; pace_ms: number; reason?: string; confirm_real?: boolean }

// ---------------------------------------------------------------- GET /api/proposals/{id}: drafted notifications

export const proposalNotifications = loose({
  execution: loose({
    notifications: z
      .array(
        loose({
          role: z.string().nullish(),
          to: z.union([z.string(), z.array(z.string())]).nullish(),
          cc: z.union([z.string(), z.array(z.string())]).nullish(),
          subject: z.string().nullish(),
          body: z.string().nullish(),
          file: z.string().nullish(),
          status: z.string().nullish(),
        })
      )
      .nullish(),
  }).nullish(),
})

/** Failure choices for the injection control: which system, which call. Labels follow the console's own wording. */
export const INJECT_CHOICES: { value: string; system: "sap" | "maximo"; op: string; label: string }[] = [
  { value: "maximo:create", system: "maximo", op: "create", label: "Maximo: fail the INVUSE create" },
  { value: "maximo:complete", system: "maximo", op: "complete", label: "Maximo: fail the INVUSE complete" },
  { value: "maximo:adjust", system: "maximo", op: "adjust", label: "Maximo: fail a balance adjustment" },
  { value: "maximo:item_status", system: "maximo", op: "item_status", label: "Maximo: fail an item status change" },
  { value: "sap:po", system: "sap", op: "po", label: "SAP: fail the purchase order" },
  { value: "sap:pgi", system: "sap", op: "pgi", label: "SAP: fail goods issue 641" },
  { value: "sap:gr", system: "sap", op: "gr", label: "SAP: fail goods receipt 101" },
  { value: "sap:matdoc", system: "sap", op: "matdoc", label: "SAP: fail the material document" },
]

export function docLabel(d: { type?: string | null; number?: string | number | null } | null | undefined): { type: string; number: string } | null {
  if (!d || d.number === null || d.number === undefined || d.number === "") return null
  return { type: d.type ?? "", number: String(d.number) }
}

export type RunStarted = z.infer<typeof runStarted>
export type InjectResult = z.infer<typeof injectResult>
