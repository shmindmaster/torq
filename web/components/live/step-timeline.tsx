"use client"

import { AnimatePresence, motion } from "motion/react"
import { CircleCheckIcon, CircleDashedIcon, CircleIcon, CircleMinusIcon, CircleXIcon, Undo2Icon } from "lucide-react"

import { Checkpoint, CheckpointIcon } from "@/components/ai-elements/checkpoint"
import { StatusBadge } from "@/components/shared/status-badge"
import { DocNumber, SystemBadge } from "@/components/shared/system-badge"
import { Spinner } from "@/components/ui/spinner"
import { docLabel, type LiveStep } from "@/lib/api/live"
import { fmtDuration, fmtTime } from "@/lib/fmt"
import { cn } from "@/lib/utils"

function StepIcon({ status }: { status: string }) {
  switch (status) {
    case "calling":
      return <Spinner className="size-5 text-violet-600 dark:text-violet-400" />
    case "posted":
      return <CircleCheckIcon className="size-5 text-emerald-600 dark:text-emerald-400" />
    case "simulated":
      return <CircleDashedIcon className="size-5 text-muted-foreground" />
    case "failed":
      return <CircleXIcon className="size-5 text-red-600 dark:text-red-400" />
    case "reversed":
      return <Undo2Icon className="size-5 text-red-600 dark:text-red-400" />
    case "skipped":
      return <CircleMinusIcon className="size-5 text-muted-foreground/60" />
    default:
      return <CircleIcon className="size-5 text-muted-foreground/50" />
  }
}

/** The numbered step timeline of one run. Steps animate in and change state in place. */
export function StepTimeline({ steps }: { steps: LiveStep[] }) {
  const firstCompensation = steps.findIndex((s) => s.phase === "compensation")
  return (
    <ol className="flex flex-col" aria-label="Execution steps">
      <AnimatePresence initial={false}>
        {steps.map((s, i) => {
          const doc = docLabel(s.doc)
          const comp = s.phase === "compensation"
          const failed = s.phase === "failure" || s.status === "failed"
          const pending = s.status === "pending" || s.status === "skipped"
          return (
            <motion.li
              key={`${i}-${s.code}`}
              layout
              initial={{ opacity: 0, y: 10 }}
              animate={{ opacity: 1, y: 0 }}
              exit={{ opacity: 0 }}
              transition={{ duration: 0.22 }}
              className="list-none"
            >
              {i === firstCompensation ? (
                <Checkpoint className="my-3 text-red-600 dark:text-red-400">
                  <CheckpointIcon>
                    <Undo2Icon className="size-4 shrink-0" />
                  </CheckpointIcon>
                  <span className="whitespace-nowrap px-1.5 text-xs font-semibold uppercase tracking-wide">Compensation, in reverse order</span>
                </Checkpoint>
              ) : null}
              <div
                className={cn(
                  "relative flex gap-3 border-l-2 py-2.5 pr-3 pl-3",
                  comp || failed ? "border-l-red-500 bg-red-500/5" : s.status === "calling" ? "border-l-violet-500 bg-violet-500/5" : s.status === "posted" ? "border-l-emerald-500" : "border-l-border",
                  pending && "opacity-60"
                )}
                data-status={s.status}
              >
                <div className="flex w-7 shrink-0 flex-col items-center gap-1.5">
                  <span
                    className={cn(
                      "flex size-6 items-center justify-center rounded-full border font-mono text-xs font-semibold tabular-nums",
                      comp || failed ? "border-red-500/40 bg-red-500/10 text-red-700 dark:text-red-300" : "bg-muted text-foreground"
                    )}
                  >
                    {i + 1}
                  </span>
                </div>
                <div className="mt-0.5 shrink-0">
                  <motion.span key={s.status} initial={{ scale: 0.6, opacity: 0 }} animate={{ scale: 1, opacity: 1 }} transition={{ type: "spring", stiffness: 420, damping: 22 }} className="block">
                    <StepIcon status={s.status} />
                  </motion.span>
                </div>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
                    <span className={cn("text-sm font-medium", comp && "text-red-700 dark:text-red-300")}>{s.label ?? s.code}</span>
                    <StatusBadge status={s.status} />
                  </div>
                  <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
                    {s.system ? <SystemBadge system={s.system} /> : null}
                    <span className="font-mono">{s.code}</span>
                    {doc ? <DocNumber type={doc.type} number={doc.number} /> : null}
                    {s.latency_ms !== null && s.latency_ms !== undefined && !pending ? <span className="tabular-nums">{fmtDuration(s.latency_ms)}</span> : null}
                    {(s.calls ?? 0) > 0 ? (
                      <span className="tabular-nums">
                        {s.calls} {s.calls === 1 ? "call" : "calls"}
                      </span>
                    ) : null}
                    {s.ts ? <span className="tabular-nums">{fmtTime(s.ts)}</span> : null}
                  </div>
                  {failed && s.detail ? (
                    <div className="mt-2 overflow-hidden rounded-md border border-red-500/40 bg-background">
                      <div className="border-b border-red-500/30 bg-red-500/10 px-2.5 py-1 text-xs font-semibold uppercase tracking-wide text-red-700 dark:text-red-300">Error detail</div>
                      <pre className="max-h-48 overflow-auto whitespace-pre-wrap break-words p-2.5 font-mono text-xs leading-relaxed">{s.detail}</pre>
                    </div>
                  ) : s.detail && comp ? (
                    <p className="mt-1 text-xs text-muted-foreground">{s.detail}</p>
                  ) : null}
                </div>
              </div>
            </motion.li>
          )
        })}
      </AnimatePresence>
    </ol>
  )
}
