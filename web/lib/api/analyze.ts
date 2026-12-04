import { z } from "zod"

import { loose } from "@/lib/api/core"
import { PROPOSAL_TYPES, SITES, STATUS } from "@/lib/domain"
import { titleCase } from "@/lib/fmt"
import { toAppHref } from "@/lib/links"

const nn = z.number().nullish()
const ns = z.string().nullish()
const idish = z.union([z.string(), z.number()]).nullish()
const unitsMap = z.record(z.string(), z.string()).nullish()

/* ------------------------------------------------------------------ metrics */

const cycleStat = loose({ n: nn, median_h: nn, p90_h: nn, median_label: ns, p90_label: ns })
const callStats = loose({ calls: nn, errors: nn, error_rate_pct: nn, p50_ms: nn, p95_ms: nn, max_ms: nn })
const slaStat = loose({ n: nn, median_h: nn, p90_h: nn, median_label: ns, p90_label: ns, target_h: nn, within_target_pct: nn })

export const metricsSchema = loose({
  as_of: ns,
  units: unitsMap,
  kpis: loose({
    proposals: nn,
    actionable: nn,
    executed: nn,
    executed_value: nn,
    recommended_value: nn,
    real_runs: nn,
    auto_approve_rate: nn,
    median_detect_to_approve_h: nn,
    median_detect_to_approve_label: ns,
    sap_error_rate_pct: nn,
    maximo_error_rate_pct: nn,
    sap_p95_ms: nn,
    maximo_p95_ms: nn,
    drift_incidents: nn,
    compensations: nn,
    awaiting_human: nn,
    awaiting_breaching_sla: nn,
  }).nullish(),
  cycle_times: z.record(z.string(), cycleStat).nullish(),
  approvals: loose({
    approved: nn,
    auto_approved: nn,
    human_approved: nn,
    rejected: nn,
    auto_approve_rate: nn,
    sla: loose({ overall: slaStat.nullish(), by_criticality: z.record(z.string(), slaStat).nullish() }).nullish(),
    awaiting: loose({ count: nn, oldest_h: nn, breaching_sla: nn }).nullish(),
  }).nullish(),
  integrations: loose({
    total: callStats.nullish(),
    by_system: z.record(z.string(), callStats).nullish(),
  }).nullish(),
  sla_targets_h: z.record(z.string(), z.number()).nullish(),
})
export type Metrics = z.infer<typeof metricsSchema>

/* ------------------------------------------------------------------ charts */

const chartPoint = loose({ x: z.union([z.string(), z.number()]), y: nn })
const chartSchema = loose({
  title: ns,
  unit: ns,
  x: ns,
  series: z.array(loose({ name: z.string(), points: z.array(chartPoint) })).nullish(),
  rows: z.array(z.record(z.string(), z.unknown())).nullish(),
})
export const chartsSchema = loose({
  as_of: ns,
  units: unitsMap,
  charts: z.record(z.string(), chartSchema),
})
export type Chart = z.infer<typeof chartSchema>
export type ChartRow = Record<string, unknown>

export function rowNum(r: ChartRow, key: string): number {
  const v = r[key]
  return typeof v === "number" && Number.isFinite(v) ? v : 0
}
export function rowNumOrNull(r: ChartRow, key: string): number | null {
  const v = r[key]
  return typeof v === "number" && Number.isFinite(v) ? v : null
}
export function rowStr(r: ChartRow, key: string): string {
  const v = r[key]
  return v === null || v === undefined ? "" : String(v)
}

/** A series chart as one row per x with a column per series name, ready for the chart components. */
export function seriesRows(chart: Chart | undefined): ChartRow[] {
  const byX = new Map<string, ChartRow>()
  for (const s of chart?.series ?? []) {
    for (const p of s.points) {
      const key = String(p.x)
      const row = byX.get(key) ?? { x: key }
      row[s.name] = p.y ?? 0
      byX.set(key, row)
    }
  }
  return [...byX.values()]
}

/* ------------------------------------------------------------------ breakdown */

