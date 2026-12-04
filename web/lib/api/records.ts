import { z } from "zod"

import { ApiError, loose } from "@/lib/api/core"
import { placeLabel, type Profile } from "@/lib/api/settings"
import type { StoreroomWorkspace } from "@/lib/api/personas"

const str = z.string()
const num = z.number()
const idLike = z.union([z.string(), z.number()])

// ------------------------------------------------------------------ EAM record routes (GET /api/eam/...)
export const eamAssetRef = loose({
  num: str.nullish(),
  description: str.nullish(),
  unit: str.nullish(),
  site: str.nullish(),
  criticality: str.nullish(),
  link: str.nullish(),
})

export const proposalBrief = loose({
  id: str,
  type: str.nullish(),
  status: str.nullish(),
  item: str.nullish(),
  summary: str.nullish(),
  link: str.nullish(),
})

export const workOrderRecordSchema = loose({
  kind: str.nullish(),
  wonum: str,
  site: str.nullish(),
  org: str.nullish(),
  description: str.nullish(),
  status: str.nullish(),
  status_label: str.nullish(),
  priority: idLike.nullish(),
  worktype: str.nullish(),
  target_completion: str.nullish(),
  scheduled_start: str.nullish(),
  asset: eamAssetRef.nullish(),
  status_history: z
    .array(
      loose({
        status: str,
        label: str.nullish(),
        date: str.nullish(),
        by: str.nullish(),
        source: str.nullish(),
        current: z.boolean().nullish(),
      })
    )
    .nullish(),
  materials: z
    .array(
      loose({
        item: str,
        description: str.nullish(),
        site: str.nullish(),
        storeroom: str.nullish(),
        qty_required: num.nullish(),
        required_date: str.nullish(),
        direct_request: z.boolean().nullish(),
        on_hand: num.nullish(),
        reserved: num.nullish(),
        available: num.nullish(),
        in_transit: num.nullish(),
        coverage: str.nullish(),
        shortfall: num.nullish(),
      })
    )
    .nullish(),
  materials_summary: loose({ lines: num.nullish(), short: num.nullish(), covered: num.nullish() }).nullish(),
  proposals: z.array(proposalBrief).nullish(),
})
export type WorkOrderRecord = z.infer<typeof workOrderRecordSchema>

export const inventoryRecordSchema = loose({
  kind: str.nullish(),
  itemnum: str,
  description: str.nullish(),
  status: str.nullish(),
  status_label: str.nullish(),
  manufacturer: str.nullish(),
  mpn: str.nullish(),
  uom: str.nullish(),
  commodity: str.nullish(),
  commodity_group: str.nullish(),
  duplicate: loose({
    of: str.nullish(),
    state: str.nullish(),
    proposal: str.nullish(),
    proposal_status: str.nullish(),
  }).nullish(),
  survivor_of: z.array(str).nullish(),
  storerooms: z
    .array(
      loose({
        site: str.nullish(),
        storeroom: str.nullish(),
        status: str.nullish(),
        abc: str.nullish(),
        curbal: num.nullish(),
        reserved: num.nullish(),
        available: num.nullish(),
        in_transit: num.nullish(),
        min: num.nullish(),
        max: num.nullish(),
        safety: num.nullish(),
        order_qty: num.nullish(),
        lead_days: idLike.nullish(),
        avg_cost: num.nullish(),
        last_cost: num.nullish(),
        vendor: str.nullish(),
        last_issue: str.nullish(),
        value: num.nullish(),
        bins: z
          .array(loose({ binnum: str.nullish(), lotnum: str.nullish(), condition: str.nullish(), curbal: num.nullish() }))
          .nullish(),
      })
    )
    .nullish(),
  totals: loose({
    curbal: num.nullish(),
    reserved: num.nullish(),
    available: num.nullish(),
    value: num.nullish(),
  }).nullish(),
})
export type InventoryRecord = z.infer<typeof inventoryRecordSchema>

