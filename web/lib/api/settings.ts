import { z } from "zod"

import { loose } from "@/lib/api/core"

const str = z.string()

/** GET /api/profile: the fictional customer (plants with storage locations, people, approver map, crews, assets). */
export const profileSchema = loose({
  customer: loose({
    name: str.nullish(),
    short: str.nullish(),
    business: str.nullish(),
    hq: str.nullish(),
    email_domain: str.nullish(),
  }).nullish(),
  plants: z
    .record(
      z.string(),
      loose({
        name: str,
        site: str.nullish(),
        city: str.nullish(),
        state: str.nullish(),
        street: str.nullish(),
        zip: str.nullish(),
        note: str.nullish(),
        slocs: z.record(z.string(), z.string()).nullish(),
      })
    )
    .nullish(),
  people: z
    .array(
      loose({
        id: str.nullish(),
        name: str,
        role: str.nullish(),
        title: str.nullish(),
        site: str.nullish(),
        plant: str.nullish(),
        email: str.nullish(),
      })
    )
    .nullish(),
  approvers: z.record(z.string(), z.string()).nullish(),
  crews: z.record(z.string(), z.array(z.string())).nullish(),
  assets: z
    .array(
      loose({
        tag: str,
        description: str.nullish(),
        unit: str.nullish(),
        site: str.nullish(),
        criticality: str.nullish(),
      })
    )
    .nullish(),
})
export type Profile = z.infer<typeof profileSchema>
export type ProfileAsset = NonNullable<Profile["assets"]>[number]

/** GET /api/connections: the orchestrator's own two-system view. */
export const connectionsSchema = loose({
  systems: z.array(
    loose({
      name: str,
      mode: str,
      base_url: str.nullish(),
      healthy: z.boolean().nullish(),
      latency_ms: z.number().nullish(),
      detail: str.nullish(),
    })
  ),
  execute_allowed_real: z.boolean().nullish(),
})
export type Connections = z.infer<typeof connectionsSchema>

/** GET /api/assistant/status. Never carries a key. */
export const assistantStatusSchema = loose({
  mode: str,
  llm_requested: z.boolean().nullish(),
  llm_configured: z.boolean().nullish(),
  writes: str.nullish(),
})
export type AssistantStatus = z.infer<typeof assistantStatusSchema>

/** "Pasadena Works / Main Stores" for a plant and storage location, falling back to the raw ids. */
export function placeLabel(profile: Profile | undefined, plant: string | null | undefined, sloc?: string | null) {
  if (!plant) return sloc ?? ""
  const p = profile?.plants?.[plant]
  if (!p) return sloc ? `${plant} / ${sloc}` : plant
  const loc = sloc ? p.slocs?.[sloc] : undefined
  return loc ? `${p.name} / ${loc}` : sloc ? `${p.name} / ${sloc}` : p.name
}

/** Plant name for a Maximo site id such as BEDFORD. */
export function plantOfSite(profile: Profile | undefined, site: string | null | undefined) {
  if (!site) return null
  const hit = Object.entries(profile?.plants ?? {}).find(([, p]) => p.site === site)
  return hit ? { plant: hit[0], name: hit[1].name } : null
}
