import { z } from "zod"

import { loose } from "./core"

const total = loose({ count: z.number().nullish(), value: z.number().nullish() })

export const valueRow = loose({
  id: z.string(),
  item: z.string().nullish(),
  type: z.string().nullish(),
  status: z.string().nullish(),
  qty: z.number().nullish(),
  recommended_value: z.number().nullish(),
  counted: z.boolean().nullish(),
  counted_value: z.number().nullish(),
  value: z.number().nullish(),
})
export type ValueRow = z.infer<typeof valueRow>

export const valueCategory = loose({
  label: z.string().nullish(),
  definition: z.string().nullish(),
  recommended: total.nullish(),
  executed: total.nullish(),
  pending: total.nullish(),
  rejected: total.nullish(),
  proposals: z.array(valueRow).nullish(),
})
export type ValueCategory = z.infer<typeof valueCategory>

export const valueSchema = loose({
  categories: z.record(z.string(), valueCategory),
  totals: loose({ recommended: total.nullish(), executed: total.nullish() }).nullish(),
  basis: z.string().nullish(),
})
export type ValueData = z.infer<typeof valueSchema>

export const CATEGORY_ORDER = [
  "purchases_avoided",
  "working_capital_released",
  "duplicate_value_consolidated",
  "critical_stockouts_prevented",
]
