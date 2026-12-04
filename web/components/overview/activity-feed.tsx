"use client"

import Link from "next/link"
import { ArrowRightIcon } from "lucide-react"

import { EventIcon } from "@/components/audit/event-icon"
import { Panel } from "@/components/overview/panel"
import { EmptyPanel } from "@/components/shared/states"
import { Mono } from "@/components/shared/system-badge"
import { describeEvent, type AuditEvent } from "@/lib/api/audit"
import { fmtDateTime, relTime } from "@/lib/fmt"

/** Who did what to which proposal, newest first. Events are append-only; the full log is under Audit. */
export function ActivityFeed({ events }: { events: AuditEvent[] }) {
  return (
    <Panel
      title="Recent activity"
      count={events.length}
      actions={
        <Link href="/audit" className="inline-flex items-center gap-1 text-sm text-primary hover:underline">
          Audit log
          <ArrowRightIcon className="size-3.5" />
        </Link>
      }
      bodyClassName="max-h-[640px] overflow-y-auto"
    >
      {events.length === 0 ? (
        <EmptyPanel className="m-4 border-0" title="No activity yet" hint="Decisions, scans and executions appear here as they happen." />
      ) : (
        <ol className="flex flex-col">
          {events.map((e, i) => (
            <li key={`${e.ts}-${i}`} className="flex gap-3 border-t px-4 py-2.5 first:border-t-0">
              <EventIcon event={e} className="mt-0.5" />
              <div className="min-w-0 flex-1 text-sm leading-snug">
                <p>
                  <span className="font-medium">{e.actor ?? "System"}</span>
                  {e.role ? <span className="text-muted-foreground"> ({e.role})</span> : null} {describeEvent(e)}
                  {e.proposal ? (
                    <>
                      {" "}
                      <Link href={`/proposals/${e.proposal}`} className="text-primary hover:underline">
                        <Mono>{e.proposal}</Mono>
                      </Link>
                    </>
                  ) : null}
                </p>
                {e.reason ? <p className="mt-0.5 line-clamp-2 text-xs text-muted-foreground">&ldquo;{e.reason}&rdquo;</p> : null}
              </div>
              <time className="shrink-0 pt-0.5 text-xs text-muted-foreground" dateTime={e.ts ?? undefined} title={fmtDateTime(e.ts)}>
                {relTime(e.ts)}
              </time>
            </li>
          ))}
        </ol>
      )}
    </Panel>
  )
}
