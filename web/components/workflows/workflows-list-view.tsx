"use client"

import { useRouter } from "next/navigation"
import { WorkflowIcon } from "lucide-react"

import { DataGrid, gridColumns } from "@/components/shared/data-grid"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { Mono, SystemBadge } from "@/components/shared/system-badge"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { useApiQuery } from "@/lib/api/hooks"
import { appliesToText, isNotFound, workflowList, type WorkflowListItem } from "@/lib/api/workflows"

const h = gridColumns<WorkflowListItem>()

const columns = h.columns([
  h.accessor((r) => r.name ?? r.id, {
    id: "name",
    header: "Workflow",
    cell: ({ row }) => (
      <div className="flex flex-col">
        <span className="font-medium">{row.original.name ?? row.original.id}</span>
        <Mono className="text-muted-foreground">{row.original.id}</Mono>
      </div>
    ),
  }),
  h.accessor((r) => appliesToText(r.applies_to).join(" | "), {
    id: "applies",
    header: "Applies to",
    cell: ({ row }) => (
      <div className="flex max-w-80 flex-col text-xs text-muted-foreground">
        {appliesToText(row.original.applies_to).map((t) => (
          <span key={t} className="truncate" title={t}>
            {t}
          </span>
        ))}
      </div>
    ),
  }),
  h.accessor((r) => r.nodes ?? 0, { id: "nodes", header: "Nodes", cell: (c) => <span className="tabular-nums">{c.getValue()}</span> }),
  h.accessor((r) => r.edges ?? 0, { id: "edges", header: "Edges", cell: (c) => <span className="tabular-nums">{c.getValue()}</span> }),
  h.display({
    id: "systems",
    header: "Writes to",
    cell: ({ row }) => {
      const systems = [...new Set((row.original.actions ?? []).map((a) => a.system).filter((s): s is string => !!s))]
      return systems.length ? (
        <div className="flex gap-1">
          {systems.map((s) => (
            <SystemBadge key={s} system={s} />
          ))}
        </div>
      ) : (
        <span className="text-muted-foreground">none</span>
      )
    },
  }),
  h.accessor((r) => r.priority ?? 0, { id: "priority", header: "Priority", cell: (c) => <span className="tabular-nums">{c.getValue()}</span> }),
  h.accessor((r) => (r.valid === false ? "invalid" : "valid"), {
    id: "valid",
    header: "Validation",
    cell: ({ row }) => {
      const r = row.original
      return (
        <div className="flex items-center gap-2">
          <StatusBadge status={r.valid === false ? "failed" : "reconciled"} label={r.valid === false ? `${r.errors ?? 0} errors` : "Valid"} />
          {(r.warnings ?? 0) > 0 ? <StatusBadge status="proposed" label={`${r.warnings} warnings`} /> : null}
        </div>
      )
    },
  }),
])

export function WorkflowsListView() {
  const router = useRouter()
  const q = useApiQuery("/workflows", workflowList)
  const unavailable = q.isError && isNotFound(q.error)
  return (
    <Page title="Workflows" description="How the agent routes each kind of proposal: triggers, checks, approvals, writes to SAP and Maximo, reconciliation and the reversal path. Read only here: open one to simulate it.">
      {unavailable ? (
        <EmptyPanel icon={<WorkflowIcon className="size-6" />} title="Workflows are not available" hint="This console does not serve /api/workflows." />
      ) : (
        <Query q={q} isEmpty={(d) => d.workflows.length === 0} empty={<EmptyPanel icon={<WorkflowIcon className="size-6" />} title="No workflows" hint="No workflow files were found in config/workflows." />}>
          {(d) => (
            <div className="flex flex-col gap-4">
              {(d.skipped ?? []).length ? (
                <Alert variant="destructive">
                  <AlertTitle>{(d.skipped ?? []).length} workflow file(s) skipped</AlertTitle>
                  <AlertDescription>
                    <ul className="list-disc pl-4">
                      {(d.skipped ?? []).map((s, i) => (
                        <li key={i}>
                          <span className="font-mono">{s.file}</span>: {s.error}
                        </li>
                      ))}
                    </ul>
                  </AlertDescription>
                </Alert>
              ) : null}
              <DataGrid
                data={d.workflows}
                columns={columns}
                getRowId={(r) => r.id}
                urlKey="wf"
                searchPlaceholder="Search workflows"
                searchText={(r) => `${r.id} ${r.name ?? ""} ${appliesToText(r.applies_to).join(" ")}`}
                initialSort={[{ id: "priority", desc: true }]}
                onRowClick={(r) => router.push(`/workflows/${encodeURIComponent(r.id)}`)}
              />
              {d.store_count !== null && d.store_count !== undefined ? <p className="text-xs text-muted-foreground">{d.store_count} stored proposals are available to simulate.</p> : null}
            </div>
          )}
        </Query>
      )}
    </Page>
  )
}
