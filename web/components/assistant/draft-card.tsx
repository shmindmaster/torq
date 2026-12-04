"use client"

import * as React from "react"
import Link from "next/link"
import { useQueryClient } from "@tanstack/react-query"
import { toast } from "sonner"
import { ExternalLinkIcon } from "lucide-react"

import {
  Confirmation,
  ConfirmationAccepted,
  ConfirmationAction,
  ConfirmationActions,
  ConfirmationRejected,
  ConfirmationTitle,
} from "@/components/ai-elements/confirmation"
import { StatusBadge } from "@/components/shared/status-badge"
import { Button } from "@/components/ui/button"
import { useApp } from "@/components/shell/providers"
import { apiPost } from "@/lib/api/core"
import { assistantDraftSchema, type AssistantDraft } from "@/lib/api/assistant"
import { proposalHref } from "@/lib/links"

const INVALIDATE = ["/proposals", "/audit", "/overview", "/workspace", "/live", "/value"]

function draftTitle(d: AssistantDraft): string {
  if (d.kind === "scan") return "Draft: scan both systems for new proposals"
  const id = d.proposal_id ?? "a proposal"
  if (d.kind === "reject") return `Draft: reject ${id}${d.reason ? ` because ${d.reason}` : ""}`
  return `Draft: approve ${id}${d.comment ? ` with comment "${d.comment}"` : ""}`
}

/** A decision status carried in the submit result, when there is one. */
function resultStatus(result: unknown): string | null {
  if (result && typeof result === "object" && "status" in result) {
    const s = (result as { status: unknown }).status
    return typeof s === "string" ? s : null
  }
  return null
}

export function DraftCard({ draft, onChange }: { draft: AssistantDraft; onChange: (d: AssistantDraft) => void }) {
  const { actor } = useApp()
  const qc = useQueryClient()
  const [busy, setBusy] = React.useState<"submit" | "discard" | null>(null)
  const [error, setError] = React.useState<string | null>(null)

  const state: "approval-requested" | "output-available" | "output-denied" =
    draft.status === "submitted" ? "output-available" : draft.status === "discarded" ? "output-denied" : "approval-requested"
  const approval = draft.status === "draft" ? { id: draft.id } : { id: draft.id, approved: draft.status === "submitted" }

  async function act(kind: "submit" | "discard") {
    setBusy(kind)
    setError(null)
    try {
      const next = await apiPost(`/assistant/drafts/${draft.id}/${kind}`, { approver: actor }, assistantDraftSchema)
      onChange(next)
      if (kind === "submit") {
        toast.success(draft.proposal_id ? `Submitted for ${draft.proposal_id} as ${actor}` : `Submitted as ${actor}`)
        for (const prefix of INVALIDATE) {
          qc.invalidateQueries({
            predicate: (q) => typeof q.queryKey[1] === "string" && (q.queryKey[1] as string).startsWith(prefix),
          })
        }
      } else {
        toast.message("Draft discarded")
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "The draft could not be updated.")
    } finally {
      setBusy(null)
    }
  }

  const status = resultStatus(draft.result)

  return (
    <Confirmation approval={approval} state={state} className="bg-card">
      <ConfirmationTitle className="block text-sm font-medium">{draftTitle(draft)}</ConfirmationTitle>
      {draft.title && draft.title !== draftTitle(draft) ? (
        <div className="text-sm text-muted-foreground">{draft.title}</div>
      ) : null}
      {draft.recorded_text ? (
        <div className="flex flex-col gap-1">
          <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Will be recorded as</span>
          <span className="rounded-md border bg-muted/40 px-2 py-1.5 font-mono text-xs">{draft.recorded_text}</span>
        </div>
      ) : null}
      {draft.suggested_approver?.name ? (
        <div className="text-sm">
          <span className="text-muted-foreground">Policy expects </span>
          <span className="font-medium">{draft.suggested_approver.name}</span>
          {draft.suggested_approver.title ? <span className="text-muted-foreground">{` (${draft.suggested_approver.title})`}</span> : null}
        </div>
      ) : null}
      {(draft.notes ?? []).length > 0 ? (
        <ul className="flex flex-col gap-1 text-xs text-muted-foreground">
          {(draft.notes ?? []).map((n, i) => (
            <li key={i}>{n}</li>
          ))}
        </ul>
      ) : null}
      {error ?? draft.last_error ? (
        <div role="alert" className="text-sm text-red-700 dark:text-red-300">
          {error ?? draft.last_error}
        </div>
      ) : null}
      <ConfirmationAccepted>
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span>{`Submitted by ${draft.submitted_by ?? actor}.`}</span>
          {status ? <StatusBadge status={status} /> : null}
        </div>
      </ConfirmationAccepted>
      <ConfirmationRejected>
        <div className="text-sm text-muted-foreground">Discarded. Nothing was changed.</div>
      </ConfirmationRejected>
      <div className="flex flex-wrap items-center justify-between gap-2">
        {draft.proposal_id ? (
          <Button asChild variant="ghost" size="sm">
            <Link href={proposalHref(draft.proposal_id)}>
              <ExternalLinkIcon data-icon="inline-start" />
              Open proposal
            </Link>
          </Button>
        ) : (
          <span />
        )}
        <ConfirmationActions className="self-auto">
          <ConfirmationAction variant="outline" disabled={busy !== null} onClick={() => act("discard")}>
            Discard
          </ConfirmationAction>
          <ConfirmationAction disabled={busy !== null} onClick={() => act("submit")}>
            {busy === "submit" ? "Submitting..." : `Submit as ${actor}`}
          </ConfirmationAction>
        </ConfirmationActions>
      </div>
    </Confirmation>
  )
}
