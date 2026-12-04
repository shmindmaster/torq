"use client"

import * as React from "react"
import { ChevronDownIcon, ChevronRightIcon } from "lucide-react"
import type { UseQueryResult } from "@tanstack/react-query"

import { CodePre } from "@/components/audit/code-pre"
import { EmptyPanel, SkeletonRows } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { DocNumber, Mono, SystemBadge } from "@/components/shared/system-badge"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { fmtDuration, fmtTime } from "@/lib/fmt"
import { cn } from "@/lib/utils"
import type { Trace } from "@/lib/api/proposals"

type Call = NonNullable<Trace["steps"][number]["calls"]>[number]

function httpTone(status: string | number | null | undefined) {
  const n = Number(status)
  if (!Number.isFinite(n)) return "text-muted-foreground"
  return n >= 400 ? "text-red-600 dark:text-red-400" : "text-emerald-600 dark:text-emerald-400"
}

function CallRow({ call }: { call: Call }) {
  const [open, setOpen] = React.useState(false)
  const msg = call.message
  const failed = msg?.type === "E" || msg?.type === "A"
  return (
    <Collapsible open={open} onOpenChange={setOpen} className="rounded-lg border bg-background">
      <CollapsibleTrigger asChild>
        <button type="button" className="flex w-full flex-wrap items-center gap-x-3 gap-y-1 px-3 py-2 text-left hover:bg-muted/50 focus-visible:bg-muted/50 focus-visible:outline-none">
          {open ? <ChevronDownIcon className="size-4 shrink-0 text-muted-foreground" /> : <ChevronRightIcon className="size-4 shrink-0 text-muted-foreground" />}
          <span className="rounded border px-1.5 py-px text-[11px] font-medium text-muted-foreground">{call.protocol ?? "Call"}</span>
          <span className="text-xs text-muted-foreground">{call.method}</span>
          <Mono className="font-medium">{call.name ?? call.path}</Mono>
          <span className={cn("font-mono text-xs tabular-nums", httpTone(call.status))}>{call.status ?? ""}</span>
          <span className="text-xs text-muted-foreground tabular-nums">{call.ms != null ? fmtDuration(call.ms) : ""}</span>
          {call.xblnr ? (
            <span className="text-xs text-muted-foreground">
              XBLNR <Mono>{call.xblnr}</Mono>
            </span>
          ) : null}
          {msg?.text ? (
            <span className={cn("min-w-0 flex-1 truncate text-xs", failed ? "text-red-600 dark:text-red-400" : "text-muted-foreground")}>
              {[msg.id, msg.number].filter(Boolean).join(" ")} {msg.text}
            </span>
          ) : null}
        </button>
      </CollapsibleTrigger>
      <CollapsibleContent>
        <div className="grid gap-3 border-t p-3 xl:grid-cols-2">
          <CodePre label="Request (secrets masked)" text={call.request_raw ?? ""} />
          <CodePre label="Response (secrets masked)" text={call.response_raw ?? ""} />
        </div>
      </CollapsibleContent>
    </Collapsible>
  )
}

/** Run trace: each step of the latest execution with the system, document and the masked calls it made. */
export function TraceView({ q }: { q: UseQueryResult<Trace, Error> }) {
  if (q.isPending) return <SkeletonRows rows={5} />
  if (q.isError) {
    return (
      <EmptyPanel
        title="No run trace yet"
        hint={`${q.error.message}. A trace exists once the proposal has been executed or dry run.`}
      />
    )
  }
  const t = q.data
  if (!t.steps.length) {
    return <EmptyPanel title="No steps recorded" hint="The latest attempt has not reached its first step." />
  }
  return (
    <div className="flex flex-col gap-4">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted-foreground">
        {t.runbook?.title ? (
          <span>
            Runbook <span className="font-medium text-foreground">{t.runbook.title}</span>
          </span>
        ) : null}
        {t.attempt != null ? <span>Attempt {t.attempt}</span> : null}
        <span>{t.steps.length} steps</span>
      </div>
      <ol className="relative flex flex-col gap-3 border-l pl-6">
        {t.steps.map((s, i) => (
          <li key={`${s.n}-${i}`} className="relative">
            <span className="absolute -left-[2.1rem] top-3 flex size-6 items-center justify-center rounded-full border bg-background text-xs font-medium tabular-nums">{s.n ?? i + 1}</span>
            <div className="rounded-xl border bg-card">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-3">
                <SystemBadge system={s.system} />
                <Mono className="font-medium">{s.step}</Mono>
                <StatusBadge status={s.status} />
                {s.doc?.number ? <DocNumber system={s.system} type={s.doc.type != null ? String(s.doc.type) : undefined} number={s.doc.number} /> : null}
                <span className="ml-auto text-xs text-muted-foreground">{s.ts ? fmtTime(s.ts) : ""}</span>
              </div>
              {s.runbook_step?.title || s.action || s.detail ? (
                <div className="px-4 pb-3 text-sm">
                  {s.runbook_step?.title ? (
                    <p className="font-medium">
                      {s.runbook_step.title}
                      {s.runbook_step.step ? <span className="font-normal text-muted-foreground"> (step {s.runbook_step.step})</span> : null}
                    </p>
                  ) : null}
                  {s.action ? <p className="text-muted-foreground">{s.action}</p> : null}
                  {s.detail ? <p className="text-muted-foreground">{s.detail}</p> : null}
                </div>
              ) : null}
              {s.calls?.length ? (
                <div className="flex flex-col gap-2 border-t bg-muted/30 p-3">
                  {s.calls.map((c, ci) => (
                    <CallRow key={ci} call={c} />
                  ))}
                </div>
              ) : null}
            </div>
          </li>
        ))}
      </ol>
      {t.unattached?.length ? <p className="text-xs text-muted-foreground">{t.unattached.length} calls were made outside any step and are not shown here.</p> : null}
    </div>
  )
}
