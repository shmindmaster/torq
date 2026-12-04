"use client"

import type { z } from "zod"

import { useApiMutation } from "@/lib/api/hooks"
import { decideResultSchema, type DecideBody } from "@/lib/api/personas"

export type DecideResult = z.infer<typeof decideResultSchema>

/** POST /api/personas/approver/{id}/decide. Refreshes every persona queue and the proposals after a decision. */
export function useDecide() {
  return useApiMutation<DecideBody, DecideResult>(
    (b) => `/personas/approver/${encodeURIComponent(b.id)}/decide`,
    decideResultSchema,
    ["/personas", "/proposals", "/overview"]
  )
}