export const invuseRecordSchema = loose({
  kind: str.nullish(),
  invusenum: idLike,
  usetype: str.nullish(),
  status: str.nullish(),
  status_label: str.nullish(),
  site: str.nullish(),
  description: str.nullish(),
  status_date: str.nullish(),
  changed_by: str.nullish(),
  from_storeroom: str.nullish(),
  lines: z
    .array(
      loose({
        n: idLike.nullish(),
        item: str,
        qty: num.nullish(),
        from_site: str.nullish(),
        from_storeroom: str.nullish(),
        from_bin: str.nullish(),
        to_site: str.nullish(),
        to_storeroom: str.nullish(),
        to_bin: str.nullish(),
      })
    )
    .nullish(),
  cross_site: z.boolean().nullish(),
  sap_documents: z
    .array(
      loose({
        system: str.nullish(),
        type: str.nullish(),
        number: idLike.nullish(),
        year: idLike.nullish(),
        step: str.nullish(),
        status: str.nullish(),
        ts: str.nullish(),
        reversal: z.boolean().nullish(),
      })
    )
    .nullish(),
  xblnr: str.nullish(),
  proposal: loose({
    id: str,
    type: str.nullish(),
    status: str.nullish(),
    item: str.nullish(),
    summary: str.nullish(),
    execution_status: str.nullish(),
    dry_run: z.boolean().nullish(),
    live: str.nullish(),
  }).nullish(),
})
export type InvuseRecord = z.infer<typeof invuseRecordSchema>

export const assetRecordSchema = loose({
  kind: str.nullish(),
  num: str,
  description: str.nullish(),
  unit: str.nullish(),
  site: str.nullish(),
  criticality: str.nullish(),
  work_orders: z
    .array(
      loose({
        wonum: str,
        site: str.nullish(),
        status: str.nullish(),
        priority: idLike.nullish(),
        description: str.nullish(),
        target_completion: str.nullish(),
      })
    )
    .nullish(),
  spare_parts: z
    .array(
      loose({
        item: str,
        description: str.nullish(),
        item_status: str.nullish(),
        abc: str.nullish(),
        work_orders: z.array(str).nullish(),
        qty_required: num.nullish(),
        on_hand_site: num.nullish(),
        available_site: num.nullish(),
        available_network: num.nullish(),
      })
    )
    .nullish(),
  spare_parts_basis: str.nullish(),
})
export type AssetRecord = z.infer<typeof assetRecordSchema>

export type RecordKind = "workorder" | "inventory" | "invuse" | "asset"

/** Path of a record route, without the /api prefix. */
export const eamPath = (kind: RecordKind, id: string) => `/eam/${kind}/${encodeURIComponent(id)}`

/**
 * Tells a missing record from a missing route. The records API answers 404 `No <kind> <id>` for an unknown record
 * and the generic `Not found: GET <path>` when the console does not serve /api/eam at all.
 */
export function describeRecordError(error: unknown, kind: RecordKind, id: string) {
  if (error instanceof ApiError && error.status === 404) {
    if (/^Not found:/i.test(error.message)) {
      return { type: "missing-route" as const, route: `GET /api${eamPath(kind, id)}`, message: error.message }
    }
    return { type: "missing-record" as const, route: `GET /api${eamPath(kind, id)}`, message: error.message }
  }
  return null
}

// ------------------------------------------------------------------ list sources
/** GET /api/overview: one row per item with a cell per storeroom. */
export const overviewSchema = loose({
  as_of: str.nullish(),
  storerooms: z
    .array(loose({ site: str.nullish(), storeroom: str, plant: str.nullish(), sloc: str.nullish(), label: str.nullish() }))
    .nullish(),
  rows: z.array(
    loose({
      itemnum: str,
      description: str.nullish(),
      criticality: str.nullish(),
      unit_cost: num.nullish(),
      flags: z.array(str).nullish(),
      cells: z.record(
        z.string(),
        loose({
          curbal: num.nullish(),
          reserved: num.nullish(),
          available: num.nullish(),
          in_transit: num.nullish(),
          sstock: num.nullish(),
          minlevel: num.nullish(),
          maxlevel: num.nullish(),
          status: str.nullish(),
        })
      ),
    })
  ),
})
export type Overview = z.infer<typeof overviewSchema>

