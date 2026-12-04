"use client"

import * as React from "react"
import Link from "next/link"
import { CheckIcon, ChevronDownIcon, MessageSquareIcon, XIcon } from "lucide-react"
import { toast } from "sonner"

import { RecLink } from "@/components/records/record-view"
import { EmptyPanel, Query } from "@/components/shared/states"
import { CriticalityBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle } from "@/components/ui/dialog"
import { Textarea } from "@/components/ui/textarea"
import { PersonaPage, personOf, Stat, StatGrid } from "@/components/workspace/parts"
import { useDecide } from "@/components/workspace/use-decide"
import { qs } from "@/lib/api/core"
import { useApiQuery } from "@/lib/api/hooks"
import { approverSchema, type ApproverCard } from "@/lib/api/personas"
import { fmtDate, fmtUsd, relTime } from "@/lib/fmt"
import { cn } from "@/lib/utils"

type Mode = "approve_with_comment" | "reject"

const MODE_COPY: Record<Mode, { title: string; hint: string; action: string }> = {
  approve_with_comment: {
    title: "Approve with comment",
    hint: "The comment is recorded with your decision in the audit trail.",
    action: "Approve with comment",
  },
  reject: {
    title: "Reject",
    hint: "A rejection needs a reason. It is recorded in the audit trail and the proposal closes.",
    action: "Reject",
  },
}

function DecisionBar({ card }: { card: ApproverCard }) {
  const decide = useDecide()
  const person = personOf("approver")
  const [mode, setMode] = React.useState<Mode | null>(null)
  const [comment, setComment] = React.useState("")
  const busy = decide.isPending

  async function send(decision: "approve" | Mode, text: string) {
    try {
      const res = await decide.mutateAsync({ id: card.id, person, decision, comment: text })
      toast.success(decision === "reject" ? `Rejected ${card.item}` : `Approved ${card.item}`, { description: res.next_step ?? undefined })
      setMode(null)
      setComment("")
    } catch (e) {
      toast.error(e instanceof Error ? e.message : "The decision could not be saved")
    }
  }

  return (
    <>
      <div className="flex flex-wrap items-center gap-2 lg:justify-end">
        <Button onClick={() => void send("approve", "")} disabled={busy}>
          <CheckIcon data-icon="inline-start" />
          Approve
        </Button>
        <Button variant="outline" onClick={() => setMode("approve_with_comment")} disabled={busy}>
          <MessageSquareIcon data-icon="inline-start" />
          Approve with comment
        </Button>
        <Button variant="destructive" onClick={() => setMode("reject")} disabled={busy}>
          <XIcon data-icon="inline-start" />
          Reject
        </Button>
      </div>
      <Dialog open={mode !== null} onOpenChange={(o) => (o ? undefined : setMode(null))}>
        <DialogContent>
          {mode ? (
            <form
              className="grid gap-4"
              onSubmit={(e) => {
                e.preventDefault()
                if (comment.trim()) void send(mode, comment.trim())
              }}
            >
              <DialogHeader>
                <DialogTitle>
                  {MODE_COPY[mode].title}: {card.item}
                </DialogTitle>
                <DialogDescription>{MODE_COPY[mode].hint}</DialogDescription>
              </DialogHeader>
              <Textarea
                value={comment}
                onChange={(e) => setComment(e.target.value)}
                placeholder={mode === "reject" ? "Reason for rejecting" : "Comment"}
                aria-label="Comment"
                autoFocus
                required
              />
              <DialogFooter>
                <Button type="button" variant="outline" onClick={() => setMode(null)}>
                  Cancel
                </Button>
                <Button type="submit" variant={mode === "reject" ? "destructive" : "default"} disabled={busy || !comment.trim()}>
                  {MODE_COPY[mode].action}
                </Button>
              </DialogFooter>
            </form>
          ) : null}
        </DialogContent>
      </Dialog>
    </>
  )
}

