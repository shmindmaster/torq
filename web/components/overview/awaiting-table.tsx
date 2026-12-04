"use client"

import Link from "next/link"
import { useRouter } from "next/navigation"
import { ArrowRightIcon } from "lucide-react"

import { Panel } from "@/components/overview/panel"
import { PolicyBadge, RiskMeter, TypeCell } from "@/components/proposals/badges"
import { EmptyPanel } from "@/components/shared/states"
import { CriticalityBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { fmtInt, fmtUsd } from "@/lib/fmt"
import type { Proposal } from "@/lib/api/proposals"

/** The highest-risk proposals still waiting for a person. Each row opens the proposal. */
export function AwaitingTable({ rows, total }: { rows: Proposal[]; total: number }) {
  const router = useRouter()
  const maxRisk = Math.max(20, ...rows.map((p) => p.risk?.score ?? 0))
  return (
    <Panel
      title="Awaiting approval"
      count={total}
      description="Highest risk first. Approval is decided per proposal."
      actions={
        <Link href="/proposals?p.status=proposed" className="inline-flex items-center gap-1 text-sm text-primary hover:underline">
          All proposals
          <ArrowRightIcon className="size-3.5" />
        </Link>
      }
    >
      {rows.length === 0 ? (
        <EmptyPanel className="m-4 border-0" title="Nothing is waiting" hint="Every proposal in this scope has been decided or is informational." />
      ) : (
        <Table>
          <TableHeader>
            <TableRow>
              <TableHead>Proposal</TableHead>
              <TableHead>Type</TableHead>
              <TableHead>Crit.</TableHead>
              <TableHead className="text-right">Qty</TableHead>
              <TableHead className="text-right">Value</TableHead>
              <TableHead>Risk</TableHead>
              <TableHead>Policy</TableHead>
              <TableHead>Approver</TableHead>
            </TableRow>
          </TableHeader>
          <TableBody>
            {rows.map((p) => (
              <TableRow
                key={p.id}
                tabIndex={0}
                className="cursor-pointer focus-visible:bg-muted focus-visible:outline-none"
                onClick={() => router.push(`/proposals/${p.id}`)}
                onKeyDown={(e) => (e.key === "Enter" ? router.push(`/proposals/${p.id}`) : undefined)}
              >
                <TableCell>
                  <div className="flex flex-col leading-tight">
                    <Link href={`/proposals/${p.id}`} className="font-medium hover:underline" onClick={(e) => e.stopPropagation()}>
                      <Mono>{p.item ?? p.id}</Mono>
                    </Link>
                    <span className="max-w-56 truncate text-xs text-muted-foreground">{p.description || p.id}</span>
                  </div>
                </TableCell>
                <TableCell>
                  <TypeCell proposal={p} />
                </TableCell>
                <TableCell>
                  <CriticalityBadge value={p.criticality} />
                </TableCell>
                <TableCell className="text-right tabular-nums">
                  {fmtInt(p.qty)} <span className="text-xs text-muted-foreground">{p.uom}</span>
                </TableCell>
                <TableCell className="text-right font-medium tabular-nums">{fmtUsd(p.value)}</TableCell>
                <TableCell>
                  <RiskMeter score={p.risk?.score} level={p.risk?.level} max={maxRisk} />
                </TableCell>
                <TableCell>
                  <PolicyBadge proposal={p} />
                </TableCell>
                <TableCell className="whitespace-nowrap text-muted-foreground">{p.approval?.approver?.name ?? "n/a"}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      )}
    </Panel>
  )
}
