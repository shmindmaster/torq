"use client"

import { ArrowRightIcon } from "lucide-react"

import { Abbr } from "@/components/shared/abbr"
import { PROPOSAL_TYPES } from "@/lib/domain"
import { cn } from "@/lib/utils"
import {
  POLICY_LABEL,
  movementFor,
  placeText,
  policyRoute,
  type PolicyRoute,
  type Proposal,
} from "@/lib/api/proposals"

const POLICY_TONE: Record<PolicyRoute, string> = {
  auto: "bg-blue-500/10 text-blue-700 border-blue-500/25 dark:text-blue-300",
  mandatory: "bg-amber-500/10 text-amber-700 border-amber-500/30 dark:text-amber-300",
  default: "bg-muted text-muted-foreground border-border",
  informational: "bg-muted text-muted-foreground border-border",
}

export function PolicyBadge({ proposal, className }: { proposal: Proposal; className?: string }) {
  const r = policyRoute(proposal)
  return (
    <span className={cn("inline-flex items-center whitespace-nowrap rounded-md border px-2 py-0.5 text-xs font-medium", POLICY_TONE[r], className)}>
      {POLICY_LABEL[r]}
    </span>
  )
}

/** Proposal type with its SAP movement, each abbreviation explained on hover. */
export function TypeCell({ proposal }: { proposal: Proposal }) {
  const label = PROPOSAL_TYPES[proposal.type]?.label ?? proposal.type
  const movement = movementFor(proposal)
  return (
    <div className="flex flex-col leading-tight">
      <span className="whitespace-nowrap">{label}</span>
      {movement ? (
        <span className="text-xs text-muted-foreground">
          <Abbr term={movement} />
          {proposal.type === "transfer" && proposal.scope === "cross_plant" ? <span> cross-plant</span> : null}
        </span>
      ) : null}
    </div>
  )
}

/** Compact origin to destination, for example 1710/171A to 1720/172A. */
export function PlaceStrip({ proposal }: { proposal: Proposal }) {
  const from = placeText(proposal.from)
  const to = placeText(proposal.to)
  if (!from && !to) return <span className="text-muted-foreground">n/a</span>
  return (
    <span className="inline-flex items-center gap-1.5 whitespace-nowrap font-mono text-[0.8125rem] tabular-nums">
      {from ? <span>{from}</span> : null}
      {from && to ? <ArrowRightIcon className="size-3 text-muted-foreground" /> : null}
      {to ? <span>{to}</span> : null}
    </span>
  )
}

const LEVEL_BAR: Record<string, string> = {
  high: "bg-red-500",
  medium: "bg-amber-500",
  low: "bg-emerald-500",
}

/** Risk score with a thin meter. `max` scales the bar to the highest score in view. */
export function RiskMeter({ score, level, max = 20, className }: { score?: number | null; level?: string | null; max?: number; className?: string }) {
  if (score === null || score === undefined) return <span className="text-muted-foreground">n/a</span>
  const pct = Math.max(4, Math.min(100, (score / Math.max(max, 1)) * 100))
  return (
    <div className={cn("flex min-w-24 flex-col gap-1", className)} title={`Risk ${score.toFixed(1)} (${level ?? "n/a"})`}>
      <div className="flex items-baseline justify-between gap-2">
        <span className="font-mono text-[0.8125rem] tabular-nums">{score.toFixed(1)}</span>
        <span className="text-xs capitalize text-muted-foreground">{level ?? ""}</span>
      </div>
      <div className="h-1 w-full overflow-hidden rounded-full bg-muted">
        <div className={cn("h-full rounded-full", LEVEL_BAR[level ?? ""] ?? "bg-primary")} style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}
