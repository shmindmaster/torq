"use client"

import * as React from "react"
import Link from "next/link"

import { Tool, ToolContent, ToolHeader, ToolInput, ToolOutput } from "@/components/ai-elements/tool"
import { Sources, SourcesContent, SourcesTrigger } from "@/components/ai-elements/sources"
import { Suggestion } from "@/components/ai-elements/suggestion"
import { SystemBadge } from "@/components/shared/system-badge"
import { Badge } from "@/components/ui/badge"
import { BookIcon, ChevronDownIcon } from "lucide-react"
import type { AssistantAnswer, AssistantCitation, AssistantDraft } from "@/lib/api/assistant"
import { toAppHref } from "@/lib/links"
import { titleCase } from "@/lib/fmt"
import { BlockView } from "@/components/assistant/blocks"
import { DraftCard } from "@/components/assistant/draft-card"

const ERROR_LABEL: Record<string, string> = {
  not_found: "Not found",
  ambiguous: "Needs a choice",
  draft_error: "Draft failed",
  unavailable: "System unavailable",
}

function uniqueCitations(list: AssistantCitation[]): AssistantCitation[] {
  const seen = new Set<string>()
  const out: AssistantCitation[] = []
  for (const c of list) {
    const key = `${c.kind}:${c.id ?? c.label ?? ""}`
    if (seen.has(key)) continue
    seen.add(key)
    out.push(c)
  }
  return out
}

function CitationRow({ c }: { c: AssistantCitation }) {
  const system = c.kind === "sap_doc" ? "SAP" : c.kind === "maximo_doc" ? "MAXIMO" : null
  const label = c.label ?? c.id ?? c.kind
  const inner = (
    <>
      <BookIcon className="size-3.5 shrink-0" />
      {system ? <SystemBadge system={system} /> : <span className="rounded border px-1.5 py-px text-[11px] text-muted-foreground">{titleCase(c.kind)}</span>}
      <span className="min-w-0 truncate font-medium">{label}</span>
    </>
  )
  if (!c.href) return <div className="flex items-center gap-2">{inner}</div>
  const target = toAppHref(c.href)
  if (/^https?:\/\//.test(target)) {
    return (
      <a href={target} target="_blank" rel="noreferrer" className="flex items-center gap-2 hover:underline">
        {inner}
      </a>
    )
  }
  return (
    <Link href={target} className="flex items-center gap-2 hover:underline">
      {inner}
    </Link>
  )
}

export function AnswerView({
  answer,
  showFollowUps,
  onDraftChange,
  onAsk,
}: {
  answer: AssistantAnswer
  showFollowUps: boolean
  onDraftChange: (draft: AssistantDraft) => void
  onAsk: (question: string) => void
}) {
  const blocks = answer.blocks ?? []
  const tools = answer.tools ?? []
  const drafts = answer.drafts ?? []
  const citations = uniqueCitations(answer.citations ?? [])
  const followUps = (answer.suggestions ?? []).slice(0, 4)

  return (
    <div className="flex min-w-0 flex-col gap-3">
      {answer.title || answer.error ? (
        <div className="flex flex-wrap items-center gap-2">
          {answer.title ? <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{answer.title}</span> : null}
          {answer.error ? <Badge variant="outline">{ERROR_LABEL[answer.error] ?? titleCase(answer.error)}</Badge> : null}
        </div>
      ) : null}
      {answer.text ? <p className="text-sm leading-relaxed">{answer.text}</p> : null}

      {blocks.map((b, i) => (
        <BlockView key={i} block={b} />
      ))}

      {drafts.map((d) => (
        <DraftCard key={d.id} draft={d} onChange={onDraftChange} />
      ))}

      {tools.length > 0 ? (
        <div className="flex flex-col gap-1.5">
          <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
            {tools.length === 1 ? "1 tool call" : `${tools.length} tool calls`}
            {answer.mode ? ` (${answer.mode === "llm" ? "model-assisted" : "rule-based"})` : ""}
          </div>
          <div>
            {tools.map((t, i) => {
              const failed = t.ok === false
              return (
                <Tool key={`${t.name}-${i}`} className="mb-1.5">
                  <ToolHeader type="dynamic-tool" toolName={t.name} state={failed ? "output-error" : "output-available"} />
                  <ToolContent>
                    <ToolInput input={t.args ?? {}} />
                    <ToolOutput output={failed ? undefined : { ok: true }} errorText={failed ? (t.error ?? "The tool reported an error.") : undefined} />
                  </ToolContent>
                </Tool>
              )
            })}
          </div>
        </div>
      ) : null}

      {citations.length > 0 ? (
        <Sources className="mb-0">
          <SourcesTrigger count={citations.length}>
            <p className="font-medium">{citations.length === 1 ? "1 source" : `${citations.length} sources`}</p>
            <ChevronDownIcon className="size-4" />
          </SourcesTrigger>
          <SourcesContent className="w-full">
            {citations.map((c, i) => (
              <CitationRow key={`${c.kind}-${c.id ?? i}`} c={c} />
            ))}
          </SourcesContent>
        </Sources>
      ) : null}

      {showFollowUps && followUps.length > 0 ? (
        <div className="flex flex-wrap gap-2">
          {followUps.map((s) => (
            <Suggestion key={s} suggestion={s} onClick={onAsk} className="h-auto whitespace-normal px-3 py-1 text-left text-xs" />
          ))}
        </div>
      ) : null}
    </div>
  )
}
