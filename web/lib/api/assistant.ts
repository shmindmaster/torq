import { z } from "zod"

import { loose } from "@/lib/api/core"

/** A table or fact cell: plain text, a number, or an object with presentation hints. */
export const assistantCellSchema = z.union([
  z.string(),
  z.number(),
  z.boolean(),
  z.null(),
  loose({
    text: z.union([z.string(), z.number()]).nullish(),
    href: z.string().nullish(),
    mono: z.boolean().nullish(),
    system: z.string().nullish(),
    chip: z.string().nullish(),
  }),
])
export type AssistantCell = z.infer<typeof assistantCellSchema>

export const assistantBlockSchema = loose({
  type: z.string(),
  title: z.string().nullish(),
  subtitle: z.union([z.string(), z.number()]).nullish(),
  text: z.string().nullish(),
  chips: z.array(loose({ text: z.string(), tone: z.string().nullish() })).nullish(),
  facts: z.array(z.array(assistantCellSchema)).nullish(),
  sections: z.array(loose({ title: z.string().nullish(), lines: z.array(z.string()).nullish() })).nullish(),
  columns: z.array(z.string()).nullish(),
  rows: z.array(z.array(assistantCellSchema)).nullish(),
  items: z.array(z.string()).nullish(),
})
export type AssistantBlock = z.infer<typeof assistantBlockSchema>

export const assistantDraftSchema = loose({
  id: z.string(),
  kind: z.string(),
  status: z.string(),
  proposal_id: z.string().nullish(),
  item: z.string().nullish(),
  title: z.string().nullish(),
  comment: z.string().nullish(),
  reason: z.string().nullish(),
  recorded_text: z.string().nullish(),
  suggested_approver: loose({ name: z.string().nullish(), title: z.string().nullish() }).nullish(),
  notes: z.array(z.string()).nullish(),
  created_at: z.string().nullish(),
  submitted_by: z.string().nullish(),
  last_error: z.string().nullish(),
  result: z.unknown().nullish(),
})
export type AssistantDraft = z.infer<typeof assistantDraftSchema>

export const assistantCitationSchema = loose({
  kind: z.string(),
  id: z.string().nullish(),
  label: z.string().nullish(),
  href: z.string().nullish(),
  system: z.string().nullish(),
})
export type AssistantCitation = z.infer<typeof assistantCitationSchema>

export const assistantToolCallSchema = loose({
  name: z.string(),
  args: z.record(z.string(), z.unknown()).nullish(),
  ok: z.boolean().nullish(),
  error: z.string().nullish(),
})
export type AssistantToolCall = z.infer<typeof assistantToolCallSchema>

export const assistantAnswerSchema = loose({
  question: z.string().nullish(),
  intent: z.string().nullish(),
  mode: z.string().nullish(),
  title: z.string().nullish(),
  error: z.string().nullish(),
  text: z.string().nullish(),
  plan: loose({ intent: z.string().nullish(), args: z.record(z.string(), z.unknown()).nullish() }).nullish(),
  tools: z.array(assistantToolCallSchema).nullish(),
  blocks: z.array(assistantBlockSchema).nullish(),
  citations: z.array(assistantCitationSchema).nullish(),
  drafts: z.array(assistantDraftSchema).nullish(),
  suggestions: z.array(z.string()).nullish(),
  context: z.record(z.string(), z.unknown()).nullish(),
})
export type AssistantAnswer = z.infer<typeof assistantAnswerSchema>

export const assistantSuggestionsSchema = loose({ suggestions: z.array(z.string()).nullish() })

export const assistantStatusSchema = loose({
  mode: z.string().nullish(),
  llm_requested: z.boolean().nullish(),
  llm_configured: z.boolean().nullish(),
  writes: z.string().nullish(),
})

export type AssistantContext = { proposal?: string; item?: string }

/** Context for a question, inferred from the page the person is looking at. */
export function contextFromPath(pathname: string): AssistantContext {
  const prop = pathname.match(/^\/(?:proposals|live)\/([\w-]+)/)
  if (prop) return { proposal: prop[1] }
  const item = pathname.match(/^\/records\/inventory\/([^/]+)/)
  if (item) {
    try {
      return { item: decodeURIComponent(item[1]) }
    } catch {
      return { item: item[1] }
    }
  }
  return {}
}
