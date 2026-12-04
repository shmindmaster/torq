"use client"

import Link from "next/link"
import type { UseQueryResult } from "@tanstack/react-query"
import { LockIcon } from "lucide-react"

import { EventIcon } from "@/components/audit/event-icon"
import { EmptyPanel, SkeletonRows } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { describeEvent, eventMeta, type AuditData } from "@/lib/api/audit"
import { fmtDateTime } from "@/lib/fmt"

/** The proposal's own events, oldest first: who did what, in which role, with the decision and the reason they gave. */
export function AuditTimeline({ q, proposalId }: { q: UseQueryResult<AuditData, Error>; proposalId: string }) {
  if (q.isPending) return <SkeletonRows rows={5} />
  if (q.isError) return <EmptyPanel title="Audit events are unavailable" hint={q.error.message} />
  const events = q.data.events.filter((e) => e.event !== "http")
  if (!events.length) return <EmptyPanel title="No events yet" hint="Every decision and execution on this proposal is recorded here." />
  return (
    <div className="flex flex-col gap-3">
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm text-muted-foreground">
        <span className="inline-flex items-center gap-1.5">
          <LockIcon className="size-3.5" />
          Append-only. Events cannot be edited or removed.
        </span>
        <Link href={`/audit?proposal=${proposalId}`} className="text-primary hover:underline">
          Open in the full audit log
        </Link>
      </div>
      <ol className="relative flex flex-col gap-4 border-l pl-6">
        {events.map((e, i) => (
          <li key={`${e.ts}-${i}`} className="relative">
            <EventIcon event={e} className="absolute -left-[2.25rem] top-0 ring-4 ring-background" />
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1 text-sm">
              <span className="font-medium">{e.actor ?? "System"}</span>
              {e.role ? <span className="text-muted-foreground">({e.role})</span> : null}
              <span>{describeEvent(e)}</span>
              {e.decision ? <StatusBadge status={e.decision === "approve" ? "approved" : e.decision === "reject" ? "rejected" : e.decision} /> : null}
              <span className="ml-auto text-xs text-muted-foreground" title={e.ts ?? undefined}>
                {fmtDateTime(e.ts)}
              </span>
            </div>
            <div className="mt-0.5 text-xs text-muted-foreground">{eventMeta(e.event).label}</div>
            {e.reason ? <blockquote className="mt-1.5 border-l-2 pl-3 text-sm text-muted-foreground">{e.reason}</blockquote> : null}
          </li>
        ))}
      </ol>
    </div>
  )
}
