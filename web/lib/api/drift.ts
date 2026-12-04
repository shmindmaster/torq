import { z } from "zod"

import { loose } from "./core"

// ---------------------------------------------------------------- GET /api/drift

export const driftRow = loose({
  itemnum: z.string(),
  description: z.string().nullish(),
  site: z.string().nullish(),
  storeroom: z.string().nullish(),
  plant: z.string().nullish(),
  sloc: z.string().nullish(),
  maximo: loose({ curbal: z.number(), in_transit: z.number(), total: z.number() }),
  sap_qty: z.number().nullable(),
  difference: z.number().nullable(),
  drift: z.boolean(),
  open_proposal: loose({ id: z.string(), status: z.string() }).nullable(),
  evidence: loose({
    proposals: z.array(loose({ id: z.string(), type: z.string(), status: z.string(), finished_at: z.string().nullable() })),
    audit: z.array(
      loose({
        ts: z.string(),
        event: z.string(),
        actor: z.string().nullish(),
        proposal: z.string().nullish(),
        run: z.string().nullish(),
      })
    ),
    omitted: z.number(),
  }),
})
export type DriftRow = z.infer<typeof driftRow>

export const driftResponse = loose({
  as_of: z.string().nullish(),
  tolerance: z.number(),
  rows: z.array(driftRow),
  summary: loose({ compared: z.number(), in_agreement: z.number(), drift: z.number(), sap_absent: z.number() }),
})
export type DriftResponse = z.infer<typeof driftResponse>