function ApprovalRow({ card }: { card: ApproverCard }) {
  const asset = card.asset
  const rules = card.rules ?? []
  const evidence = card.evidence ?? []
  const urgent = asset?.days_to_due !== null && asset?.days_to_due !== undefined && asset.days_to_due <= 3
  return (
    <article className="grid gap-4 p-4 lg:grid-cols-[minmax(0,1fr)_auto]">
      <div className="flex min-w-0 flex-col gap-2.5">
        <div className="flex flex-wrap items-center gap-2">
          <RecLink href={`/proposals/${card.id}`} className="text-base font-semibold">
            {card.item}
          </RecLink>
          <CriticalityBadge value={card.criticality} />
          {card.critical ? <Badge variant="destructive">Critical</Badge> : null}
          {card.escalated ? <Badge variant="outline">Escalated to you</Badge> : null}
          <span className="text-sm text-muted-foreground">{card.type_label ?? card.type}</span>
          <Mono className="text-muted-foreground">{card.id}</Mono>
          {card.created_at ? <span className="text-xs text-muted-foreground">{relTime(card.created_at)}</span> : null}
        </div>
        <div className="text-sm">
          {card.description || card.summary || "n/a"}
          <span className="text-muted-foreground">
            , {card.qty} {card.uom ?? "units"}
          </span>
        </div>
        <div className="text-sm text-muted-foreground">
          {card.from ?? "n/a"} <span aria-hidden>to</span> {card.to ?? "n/a"}
        </div>
        {asset ? (
          <div className="flex flex-wrap items-center gap-x-3 gap-y-1 rounded-md border bg-muted/40 px-3 py-2 text-sm">
            <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Asset at risk</span>
            {asset.tag ? <RecLink href={`/records/assets/${encodeURIComponent(asset.tag)}`}>{asset.tag}</RecLink> : null}
            {asset.description ? <span>{asset.description}</span> : null}
            {asset.wonum ? <RecLink href={`/records/work-orders/${encodeURIComponent(asset.wonum)}`}>{asset.wonum}</RecLink> : null}
            {asset.due_date ? (
              <span className={cn(urgent && "font-medium text-red-600 dark:text-red-400")}>
                due {fmtDate(asset.due_date)}
                {asset.days_to_due !== null && asset.days_to_due !== undefined ? `, in ${asset.days_to_due} d` : ""}
              </span>
            ) : null}
          </div>
        ) : null}
        {rules.length ? (
          <ul className="flex flex-col gap-1">
            {rules.map((r) => (
              <li key={r.code} className="flex items-start gap-2 text-sm">
                <Badge variant="outline" className="mt-0.5 font-mono">
                  {r.code}
                </Badge>
                <span>{r.text}</span>
              </li>
            ))}
          </ul>
        ) : null}
        {evidence.length ? (
          <Collapsible>
            <CollapsibleTrigger asChild>
              <Button variant="ghost" size="sm" className="-ml-2 data-[state=open]:[&_svg]:rotate-180">
                Evidence ({evidence.length})
                <ChevronDownIcon data-icon="inline-end" className="transition-transform" />
              </Button>
            </CollapsibleTrigger>
            <CollapsibleContent>
              <ul className="mt-1 flex list-disc flex-col gap-1 pl-5 text-sm text-muted-foreground">
                {evidence.map((e, i) => (
                  <li key={i}>{e}</li>
                ))}
              </ul>
            </CollapsibleContent>
          </Collapsible>
        ) : null}
      </div>
      <div className="flex flex-col gap-3 lg:items-end">
        <div className="text-3xl font-semibold tabular-nums">{fmtUsd(card.value)}</div>
        <DecisionBar card={card} />
      </div>
    </article>
  )
}

export function ApproverView() {
  const q = useApiQuery(`/personas/approver${qs({ person: personOf("approver") })}`, approverSchema, { refetchInterval: 10_000 })
  return (
    <PersonaPage
      id="approver"
      title="Approver workspace"
      description="Proposals that wait for your decision, with the asset at risk, the policy rule that needs a human and the evidence."
      actions={
        <Button asChild variant="outline" size="sm">
          <Link href="/m/approvals">Open phone view</Link>
        </Button>
      }
    >
      <Query q={q}>
        {(d) => (
          <>
            <StatGrid>
              <Stat label="Waiting" value={d.summary.waiting} hint={d.summary.headline} />
              <Stat label="Critical" value={d.summary.critical} tone={d.summary.critical > 0 ? "danger" : undefined} hint="Criticality A assets" />
              <Stat label="Value waiting" value={fmtUsd(d.summary.value)} hint="Sum of all queued proposals" />
              <Stat label="As of" value={d.as_of ? fmtDate(d.as_of) : "n/a"} hint="Queue date of the console" />
            </StatGrid>
            {d.cards.length ? (
              <div className="divide-y rounded-lg border bg-card">
                {d.cards.map((c) => (
                  <ApprovalRow key={c.id} card={c} />
                ))}
              </div>
            ) : (
              <EmptyPanel title="Your queue is clear" hint="No proposal is waiting for your decision." icon={<CheckIcon className="size-6" />} />
            )}
          </>
        )}
      </Query>
    </PersonaPage>
  )
}