const locSchema = loose({ plant: str.nullish(), sloc: str.nullish(), storeroom: str.nullish() })

/** GET /api/proposals, reduced to what the inventory usage list needs. */
export const proposalsForUsageSchema = loose({
  proposals: z.array(
    loose({
      id: str,
      type: str.nullish(),
      status: str.nullish(),
      item: str.nullish(),
      qty: num.nullish(),
      scope: str.nullish(),
      from: locSchema.nullish(),
      to: locSchema.nullish(),
      execution: loose({
        status: str.nullish(),
        dry_run: z.boolean().nullish(),
        steps: z
          .array(
            loose({
              step: str.nullish(),
              system: str.nullish(),
              status: str.nullish(),
              doc: loose({ type: str.nullish(), number: idLike.nullish(), year: idLike.nullish() }).nullish(),
            })
          )
          .nullish(),
      }).nullish(),
    })
  ),
})
export type ProposalsForUsage = z.infer<typeof proposalsForUsageSchema>

export type UsageRow = {
  invusenum: string
  item: string
  qty: number | null
  from: string
  to: string
  proposal: string | null
  proposalStatus: string | null
  source: "Executed transfer" | "In transit"
  eta: string | null
}

/** Inventory usage records the console knows about: INVUSE documents the agent created, and transfers in transit at the storeroom. */
export function buildUsageRows(proposals: ProposalsForUsage | undefined, storeroom: StoreroomWorkspace | undefined, profile: Profile | undefined): UsageRow[] {
  const rows = new Map<string, UsageRow>()
  for (const p of proposals?.proposals ?? []) {
    if (p.execution?.dry_run) continue
    for (const s of p.execution?.steps ?? []) {
      const d = s.doc
      if (!d || s.status !== "ok" || d.number === null || d.number === undefined) continue
      if (!String(d.type ?? "").toUpperCase().startsWith("INVUSE")) continue
      const num = String(d.number)
      rows.set(num, {
        invusenum: num,
        item: p.item ?? "",
        qty: p.qty ?? null,
        from: p.from ? placeLabel(profile, p.from.plant, p.from.sloc) : "",
        to: p.to ? placeLabel(profile, p.to.plant, p.to.sloc) : "",
        proposal: p.id,
        proposalStatus: p.status ?? null,
        source: "Executed transfer",
        eta: null,
      })
    }
  }
  for (const r of storeroom?.inbound ?? []) {
    if (r.kind !== "transfer_in_transit" || r.reference === null || r.reference === undefined) continue
    const num = String(r.reference)
    if (rows.has(num)) continue
    rows.set(num, {
      invusenum: num,
      item: r.item,
      qty: r.qty,
      from: r.from_place ?? "",
      to: r.to_place ?? "",
      proposal: r.proposal ?? null,
      proposalStatus: null,
      source: "In transit",
      eta: r.eta ?? null,
    })
  }
  return [...rows.values()]
}

/** Worst stock status across storerooms, for the inventory list. */
const STOCK_RANK = ["short", "low", "eo", "excess", "ok"]
export const stockRank = (status: string) => STOCK_RANK.indexOf(status)

export function worstStockStatus(statuses: (string | null | undefined)[]) {
  const known = statuses.filter((s): s is string => !!s)
  if (!known.length) return "ok"
  return known.sort((a, b) => STOCK_RANK.indexOf(a) - STOCK_RANK.indexOf(b))[0]
}