export const breakdownSchema = loose({
  pivot: loose({
    rows: z.array(z.string()),
    cols: z.array(z.string()),
    cells: z.record(z.string(), z.record(z.string(), z.number())),
    row_totals: z.record(z.string(), z.number()),
    col_totals: z.record(z.string(), z.number()),
    total: z.number(),
    dimension: loose({ rows: ns, cols: ns }).nullish(),
    measure: ns,
  }),
  units: unitsMap,
  filters: z.record(z.string(), z.unknown()).nullish(),
  proposals: z.array(
    loose({
      id: z.string(),
      type: ns,
      item: ns,
      plant: ns,
      criticality: ns,
      status: ns,
      value: nn,
      decision: ns,
      created_at: ns,
      link: ns,
    })
  ),
  matching: nn,
  options: z.record(z.string(), z.array(z.string())),
  dimensions: z.array(z.string()).nullish(),
  measures: z.array(z.string()).nullish(),
})
export type Breakdown = z.infer<typeof breakdownSchema>
export type BreakdownProposal = Breakdown["proposals"][number]

export const DIMENSION_LABELS: Record<string, string> = {
  type: "Proposal type",
  plant: "Plant",
  criticality: "Criticality",
  status: "Status",
  scope: "Scope",
  category: "Value category",
  decision: "How decided",
  day: "Day detected",
}
export const MEASURE_LABELS: Record<string, string> = {
  count: "Proposal count",
  value: "Recommended value (USD)",
  executed_value: "Executed value (USD)",
}

/** Human label for one value of a breakdown dimension. */
export function dimValueLabel(dim: string | null | undefined, value: string): string {
  if (dim === "plant") {
    const site = SITES.find((s) => s.plant === value)
    return site ? `${site.plant} ${site.name}` : value
  }
  if (dim === "type") return PROPOSAL_TYPES[value]?.label ?? titleCase(value)
  if (dim === "status") return STATUS[value]?.label ?? titleCase(value)
  if (dim === "category" || dim === "decision" || dim === "scope") return titleCase(value)
  return value
}

/* ------------------------------------------------------------------ runs */

const runDocument = loose({ system: ns, type: ns, number: idish, year: idish, step: ns, status: ns })

export const runSummarySchema = loose({
  id: z.string(),
  proposal: ns,
  key: ns,
  type: ns,
  item: ns,
  qty: idish,
  scope: ns,
  criticality: ns,
  value: nn,
  from_plant: idish,
  to_plant: idish,
  plants: ns,
  actor: ns,
  dry_run: z.boolean().nullish(),
  attempt: nn,
  started_at: ns,
  finished_at: ns,
  status: ns,
  compensated: z.boolean().nullish(),
  documents: z.array(runDocument).nullish(),
  steps_count: nn,
  reconcile_ok: z.boolean().nullish(),
  http: loose({ calls: nn, errors: nn, ms_total: nn, ms_max: nn }).nullish(),
})
export type RunSummary = z.infer<typeof runSummarySchema>

export const runsSchema = loose({
  runs: z.array(runSummarySchema),
  count: nn,
  total: nn,
  facets: loose({
    statuses: z.array(z.string()).nullish(),
    types: z.array(z.string()).nullish(),
    plants: z.array(loose({ id: z.string(), label: z.string() })).nullish(),
    actors: z.array(z.string()).nullish(),
  }).nullish(),
})

export const runDetailSchema = loose({
  ...runSummarySchema.shape,
  steps: z
    .array(
      loose({
        n: nn,
        step: ns,
        system: ns,
        action: ns,
        status: ns,
        doc: z.unknown(),
        before: z.unknown(),
        after: z.unknown(),
        detail: z.unknown(),
        ts: ns,
      })
    )
    .nullish(),
  reconcile: loose({
    ok: z.boolean().nullish(),
    detail: ns,
    before: z.unknown(),
    after: z.unknown(),
    checks: z
      .array(loose({ name: ns, expected: z.unknown(), actual: z.unknown(), ok: z.boolean().nullish() }))
      .nullish(),
  }).nullish(),
  calls: z
    .array(
      loose({
        ts: ns,
        system: ns,
        protocol: ns,
        operation: ns,
        status: idish,
        ms: nn,
        error: z.unknown(),
        error_kind: z.unknown(),
      })
    )
    .nullish(),
  notes: z.array(loose({ event: ns, ts: ns, detail: z.unknown() })).nullish(),
  proposal_info: loose({
    description: ns,
    status: ns,
    criticality: ns,
    decisions: z.array(z.unknown()).nullish(),
  }).nullish(),
  links: z.record(z.string(), z.string()).nullish(),
})
export type RunDetail = z.infer<typeof runDetailSchema>
export type RunStep = NonNullable<RunDetail["steps"]>[number]

