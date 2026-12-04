import { z } from "zod"

import type { StatusTone } from "@/lib/domain"

import { loose } from "./core"
import { strOrNum } from "./proposals"

export const auditEventSchema = loose({
  ts: z.string().nullish(),
  run: z.string().nullish(),
  actor: z.string().nullish(),
  event: z.string(),
  proposal: z.string().nullish(),
  decision: z.string().nullish(),
  reason: z.string().nullish(),
  role: z.string().nullish(),
  changed: z.array(z.string()).nullish(),
  system: z.string().nullish(),
  method: z.string().nullish(),
  path: z.string().nullish(),
  status: strOrNum.nullish(),
  ms: z.number().nullish(),
  request: z.unknown().optional(),
  response: z.unknown().optional(),
  before: z.unknown().optional(),
  after: z.unknown().optional(),
})
export type AuditEvent = z.infer<typeof auditEventSchema>

export const auditSchema = loose({ events: z.array(auditEventSchema) })
export type AuditData = z.infer<typeof auditSchema>

/** One stored field of an event as text, or "" when absent. */
export function evField(e: AuditEvent, key: string): string {
  const v = (e as Record<string, unknown>)[key]
  if (v === undefined || v === null) return ""
  if (typeof v === "string") return v
  if (typeof v === "number" || typeof v === "boolean") return String(v)
  return ""
}

type Meta = { label: string; tone: StatusTone }

const META: Record<string, Meta> = {
  decision: { label: "Decision", tone: "info" },
  proposal_created: { label: "Proposal created", tone: "neutral" },
  scan_started: { label: "Scan started", tone: "neutral" },
  scan_completed: { label: "Scan completed", tone: "neutral" },
  execution_started: { label: "Execution started", tone: "violet" },
  execution_finished: { label: "Execution finished", tone: "success" },
  execution_refused: { label: "Execution refused", tone: "danger" },
  fulfilment_pack: { label: "Fulfilment pack", tone: "neutral" },
  fulfilment_failed: { label: "Fulfilment failed", tone: "danger" },
  compensation_failed: { label: "Compensation failed", tone: "danger" },
  guardrails_saved: { label: "Guardrails saved", tone: "warning" },
  step: { label: "Step", tone: "neutral" },
  http: { label: "HTTP call", tone: "neutral" },
  workflow_saved: { label: "Workflow saved", tone: "neutral" },
  merge_submitted: { label: "Merge submitted", tone: "neutral" },
  material_check: { label: "Material check", tone: "neutral" },
  material_request: { label: "Material request", tone: "neutral" },
  episode_reset: { label: "Episode reset", tone: "warning" },
  demo_reset: { label: "Data reset", tone: "warning" },
  demo_fault_armed: { label: "Fault armed", tone: "warning" },
}

export function eventMeta(event: string): Meta {
  return META[event] ?? { label: event.replace(/_/g, " "), tone: "neutral" }
}

/** A plain phrase for what happened, without the actor or the proposal (those render as separate elements). */
export function describeEvent(e: AuditEvent): string {
  switch (e.event) {
    case "decision":
      return e.decision === "approve" ? "approved" : e.decision === "reject" ? "rejected" : `recorded a ${e.decision ?? "decision"} on`
    case "proposal_created": {
      const item = evField(e, "item")
      const type = evField(e, "type").replace(/_/g, " ")
      return `proposed a ${type || "change"}${item ? ` for ${item}` : ""}:`
    }
    case "scan_started":
      return "started a scan of SAP and Maximo"
    case "scan_completed":
      return `finished the scan, ${evField(e, "proposals") || "no"} proposals`
    case "execution_started":
      return evField(e, "dry_run") === "false" ? "started a live execution of" : "started a dry run of"
    case "execution_finished":
      return `finished execution (${evField(e, "status") || "unknown"}) of`
    case "execution_refused":
      return "was refused execution of"
    case "fulfilment_pack":
      return "generated the fulfilment pack for"
    case "fulfilment_failed":
      return "could not build the fulfilment pack for"
    case "compensation_failed":
      return "failed to reverse a posting for"
    case "guardrails_saved":
      return `changed guardrails${e.changed?.length ? ` (${e.changed.join(", ")})` : ""}`
    case "step":
      return `ran ${evField(e, "step") || "a step"} (${evField(e, "status") || "n/a"}) for`
    case "http":
      return `called ${e.system ?? "a system"} ${e.method ?? ""} ${e.path ?? ""}`.trim()
    default:
      return eventMeta(e.event).label.toLowerCase()
  }
}

/** Query path for the audit log. */
export function auditPath(opts: { proposal?: string; limit?: number; http?: boolean; full?: boolean }) {
  const p = new URLSearchParams()
  if (opts.proposal) p.set("proposal", opts.proposal)
  p.set("limit", String(opts.limit ?? 200))
  if (opts.http) p.set("http", "1")
  if (opts.full) p.set("full", "1")
  return `/audit?${p.toString()}`
}
