"use client"

import Link from "next/link"

import { ChartCard } from "@/components/analyze/tiles"
import { EmptyPanel, Query } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { Badge } from "@/components/ui/badge"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useApiQuery } from "@/lib/api/hooks"
import { notificationsSchema, recipientText } from "@/lib/api/connections"
import { fmtDateTime, fmtInt, titleCase } from "@/lib/fmt"
import { proposalHref } from "@/lib/links"

export function NotificationsPanel() {
  const q = useApiQuery("/connectors/notifications", notificationsSchema, { refetchInterval: 20_000 })
  return (
    <ChartCard title="Notification drafts" unit={q.data ? `${fmtInt(q.data.drafts.length)} drafts` : undefined}>
      <div className="flex flex-wrap items-center gap-2 text-sm text-muted-foreground">
        <Badge variant="outline">Draft, never sent</Badge>
        The console drafts these messages for review. The notifications connector does not send them.
      </div>
      <Query
        q={q}
        isEmpty={(d) => d.drafts.length === 0}
        empty={<EmptyPanel className="py-8" title="No notification drafts" hint="Drafts are created when an alert rule fires or a proposal needs a person." />}
      >
        {(d) => (
          <div className="overflow-x-auto rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Id</TableHead>
                  <TableHead>Template</TableHead>
                  <TableHead>Proposal</TableHead>
                  <TableHead>Recipients</TableHead>
                  <TableHead>Status</TableHead>
                  <TableHead>Created</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {d.drafts.map((n) => {
                  const who = (n.recipients ?? []).map(recipientText).filter(Boolean)
                  return (
                    <TableRow key={String(n.id)}>
                      <TableCell>
                        <Mono>{String(n.id)}</Mono>
                      </TableCell>
                      <TableCell>{n.template ? titleCase(n.template) : "n/a"}</TableCell>
                      <TableCell>
                        {n.proposal ? (
                          <Link href={proposalHref(n.proposal)} className="font-mono text-[0.8125rem] text-primary underline-offset-4 hover:underline">
                            {n.proposal}
                          </Link>
                        ) : (
                          "n/a"
                        )}
                      </TableCell>
                      <TableCell>{who.length > 0 ? who.join(", ") : "n/a"}</TableCell>
                      <TableCell>
                        <span className="inline-flex items-center gap-2">
                          <StatusBadge status={n.status} />
                          <span className="text-xs text-muted-foreground">{n.sent ? "Sent" : "Not sent"}</span>
                        </span>
                      </TableCell>
                      <TableCell className="whitespace-nowrap">{fmtDateTime(n.created_at)}</TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </div>
        )}
      </Query>
    </ChartCard>
  )
}
