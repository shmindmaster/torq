"use client"

import { CheckIcon } from "lucide-react"

import { cn } from "@/lib/utils"

export type StepInfo = { title: string; hint: string }

/** Vertical rail: numbered steps that are done, active or pending. Steps already reached can be reopened. */
export function Stepper({
  steps,
  current,
  maxReached,
  done,
  onGo,
}: {
  steps: StepInfo[]
  current: number
  maxReached: number
  done: boolean[]
  onGo: (i: number) => void
}) {
  return (
    <nav aria-label="Onboarding steps">
      <ol className="flex flex-col">
        {steps.map((s, i) => {
          const isDone = done[i] === true
          const isActive = i === current
          const reachable = i <= maxReached
          const last = i === steps.length - 1
          return (
            <li key={s.title} className="relative flex gap-3 pb-6 last:pb-0">
              {!last ? <span aria-hidden="true" className={cn("absolute top-8 bottom-0 left-4 w-px -translate-x-1/2", isDone ? "bg-primary" : "bg-border")} /> : null}
              <span
                aria-hidden="true"
                className={cn(
                  "z-10 flex size-8 shrink-0 items-center justify-center rounded-full border text-sm font-semibold tabular-nums",
                  isDone && "border-primary bg-primary text-primary-foreground",
                  isActive && !isDone && "border-primary bg-background text-primary ring-4 ring-primary/15",
                  !isDone && !isActive && "bg-background text-muted-foreground"
                )}
              >
                {isDone ? <CheckIcon className="size-4" /> : i + 1}
              </span>
              <button
                type="button"
                disabled={!reachable}
                onClick={() => onGo(i)}
                aria-current={isActive ? "step" : undefined}
                className={cn(
                  "min-w-0 rounded-md text-left focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring",
                  reachable ? "cursor-pointer" : "cursor-not-allowed opacity-60"
                )}
              >
                <span className={cn("block text-sm font-medium", isActive ? "text-foreground" : "text-muted-foreground")}>{s.title}</span>
                <span className="block text-xs text-muted-foreground">
                  {s.hint}
                  <span className="sr-only">{isDone ? ", done" : isActive ? ", current step" : ", not started"}</span>
                </span>
              </button>
            </li>
          )
        })}
      </ol>
    </nav>
  )
}
