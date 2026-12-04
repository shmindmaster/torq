import Link from "next/link"

import { StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import type { DriftRow } from "@/lib/api/drift"
import { fmtDateTime } from "@/lib/fmt"
import { auditHref, proposalHref } from "@/lib/links"

/** Linked proposals and audit entries for one row, exactly as the API returned them. */
export function DriftEvidence({ evidence }: { evidence: DriftRow["evidence"] }) {
  if (evidence.proposals.length === 0 && evidence.audit.length === 0) {
    return <span className="text-xs text-muted-foreground">No recorded activity</span>
  }
  return (
    <div className="flex flex-col gap-2 text-xs">
      {evidence.proposals.length ? (
        <ul className="flex flex-col gap-1">
          {evidence.proposals.map((p) => (
            <li key={p.id} className="flex flex-wrap items-center gap-2">
              <Link href={proposalHref(p.id)} className="font-mono underline-offset-4 hover:underline">
                {p.id}
              </Link>
              <span className="text-muted-foreground">{p.type}</span>
              <StatusBadge status={p.status} />
              {p.finished_at ? <span className="text-muted-foreground">finished {fmtDateTime(p.finished_at)}</span> : null}
            </li>
          ))}
        </ul>
      ) : null}
      {evidence.audit.length ? (
        <ul className="flex flex-col gap-0.5">
          {evidence.audit.map((a, i) => (
            <li key={`${a.ts}-${i}`} className="flex flex-wrap items-center gap-2">
              <span className="text-muted-foreground">{fmtDateTime(a.ts)}</span>
              <Mono>{a.event}</Mono>
              {a.actor ? <span className="text-muted-foreground">{a.actor}</span> : null}
              {a.proposal ? (
                <Link href={auditHref(a.proposal)} className="font-mono underline-offset-4 hover:underline">
                  audit {a.proposal}
                </Link>
              ) : null}
            </li>
          ))}
        </ul>
      ) : null}
      {evidence.omitted > 0 ? <div className="text-muted-foreground">{evidence.omitted} older audit entries not shown</div> : null}
    </div>
  )
}
