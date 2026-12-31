"use client"

import * as React from "react"
import {
  ArrowRightCircleIcon,
  BotIcon,
  CheckCircle2Icon,
  CircleAlertIcon,
  ClipboardCheckIcon,
  ClockIcon,
  PackageIcon,
  RotateCcwIcon,
  ShoppingCartIcon,
  UserIcon,
  WrenchIcon,
  XCircleIcon,
} from "lucide-react"

import { Panel } from "@/components/overview/panel"
import { DocNumber, SystemBadge } from "@/components/shared/system-badge"
import { fmtDateTime } from "@/lib/fmt"
import { cn } from "@/lib/utils"
import type { JobStep, JobViewData } from "@/lib/api/proposals"

type OwnerType = JobStep["owner_type"]
type StepState = JobStep["state"]

const OWNER_STYLE: Record<OwnerType, { badge: string; icon: React.ComponentType<{ className?: string }> }> = {
  torq_agent: {
    badge: "border-violet-500/30 bg-violet-500/10 text-violet-800 dark:text-violet-300",
    icon: BotIcon,
  },
  planner: {
    badge: "border-blue-500/30 bg-blue-500/10 text-blue-800 dark:text-blue-300",
    icon: ClipboardCheckIcon,
  },
  storeroom: {
    badge: "border-amber-500/35 bg-amber-500/10 text-amber-800 dark:text-amber-300",
    icon: PackageIcon,
  },
  purchasing: {
    badge: "border-teal-500/35 bg-teal-500/10 text-teal-800 dark:text-teal-300",
    icon: ShoppingCartIcon,
  },
  technician: {
    badge: "border-slate-500/35 bg-slate-500/10 text-slate-800 dark:text-slate-300",
    icon: WrenchIcon,
  },
}

const STATE_STYLE: Record<StepState, { badge: string; row: string; icon: React.ComponentType<{ className?: string }> }> = {
  done: {
    badge: "border-emerald-500/30 bg-emerald-500/10 text-emerald-800 dark:text-emerald-300",
    row: "border-border bg-card",
    icon: CheckCircle2Icon,
  },
  now: {
    badge: "border-blue-500/40 bg-blue-500/15 text-blue-800 dark:text-blue-200 font-semibold",
    row: "border-blue-500/50 border-l-4 border-l-blue-600 bg-blue-500/5 dark:border-l-blue-400",
    icon: ArrowRightCircleIcon,
  },
  waiting: {
    badge: "border-border bg-muted text-muted-foreground",
    row: "border-border bg-muted/20",
    icon: ClockIcon,
  },
  failed: {
    badge: "border-red-500/35 bg-red-500/10 text-red-800 dark:text-red-300 font-semibold",
    row: "border-red-500/40 border-l-4 border-l-red-600 bg-red-500/5 dark:border-l-red-400",
    icon: XCircleIcon,
  },
  undone: {
    badge: "border-amber-500/40 bg-amber-500/10 text-amber-800 dark:text-amber-300",
    row: "border-amber-500/35 border-dashed bg-amber-500/5",
    icon: RotateCcwIcon,
  },
  left_open: {
    badge: "border-orange-500/45 bg-orange-500/10 text-orange-800 dark:text-orange-300 font-semibold",
    row: "border-orange-500/45 border-l-4 border-l-orange-600 bg-orange-500/5 dark:border-l-orange-400",
    icon: CircleAlertIcon,
  },
}

function OwnerChip({ type, label }: { type: OwnerType; label: string }) {
  const { badge, icon: Icon } = OWNER_STYLE[type]
  return (
    <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-2 py-0.5 text-xs font-medium", badge)}>
      <Icon className="size-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
    </span>
  )
}

function StateChip({ state, label }: { state: StepState; label: string }) {
  const { badge, icon: Icon } = STATE_STYLE[state]
  return (
    <span className={cn("inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-2 py-0.5 text-xs font-medium", badge)}>
      <Icon className="size-3.5 shrink-0" aria-hidden="true" />
      <span>{label}</span>
    </span>
  )
}

const OWNER_ORDER: OwnerType[] = ["torq_agent", "planner", "storeroom", "purchasing", "technician"]

