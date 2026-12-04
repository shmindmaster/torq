"use client"

import * as React from "react"
import {
  ArrowDownIcon,
  CircleCheckIcon,
  CheckIcon,
  ChevronDownIcon,
  MessageSquareIcon,
  RefreshCwIcon,
  ShieldAlertIcon,
  XIcon,
} from "lucide-react"
import { toast } from "sonner"

import { ErrorPanel } from "@/components/shared/states"
import { CriticalityBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { Drawer, DrawerContent, DrawerDescription, DrawerFooter, DrawerHeader, DrawerTitle } from "@/components/ui/drawer"
import { Skeleton } from "@/components/ui/skeleton"
import { Textarea } from "@/components/ui/textarea"
import { personOf } from "@/components/workspace/parts"
import { useDecide } from "@/components/workspace/use-decide"
import { qs } from "@/lib/api/core"
import { useApiQuery } from "@/lib/api/hooks"
import { approverSchema, type ApproverCard } from "@/lib/api/personas"
import { fmtDate, fmtUsd, relTime } from "@/lib/fmt"
import { cn } from "@/lib/utils"

type Mode = "approve_with_comment" | "reject"
type Target = { card: ApproverCard; mode: Mode }

const COPY: Record<Mode, { title: string; hint: string; placeholder: string; action: string }> = {
  approve_with_comment: {
    title: "Approve with comment",
    hint: "Your comment is saved with the approval.",
    placeholder: "Add a comment",
    action: "Approve with comment",
  },
  reject: {
    title: "Reject",
    hint: "Say why. The reason is saved in the audit trail.",
    placeholder: "Reason for rejecting",
    action: "Reject",
  },
}

function headline(waiting: number, critical: number) {
  const noun = waiting === 1 ? "approval" : "approvals"
  return `${waiting} ${noun} waiting${critical ? `, ${critical} critical` : ""}`
}

function ApprovalCard({ card, onApprove, onOpen }: { card: ApproverCard; onApprove: (c: ApproverCard) => void; onOpen: (t: Target) => void }) {
  const asset = card.asset
  const rules = card.rules ?? []
  const evidence = card.evidence ?? []
  const days = asset?.days_to_due
  const urgent = days !== null && days !== undefined && days <= 3
  return (
    <article className="flex flex-col gap-4 rounded-2xl border bg-card p-4 shadow-xs">
      <div className="flex items-center gap-2">
        <CriticalityBadge value={card.criticality} />
        {card.critical ? <Badge variant="destructive">Critical</Badge> : null}
        <span className="min-w-0 truncate text-sm text-muted-foreground">{card.type_label ?? card.type}</span>
        <Mono className="ml-auto text-xs text-muted-foreground">{card.id}</Mono>
      </div>

      <div className="min-w-0">
        <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Value</div>
        <div className="text-4xl font-semibold tabular-nums tracking-tight">{fmtUsd(card.value)}</div>
        <div className="mt-1 break-words text-base font-medium">
          {card.qty} {card.uom ?? "units"} of {card.item}
        </div>
        {card.description ? <div className="break-words text-sm text-muted-foreground">{card.description}</div> : null}
      </div>

      {card.from || card.to ? (
        <div className="flex flex-col gap-1 rounded-xl bg-muted/50 px-3 py-2.5 text-sm">
          <div className="flex items-baseline gap-2">
            <span className="w-9 shrink-0 text-xs uppercase tracking-wide text-muted-foreground">From</span>
            <span className="min-w-0 break-words">{card.from ?? "n/a"}</span>
          </div>
          <ArrowDownIcon className="ml-3 size-3.5 text-muted-foreground" aria-hidden />
          <div className="flex items-baseline gap-2">
            <span className="w-9 shrink-0 text-xs uppercase tracking-wide text-muted-foreground">To</span>
            <span className="min-w-0 break-words">{card.to ?? "n/a"}</span>
          </div>
        </div>
      ) : null}

      {asset ? (
        <div className={cn("flex flex-col gap-0.5 rounded-xl border px-3 py-2.5 text-sm", urgent && "border-red-500/40 bg-red-500/5")}>
          <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Asset at risk</div>
          <div className="break-words font-medium">
            {asset.tag} {asset.description ? <span className="font-normal text-muted-foreground">{asset.description}</span> : null}
          </div>
          <div className="flex flex-wrap items-center gap-x-3 text-muted-foreground">
            {asset.wonum ? <Mono>{asset.wonum}</Mono> : null}
            {asset.due_date ? (
              <span className={cn(urgent && "font-semibold text-red-600 dark:text-red-400")}>
                due {fmtDate(asset.due_date)}
                {days !== null && days !== undefined ? `, in ${days} ${days === 1 ? "day" : "days"}` : ""}
              </span>
            ) : null}
          </div>
        </div>
      ) : null}

      {rules.length ? (
        <ul className="flex flex-col gap-1.5">
          {rules.map((r) => (
            <li key={r.code} className="flex items-start gap-2 text-sm">
              <ShieldAlertIcon className="mt-0.5 size-4 shrink-0 text-muted-foreground" aria-hidden />
              <span className="min-w-0 break-words">{r.text}</span>
            </li>
          ))}
        </ul>
      ) : null}

      {evidence.length ? (
        <Collapsible>
          <CollapsibleTrigger asChild>
            <Button variant="ghost" className="-ml-2 h-12 px-2 text-base data-[state=open]:[&_svg]:rotate-180">
              Evidence ({evidence.length})
              <ChevronDownIcon data-icon="inline-end" className="transition-transform" />
            </Button>
          </CollapsibleTrigger>
          <CollapsibleContent>
            <ul className="mt-1 flex list-disc flex-col gap-1.5 pl-5 text-sm text-muted-foreground">
              {evidence.map((e, i) => (
                <li key={i} className="break-words">
                  {e}
                </li>
              ))}
            </ul>
          </CollapsibleContent>
        </Collapsible>
      ) : null}

      <div className="flex flex-col gap-2">
        <Button size="lg" className="h-12 w-full text-base" onClick={() => onApprove(card)}>
          <CheckIcon data-icon="inline-start" />
          Approve
        </Button>
        <Button size="lg" variant="outline" className="h-12 w-full text-base" onClick={() => onOpen({ card, mode: "approve_with_comment" })}>
          <MessageSquareIcon data-icon="inline-start" />
          Approve with comment
        </Button>
        <Button size="lg" variant="destructive" className="h-12 w-full text-base" onClick={() => onOpen({ card, mode: "reject" })}>
          <XIcon data-icon="inline-start" />
          Reject
        </Button>
      </div>
    </article>
  )
}

export function ApprovalsView() {
  const person = personOf("approver")
  const q = useApiQuery(`/personas/approver${qs({ person })}`, approverSchema, { refetchInterval: 15_000 })
  const decide = useDecide()
  const [removed, setRemoved] = React.useState<ReadonlySet<string>>(new Set())
  const [target, setTarget] = React.useState<Target | null>(null)
  const [comment, setComment] = React.useState("")

  const visible = (q.data?.cards ?? []).filter((c) => !removed.has(c.id))
  const critical = visible.filter((c) => c.critical).length
  const total = visible.reduce((a, c) => a + c.value, 0)

  async function send(card: ApproverCard, decision: "approve" | Mode, text: string) {
    setRemoved((s) => new Set(s).add(card.id))
    setTarget(null)
    setComment("")
    try {
      const res = await decide.mutateAsync({ id: card.id, person, decision, comment: text })
      toast.success(decision === "reject" ? `Rejected ${card.item}` : `Approved ${card.item}`, { description: res.next_step ?? undefined })
    } catch (e) {
      setRemoved((s) => {
        const next = new Set(s)
        next.delete(card.id)
        return next
      })
      toast.error(e instanceof Error ? e.message : "The decision could not be saved")
    }
  }

  return (
    <main className="flex min-h-dvh flex-col overflow-x-hidden">
      <header className="sticky top-0 z-10 border-b bg-background/95 px-4 pb-3 pt-[calc(env(safe-area-inset-top)+1rem)] backdrop-blur supports-backdrop-filter:bg-background/80">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
              {q.data?.person?.name ?? person}
              {q.data?.person?.title ? `, ${q.data.person.title}` : ""}
            </div>
            <h1 className="mt-0.5 text-xl font-semibold tracking-tight">{q.data ? headline(visible.length, critical) : "Approvals"}</h1>
            {q.data ? <div className="mt-0.5 text-sm text-muted-foreground">{fmtUsd(total)} waiting for your decision</div> : null}
          </div>
          <Button variant="outline" size="icon-lg" className="size-12 shrink-0" onClick={() => void q.refetch()} aria-label="Refresh the queue" disabled={q.isFetching}>
            <RefreshCwIcon className={cn(q.isFetching && "animate-spin")} />
          </Button>
        </div>
        {q.dataUpdatedAt ? <div className="mt-1 text-xs text-muted-foreground">Updated {relTime(new Date(q.dataUpdatedAt).toISOString()) || "just now"}</div> : null}
      </header>

      <div className="flex flex-1 flex-col gap-4 px-4 pb-[calc(env(safe-area-inset-bottom)+1rem)] pt-4">
        {q.isPending ? (
          <div className="flex flex-col gap-4" aria-busy="true" aria-label="Loading">
            <Skeleton className="h-96 w-full rounded-2xl" />
            <Skeleton className="h-96 w-full rounded-2xl" />
          </div>
        ) : q.isError ? (
          <ErrorPanel error={q.error} onRetry={() => void q.refetch()} />
        ) : visible.length === 0 ? (
          <div className="flex flex-1 flex-col items-center justify-center gap-3 py-16 text-center">
            <CircleCheckIcon className="size-14 text-emerald-600 dark:text-emerald-400" aria-hidden />
            <div className="text-xl font-semibold">Your queue is clear</div>
            <p className="max-w-xs text-sm text-muted-foreground">Nothing is waiting for your decision. New proposals appear here as the agent raises them.</p>
          </div>
        ) : (
          visible.map((c) => <ApprovalCard key={c.id} card={c} onApprove={(card) => void send(card, "approve", "")} onOpen={(t) => setTarget(t)} />)
        )}
      </div>

      <Drawer
        open={target !== null}
        onOpenChange={(o) => {
          if (!o) {
            setTarget(null)
            setComment("")
          }
        }}
      >
        <DrawerContent className="pb-[env(safe-area-inset-bottom)]">
          {target ? (
            <form
              onSubmit={(e) => {
                e.preventDefault()
                if (comment.trim()) void send(target.card, target.mode, comment.trim())
              }}
            >
              <DrawerHeader className="text-left">
                <DrawerTitle>
                  {COPY[target.mode].title}: {target.card.item}
                </DrawerTitle>
                <DrawerDescription>
                  {COPY[target.mode].hint} {fmtUsd(target.card.value)}
                  {target.card.asset?.tag ? `, asset ${target.card.asset.tag}` : ""}.
                </DrawerDescription>
              </DrawerHeader>
              <div className="px-4">
                <Textarea
                  value={comment}
                  onChange={(e) => setComment(e.target.value)}
                  placeholder={COPY[target.mode].placeholder}
                  aria-label="Comment"
                  className="min-h-28 text-base"
                  required
                />
              </div>
              <DrawerFooter>
                <Button type="submit" size="lg" variant={target.mode === "reject" ? "destructive" : "default"} className="h-12 w-full text-base" disabled={!comment.trim()}>
                  {COPY[target.mode].action}
                </Button>
                <Button type="button" size="lg" variant="outline" className="h-12 w-full text-base" onClick={() => setTarget(null)}>
                  Cancel
                </Button>
              </DrawerFooter>
            </form>
          ) : null}
        </DrawerContent>
      </Drawer>
    </main>
  )
}
