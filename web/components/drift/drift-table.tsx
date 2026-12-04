import { AlertTriangleIcon, CheckCircle2Icon, CircleHelpIcon } from "lucide-react"
import Link from "next/link"

import { DriftEvidence } from "@/components/drift/drift-evidence"
import { StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import type { DriftRow } from "@/lib/api/drift"
import { proposalHref } from "@/lib/links"

/** Icon plus text, so the state never depends on colour alone. */
function Indicator({ row }: { row: DriftRow }) {
  if (row.sap_qty === null) {
    return (
      <span className="inline-flex items-center gap-1.5 text-muted-foreground">
        <CircleHelpIcon className="size-4" aria-hidden />
        SAP quantity absent
      </span>
    )
  }
  if (row.drift) {
    return (
      <span className="inline-flex items-center gap-1.5 font-medium text-amber-700 dark:text-amber-300">
        <AlertTriangleIcon className="size-4" aria-hidden />
        Drift
      </span>
    )
  }
  return (
    <span className="inline-flex items-center gap-1.5 text-emerald-700 dark:text-emerald-300">
      <CheckCircle2Icon className="size-4" aria-hidden />
      In agreement
    </span>
  )
}

const num = (n: number | null) => (n === null ? "n/a" : String(n))

export function DriftTable({ rows }: { rows: DriftRow[] }) {
  return (
    <div className="overflow-x-auto rounded-lg border">
      <table className="w-full text-sm">
        <thead className="bg-muted/50 text-xs uppercase tracking-wide text-muted-foreground">
          <tr>
            <th className="px-3 py-2 text-left font-medium">Material</th>
            <th className="px-3 py-2 text-left font-medium">Location</th>
            <th className="px-3 py-2 text-right font-medium">SAP qty</th>
            <th className="px-3 py-2 text-right font-medium">Maximo qty</th>
            <th className="px-3 py-2 text-right font-medium">Difference</th>
            <th className="px-3 py-2 text-left font-medium">State</th>
            <th className="px-3 py-2 text-left font-medium">Reconcile proposal</th>
            <th className="px-3 py-2 text-left font-medium">Evidence</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map((r) => (
            <tr key={`${r.itemnum}|${r.storeroom}`} className="align-top">
              <td className="px-3 py-2">
                <Mono>{r.itemnum}</Mono>
                {r.description ? <div className="max-w-56 truncate text-xs text-muted-foreground">{r.description}</div> : null}
              </td>
              <td className="px-3 py-2">
                <div className="font-mono text-xs">{r.storeroom}</div>
                <div className="text-xs text-muted-foreground">
                  {r.site} {r.plant}/{r.sloc}
                </div>
              </td>
              <td className="px-3 py-2 text-right tabular-nums">{num(r.sap_qty)}</td>
              <td className="px-3 py-2 text-right tabular-nums">
                {r.maximo.total}
                <div className="text-xs text-muted-foreground">
                  {r.maximo.curbal} on hand + {r.maximo.in_transit} in transit
                </div>
              </td>
              <td className="px-3 py-2 text-right tabular-nums">{num(r.difference)}</td>
              <td className="px-3 py-2">
                <Indicator row={r} />
              </td>
              <td className="px-3 py-2">
                {r.open_proposal ? (
                  <div className="flex items-center gap-2">
                    <Link href={proposalHref(r.open_proposal.id)} className="font-mono text-xs underline-offset-4 hover:underline">
                      {r.open_proposal.id}
                    </Link>
                    <StatusBadge status={r.open_proposal.status} />
                  </div>
                ) : (
                  <span className="text-xs text-muted-foreground">none</span>
                )}
              </td>
              <td className="px-3 py-2">
                <DriftEvidence evidence={r.evidence} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}