/** Per-proposal job view: whose turn it is now, and every real step with owner type, state, and recorded audit time/person. */
export function JobView({ job }: { job: JobViewData }) {
  const [ownerFilter, setOwnerFilter] = React.useState<"all" | OwnerType>("all")

  const ownerCounts = React.useMemo(() => {
    const map = new Map<OwnerType, { label: string; count: number }>()
    for (const s of job.steps) {
      const prev = map.get(s.owner_type)
      map.set(s.owner_type, { label: s.owner_label, count: (prev?.count ?? 0) + 1 })
    }
    return OWNER_ORDER.filter((k) => map.has(k)).map((k) => ({ type: k, ...map.get(k)! }))
  }, [job.steps])

  const visibleSteps = ownerFilter === "all" ? job.steps : job.steps.filter((s) => s.owner_type === ownerFilter)

  const summaryBits = [
    `${job.counts.done} done`,
    job.counts.now ? `${job.counts.now} now` : null,
    job.counts.waiting ? `${job.counts.waiting} waiting` : null,
    job.counts.failed ? `${job.counts.failed} failed` : null,
    job.counts.undone ? `${job.counts.undone} undone` : null,
    job.counts.left_open ? `${job.counts.left_open} left open` : null,
  ].filter(Boolean)

  return (
    <Panel
      title="Job steps and ownership"
      description="Derived on the server from stored execution steps and the audit trail."
      count={`${job.counts.done} of ${job.counts.total} done`}
    >
      <div className="flex flex-col gap-4 p-4">
        <div
          data-testid="job-turn-banner"
          className={cn(
            "flex flex-col gap-2 rounded-lg border px-3.5 py-3 text-sm sm:flex-row sm:flex-wrap sm:items-center sm:gap-x-3",
            job.turn.recorded_in_torq === false
              ? "border-dashed border-slate-500/45 bg-muted/40"
              : job.counts.failed > 0 || (job.counts.left_open ?? 0) > 0
                ? "border-red-500/40 bg-red-500/5"
                : job.turn.owner_type
                  ? "border-blue-500/40 bg-blue-500/5"
                  : "border-border bg-muted/30"
          )}
        >
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Current turn</span>
            {job.turn.owner_type && job.turn.owner_label ? (
              <OwnerChip type={job.turn.owner_type} label={job.turn.owner_label} />
            ) : null}
          </div>
          <p className="min-w-0 flex-1 font-medium leading-snug text-foreground">{job.turn.line}</p>
          {job.turn.recorded_in_torq === false ? (
            <span className="w-fit rounded-md border border-dashed border-foreground/30 px-2 py-0.5 text-xs font-medium text-muted-foreground">
              Not recorded in Torq
            </span>
          ) : null}
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2">
          <div role="group" aria-label="Filter steps by owner" className="flex flex-wrap items-center gap-1.5">
            <button
              type="button"
              aria-pressed={ownerFilter === "all"}
              onClick={() => setOwnerFilter("all")}
              className={cn(
                "inline-flex min-h-8 items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                ownerFilter === "all" ? "border-foreground bg-foreground text-background" : "border-border bg-background text-foreground hover:bg-muted"
              )}
            >
              All ({job.steps.length})
            </button>
            {ownerCounts.map((o) => {
              const Icon = OWNER_STYLE[o.type].icon
              const active = ownerFilter === o.type
              return (
                <button
                  key={o.type}
                  type="button"
                  aria-pressed={active}
                  onClick={() => setOwnerFilter(o.type)}
                  className={cn(
                    "inline-flex min-h-8 items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium transition-colors focus-visible:outline-2 focus-visible:outline-offset-2 focus-visible:outline-ring",
                    active ? "border-foreground bg-foreground text-background" : "border-border bg-background text-foreground hover:bg-muted"
                  )}
                >
                  <Icon className="size-3.5 shrink-0" aria-hidden="true" />
                  <span>{o.label}</span>
                  <span className="tabular-nums opacity-80">({o.count})</span>
                </button>
              )
            })}
          </div>
          <span className="text-xs text-muted-foreground tabular-nums">{summaryBits.join(" · ")}</span>
        </div>

        <ol className="flex flex-col gap-2" aria-label="Proposal job steps">
          {visibleSteps.map((s) => {
            const unrecorded = s.recorded_in_torq === false
            // "Holds step" names who the step is waiting on, so it is shown only while the step is still open.
            const holder = s.state === "now" || s.state === "waiting" ? s.assigned_to : null
            const rowStyle = unrecorded ? "border-dashed border-slate-500/40 bg-muted/25" : STATE_STYLE[s.state].row
            return (
              <li
                key={`${s.n}-${s.id}`}
                aria-current={s.state === "now" ? "step" : undefined}
                data-step-id={s.id}
                data-step-state={s.state}
                data-step-owner={s.owner_type}
                className={cn("flex flex-col gap-2 rounded-lg border p-3", rowStyle)}
              >
                <div className="flex flex-wrap items-center gap-x-2 gap-y-1.5">
                  <span className="inline-flex size-5 shrink-0 items-center justify-center rounded-full border bg-background text-[11px] font-semibold tabular-nums text-muted-foreground">
                    {s.n}
                  </span>
                  <StateChip state={s.state} label={s.state_label} />
                  <OwnerChip type={s.owner_type} label={s.owner_label} />
                  {s.system && s.system !== "AGENT" ? <SystemBadge system={s.system} /> : null}
                  <span className="min-w-0 text-sm font-medium leading-snug text-foreground">{s.title}</span>
                  {s.doc?.number ? (
                    <DocNumber
                      system={s.system}
                      type={s.doc.type != null ? String(s.doc.type) : undefined}
                      number={s.doc.number}
                    />
                  ) : null}
                  {unrecorded ? (
                    <span className="rounded-md border border-dashed border-foreground/30 px-1.5 py-0.5 text-[11px] font-medium text-muted-foreground">
                      Not recorded in Torq
                    </span>
                  ) : null}
                </div>

                {s.detail ? <p className="min-w-0 break-words text-xs leading-relaxed text-muted-foreground">{s.detail}</p> : null}

                {s.person || s.ts || holder?.name ? (
                  <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-xs text-muted-foreground">
                    {s.person ? (
                      <span className="inline-flex items-center gap-1">
                        <UserIcon className="size-3.5 shrink-0" aria-hidden="true" />
                        <span className="font-medium text-foreground">{s.person}</span>
                        {s.role ? <span>({s.role})</span> : null}
                      </span>
                    ) : holder?.name ? (
                      <span className="inline-flex items-center gap-1">
                        <UserIcon className="size-3.5 shrink-0" aria-hidden="true" />
                        <span>
                          Holds step: <span className="font-medium text-foreground">{holder.name}</span>
                          {holder.title ? ` (${holder.title})` : ""}
                        </span>
                      </span>
                    ) : null}
                    {s.ts ? (
                      <time dateTime={s.ts} title={s.ts} className="tabular-nums sm:ml-auto">
                        {fmtDateTime(s.ts)}
                      </time>
                    ) : null}
                  </div>
                ) : null}
              </li>
            )
          })}
        </ol>
      </div>
    </Panel>
  )
}
