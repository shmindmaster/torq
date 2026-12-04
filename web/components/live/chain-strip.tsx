"use client"

import { ChevronRightIcon } from "lucide-react"

import { Abbr } from "@/components/shared/abbr"
import { StatusBadge } from "@/components/shared/status-badge"
import { SystemBadge } from "@/components/shared/system-badge"
import type { LiveChainNode } from "@/lib/api/live"
import { cn } from "@/lib/utils"

const TERM: Record<string, string> = { po: "PO", gi641: "641", gr101: "101", one647: "", m311: "311", m309: "309", invuse: "INVUSE", pr: "PR" }

const BAD = new Set(["failed", "reversed", "left_open", "unwind_failed"])

/** The document chain of one run: PO, delivery, 641, 101, INVUSE. Each node shows its document number and state. */
export function ChainStrip({ nodes }: { nodes: LiveChainNode[] }) {
  return (
    <ol className="flex flex-wrap items-stretch gap-y-2" aria-label="Document chain">
      {nodes.map((n, i) => {
        const term = TERM[n.id]
        return (
          <li key={n.id} className="flex items-stretch">
            <div
              className={cn(
                "flex min-w-40 flex-col gap-1 rounded-lg border px-3 py-2 transition-colors",
                BAD.has(n.state) ? "border-red-500/50 bg-red-500/5" : n.state === "posted" ? "border-emerald-500/40 bg-emerald-500/5" : n.state === "calling" ? "border-violet-500/50 bg-violet-500/5" : "bg-card"
              )}
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-sm font-medium">{term ? <Abbr term={term}>{n.label ?? n.id}</Abbr> : (n.label ?? n.id)}</span>
                {n.system ? <SystemBadge system={n.system} /> : null}
              </div>
              <div className="flex items-center justify-between gap-2">
                <span className={cn("font-mono text-sm tabular-nums", n.doc ? "" : "text-muted-foreground")}>{n.doc ? String(n.doc) : "no document"}</span>
                <StatusBadge status={n.state} />
              </div>
            </div>
            {i < nodes.length - 1 ? <ChevronRightIcon className="mx-1 size-5 self-center text-muted-foreground" aria-hidden /> : null}
          </li>
        )
      })}
    </ol>
  )
}
