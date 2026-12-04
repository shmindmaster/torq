import { z } from "zod"

import { loose } from "@/lib/api/core"

const nn = z.number().nullish()
const ns = z.string().nullish()

/* ------------------------------------------------------------------ state */

export const approverSchema = loose({
  category: ns,
  label: ns,
  role: ns,
  person: ns,
  title: ns,
  email: ns,
})

export const onboardingStateSchema = loose({
  connections: loose({
    sap: loose({ base_url: ns, client: z.union([z.string(), z.number()]).nullish(), mode: ns }).nullish(),
    maximo: loose({ base_url: ns }).nullish(),
  }).nullish(),
  storerooms: z.array(z.unknown()).nullish(),
  policy: z.record(z.string(), z.unknown()).nullish(),
  approvers: z.array(approverSchema).nullish(),
  customer: z.unknown(),
  material_entries: nn,
  last_saved: z.unknown(),
  maximo_mode: ns,
  sap_mode_env: ns,
})
export type OnboardingState = z.infer<typeof onboardingStateSchema>

/* ------------------------------------------------------------------ connection tests */

export const sapTestSchema = loose({
  system: ns,
  ok: z.boolean().nullish(),
  mode: ns,
  base_url: ns,
  client: z.union([z.string(), z.number()]).nullish(),
  latency_ms: nn,
  services: z
    .array(
      loose({
        name: z.string(),
        protocol: ns,
        path: ns,
        found: z.boolean().nullish(),
        status: z.union([z.string(), z.number()]).nullish(),
        ms: nn,
        note: ns,
      })
    )
    .nullish(),
  detail: ns,
  error: z.unknown(),
})
export type SapTest = z.infer<typeof sapTestSchema>

export const maximoTestSchema = loose({
  system: ns,
  ok: z.boolean().nullish(),
  mode: ns,
  base_url: ns,
  latency_ms: nn,
  sites: z.array(z.unknown()).nullish(),
  storerooms: z
    .array(loose({ site: ns, storeroom: ns, description: ns, status: ns }))
    .nullish(),
  counts: loose({ items: nn, inventory: nn, work_orders: nn, transfers: nn }).nullish(),
  error: z.unknown(),
})
export type MaximoTest = z.infer<typeof maximoTestSchema>

/** A readable message from an `error` that may be a string, an object or missing. */
export function errorText(e: unknown): string {
  if (!e) return ""
  if (typeof e === "string") return e
  if (typeof e === "object") {
    const m = (e as Record<string, unknown>).message
    if (typeof m === "string") return m
  }
  return "The system returned an error."
}

/* ------------------------------------------------------------------ mapping */

const signalSchema = loose({ signal: ns, weight: nn, why: ns })
const suggestionSchema = loose({
  plant: z.union([z.string(), z.number()]).nullish(),
  sloc: z.union([z.string(), z.number()]).nullish(),
  confidence: nn,
  level: ns,
  signals: z.array(signalSchema).nullish(),
})
export type MappingSuggestion = z.infer<typeof suggestionSchema>

export const mappingRowSchema = loose({
  site: z.string(),
  storeroom: z.string(),
  items: nn,
  current: loose({ plant: z.union([z.string(), z.number()]).nullish(), sloc: z.union([z.string(), z.number()]).nullish() }).nullish(),
  suggestion: suggestionSchema.nullish(),
  alternatives: z.array(suggestionSchema).nullish(),
  status: ns,
})
export type MappingRow = z.infer<typeof mappingRowSchema>

export const mappingSchema = loose({
  rows: z.array(mappingRowSchema),
  locations: z
    .array(
      loose({
        plant: z.union([z.string(), z.number()]),
        sloc: z.union([z.string(), z.number()]),
        label: ns,
        materials: nn,
      })
    )
    .nullish(),
})

export type MappingResult = z.infer<typeof mappingSchema>

/* ------------------------------------------------------------------ materials */

export const materialsSchema = loose({
  rows: z.array(
    loose({
      item: z.string(),
      description: ns,
      material: ns,
      method: ns,
      confidence: nn,
      note: ns,
    })
  ),
  unmatched: z.array(z.unknown()).nullish(),
  summary: loose({
    total: nn,
    matched: nn,
    match_rate: nn,
    by_method: z.record(z.string(), z.number()).nullish(),
  }).nullish(),
  material_map: z.record(z.string(), z.string()).nullish(),
  full_map: z.record(z.string(), z.unknown()).nullish(),
  import_errors: z.array(z.unknown()).nullish(),
  imported: nn,
  sap_materials: nn,
})
export type MaterialsResult = z.infer<typeof materialsSchema>