/** The document a step posted, when it posted one. */
export function stepDoc(step: RunStep): { type: string; number: string; year: string } | null {
  const d = step.doc
  if (!d || typeof d !== "object") return null
  const rec = d as Record<string, unknown>
  if (rec.number === undefined || rec.number === null || rec.number === "") return null
  return {
    type: rec.type === undefined || rec.type === null ? "" : String(rec.type),
    number: String(rec.number),
    year: rec.year === undefined || rec.year === null ? "" : String(rec.year),
  }
}

/** Compact JSON for a before or after snapshot; empty for nothing. */
export function snapshotText(v: unknown): string {
  if (v === null || v === undefined) return ""
  if (typeof v === "object" && Object.keys(v as object).length === 0) return ""
  try {
    return JSON.stringify(v, null, 1)
  } catch {
    return String(v)
  }
}

/* ------------------------------------------------------------------ alerts */

export const alertRuleSchema = loose({
  id: z.string(),
  name: z.string(),
  type: z.string(),
  enabled: z.boolean().nullish(),
  severity: z.string(),
  notify_role: ns,
  params: z.record(z.string(), z.unknown()).nullish(),
})
export type AlertRule = z.infer<typeof alertRuleSchema>

export const alertEventSchema = loose({
  id: z.string(),
  rule_id: ns,
  rule_name: ns,
  severity: z.string(),
  ts: ns,
  recorded_at: ns,
  title: z.string(),
  detail: ns,
  subject: loose({ proposal: ns, run: ns, item: ns, criticality: ns }).nullish(),
  evidence_link: ns,
  evidence: z.record(z.string(), z.unknown()).nullish(),
  proposal_status: ns,
  notification: loose({
    drafted: z.boolean().nullish(),
    sent: z.boolean().nullish(),
    to: loose({ role: ns, name: ns, title: ns, email: ns }).nullish(),
    subject: ns,
    body: ns,
  }).nullish(),
})
export type AlertEvent = z.infer<typeof alertEventSchema>

export const alertsSchema = loose({
  rules: z.array(alertRuleSchema),
  sla_hours: z.record(z.string(), z.number()).nullish(),
  history: z.array(alertEventSchema),
  roles: z.array(loose({ role: z.string(), title: z.string() })).nullish(),
  types: z.array(z.string()).nullish(),
  severities: z.array(z.string()).nullish(),
  file: ns,
})

export const evaluateSchema = loose({
  new: nn,
  events: z.array(alertEventSchema).nullish(),
  history_total: nn,
})
export const ruleSaveSchema = loose({ rule: alertRuleSchema })
export const okSchema = loose({ ok: z.boolean().nullish() })
export type EvaluateResult = z.infer<typeof evaluateSchema>
export type RuleSaveResult = z.infer<typeof ruleSaveSchema>
export type OkResult = z.infer<typeof okSchema>

/** One-line description of what a rule watches, from its type and params. */
export function describeRule(rule: AlertRule): string {
  const p = rule.params ?? {}
  const crit = Array.isArray(p.criticality) ? (p.criticality as unknown[]).map(String).join(", ") : ""
  switch (rule.type) {
    case "unapproved_age":
      return `Criticality ${crit || "any"} waiting for a human decision over ${String(p.hours ?? "?")} h`
    case "error_rate":
      return `${String(p.system ?? "System")} call error rate over ${String(p.threshold_pct ?? "?")}% in ${String(p.window_minutes ?? "?")} min (at least ${String(p.min_calls ?? "?")} calls)`
    case "drift":
      return `Stock drift or failed reconciliation on criticality ${crit || "any"}`
    case "compensation":
      return `An execution was unwound by reversals${crit ? ` (criticality ${crit})` : ""}`
    default:
      return titleCase(rule.type)
  }
}

/** Next route for an evidence link from the Analyze API (`/analyze/runs?run=ID`, `/interfaces`, hash routes). */
export function evidenceHref(link: string | null | undefined): string {
  if (!link) return "/analyze/runs"
  const m = link.match(/^\/analyze\/runs\?run=([\w.-]+)/)
  if (m) return `/analyze/runs/${m[1]}`
  if (link.startsWith("/interfaces")) return "/connections"
  return toAppHref(link)
}
