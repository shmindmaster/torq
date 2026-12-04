import { z } from "zod"

import { loose } from "./core"

const record = z.record(z.string(), z.unknown())

export const overviewSchema = loose({
  as_of: z.string().nullish(),
  summary: loose({
    items: z.number().nullish(),
    short: z.number().nullish(),
    proposals: z.number().nullish(),
    open_exceptions: z.number().nullish(),
  }).nullish(),
})
export type OverviewData = z.infer<typeof overviewSchema>

const exceptionItem = loose({
  id: z.string(),
  item: z.string().nullish(),
  type: z.string().nullish(),
  status: z.string().nullish(),
  value: z.number().nullish(),
  criticality: z.string().nullish(),
  why: z.string().nullish(),
  facts: z.array(z.string()).nullish(),
  evidence: z.array(loose({ label: z.string().nullish(), href: z.string().nullish() })).nullish(),
  also: z.array(z.string()).nullish(),
})

export const exceptionsSchema = loose({
  groups: z.array(
    loose({
      reason: z.string(),
      title: z.string().nullish(),
      explain: z.string().nullish(),
      count: z.number().nullish(),
      items: z.array(exceptionItem),
    })
  ),
  total: z.number().nullish(),
})
export type ExceptionsData = z.infer<typeof exceptionsSchema>
export type ExceptionItem = z.infer<typeof exceptionItem>

const chart = loose({
  title: z.string().nullish(),
  unit: z.string().nullish(),
  x: z.string().nullish(),
  series: z
    .array(
      loose({
        name: z.string(),
        points: z.array(loose({ x: z.string(), y: z.number().nullish() })),
      })
    )
    .nullish(),
  rows: z.array(record).nullish(),
})

export const chartsSchema = loose({
  as_of: z.string().nullish(),
  charts: z.record(z.string(), chart),
})
export type ChartsData = z.infer<typeof chartsSchema>

export const kpisSchema = loose({
  as_of: z.string().nullish(),
  scope: z.string().nullish(),
  carrying_cost_rate: z.number().nullish(),
  inventory: loose({
    total_value_usd: z.number().nullish(),
    sku_count: z.number().nullish(),
    stocked_positions: z.number().nullish(),
  }).nullish(),
  scene1_master_data: loose({
    duplicate_groups: z.number().nullish(),
    duplicate_items: z.number().nullish(),
    inventory_freed_usd: z.number().nullish(),
  }).nullish(),
  scene2_move_dont_buy: loose({
    short_positions: z.number().nullish(),
    solved_by_transfer: z.number().nullish(),
    need_purchase: z.number().nullish(),
    covered_by_in_transit: z.number().nullish(),
    purchase_avoided_usd: z.number().nullish(),
  }).nullish(),
  scene3_eo: loose({
    positions: z.number().nullish(),
    value_usd: z.number().nullish(),
    annual_carrying_cost_usd: z.number().nullish(),
  }).nullish(),
  headline: loose({
    stockout_positions_resolved_by_transfer: z.number().nullish(),
    capital_freed_or_avoided_usd: z.number().nullish(),
    eo_value_usd: z.number().nullish(),
    duplicates_found: z.number().nullish(),
  }).nullish(),
})
export type KpisData = z.infer<typeof kpisSchema>

/** A named series from a chart in /api/analyze/charts as plain numbers, oldest first. Empty when absent. */
export function seriesValues(charts: ChartsData | undefined, chartName: string, seriesName: string): number[] {
  const s = charts?.charts?.[chartName]?.series?.find((x) => x.name === seriesName)
  return (s?.points ?? []).map((p) => p.y ?? 0)
}