/** An unmatched entry may be an item number or an object with one. */
export function unmatchedLabel(u: unknown): string {
  if (typeof u === "string") return u
  if (u && typeof u === "object") {
    const o = u as Record<string, unknown>
    const item = o.item ?? o.id
    const desc = o.description
    return [item, desc].filter((x) => typeof x === "string" && x).join("  ")
  }
  return String(u)
}

/* ------------------------------------------------------------------ policy */

export const policySchema = loose({
  policy: z.record(z.string(), z.unknown()).nullish(),
  errors: z.array(loose({ key: ns, message: ns })).nullish(),
  changes: z.array(loose({ key: z.string(), before: z.unknown(), after: z.unknown() })).nullish(),
  approvers: z.array(approverSchema).nullish(),
})
export type PolicyResult = z.infer<typeof policySchema>

export function valueText(v: unknown): string {
  if (v === null || v === undefined) return "not set"
  if (typeof v === "object") {
    try {
      return JSON.stringify(v)
    } catch {
      return String(v)
    }
  }
  return String(v)
}

/* ------------------------------------------------------------------ first scan */

export const firstScanSchema = loose({
  dry_run: z.boolean().nullish(),
  as_of: ns,
  items: nn,
  positions: nn,
  findings: loose({
    duplicates: loose({ clusters: nn, review: nn, duplicate_items: nn, value: nn }).nullish(),
    shortages: loose({ short_positions: nn, transfers: nn, requisitions: nn, covered_by_in_transit: nn }).nullish(),
    eo: loose({ items: nn, positions: nn, value: nn, idle_months: nn }).nullish(),
    drift: loose({ items: nn, list: z.array(z.unknown()).nullish() }).nullish(),
  }).nullish(),
  projected_value: loose({
    categories: z.array(loose({ key: ns, label: ns, count: nn, value: nn })).nullish(),
    total: nn,
    requisition_spend: loose({ count: nn, value: nn }).nullish(),
    basis: ns,
  }).nullish(),
  proposals: loose({ total: nn, by_type: z.record(z.string(), z.number()).nullish() }).nullish(),
  top: z
    .array(loose({ item: ns, type: ns, summary: ns, value: nn, risk: ns }))
    .nullish(),
  systems: z.unknown(),
})
export type FirstScan = z.infer<typeof firstScanSchema>

/* ------------------------------------------------------------------ save */

export const saveSchema = loose({
  saved_at: ns,
  saved_by: ns,
  files: z
    .record(z.string(), loose({ before: z.unknown(), after: z.unknown(), written: z.boolean().nullish() }))
    .nullish(),
  policy_diff: z.unknown(),
  changes: loose({
    policy: z.unknown(),
    storerooms: z.unknown(),
    materials_mapped: z.unknown(),
  }).nullish(),
  audit: z.unknown(),
})
export type SaveResult = z.infer<typeof saveSchema>

/* ------------------------------------------------------------------ draft (component state, never persisted) */

export type DraftConnections = {
  sap: { base_url: string; client: string; mode: "mock" | "real"; user?: string; password?: string }
  maximo: { base_url: string; apikey?: string }
}

export type Draft = {
  connections: DraftConnections
  /** Confirmed mapping rows: one per Maximo storeroom. */
  mapping: { site: string; storeroom: string; plant: string; sloc: string }[]
  policy: Record<string, unknown>
  material_map: Record<string, string>
  match_rate: number | null
}

/** The connection block with credentials removed, safe to send to routes that only need addresses. */
export function publicConnections(c: DraftConnections) {
  return {
    sap: { base_url: c.sap.base_url, client: c.sap.client, mode: c.sap.mode },
    maximo: { base_url: c.maximo.base_url },
  }
}

/** The connection block with credentials, for the test and scan routes that need to authenticate. */
export function authConnections(c: DraftConnections) {
  return {
    sap: {
      base_url: c.sap.base_url,
      client: c.sap.client,
      mode: c.sap.mode,
      ...(c.sap.user ? { user: c.sap.user } : {}),
      ...(c.sap.password ? { password: c.sap.password } : {}),
    },
    maximo: {
      base_url: c.maximo.base_url,
      ...(c.maximo.apikey ? { apikey: c.maximo.apikey } : {}),
    },
  }
}

/** The draft body for first-scan and save: no credentials. */
export function draftBody(d: Draft, withCredentials: boolean) {
  return {
    connections: withCredentials ? authConnections(d.connections) : publicConnections(d.connections),
    mapping: d.mapping,
    policy: d.policy,
    material_map: d.material_map,
    match_rate: d.match_rate,
  }
}
