"use client"

import * as React from "react"

import { KpiTile } from "@/components/analyze/tiles"
import { ConnectorSheet } from "@/components/connections/connector-sheet"
import { McpPanel } from "@/components/connections/mcp-panel"
import { CapabilityMatrix, type LastTest } from "@/components/connections/matrix"
import { NotificationsPanel } from "@/components/connections/notifications-panel"
import { QueuePanel } from "@/components/connections/queue-panel"
import { Page } from "@/components/shared/page-header"
import { Query, SkeletonCards } from "@/components/shared/states"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { connectorsSchema, healthSchema, type ConnectorHealth } from "@/lib/api/connections"
import { useApiQuery } from "@/lib/api/hooks"
import { fmtInt } from "@/lib/fmt"

const NO_HEALTH: Record<string, ConnectorHealth> = {}

function modeText(v: unknown): string {
  if (v === null || v === undefined || v === "") return "n/a"
  if (typeof v === "object") {
    const m = (v as Record<string, unknown>).mode
    return typeof m === "string" ? m : JSON.stringify(v)
  }
  return String(v)
}

export function ConnectionsView() {
  const connectors = useApiQuery("/connectors", connectorsSchema, { refetchInterval: 30_000 })
  const health = useApiQuery("/connectors/health", healthSchema, { refetchInterval: 15_000 })
  const [openName, setOpenName] = React.useState<string | null>(null)
  const [lastTests, setLastTests] = React.useState<Record<string, LastTest>>({})

  const healthMap = health.data?.health ?? NO_HEALTH
  const open = openName ? connectors.data?.connectors.find((c) => c.name === openName) : undefined

  return (
    <Page
      wide
      title="Connections"
      description="The systems the agent reads from and writes to, what each connector can do, whether it is healthy, and the queues and drafts around it. Test calls on this page are read-only."
    >
      <Query q={connectors} skeleton={<SkeletonCards count={4} />}>
        {(d) => {
          const list = d.connectors
          const checked = list.filter((c) => healthMap[c.name] !== undefined)
          const healthy = checked.filter((c) => healthMap[c.name]?.healthy === true).length
          return (
            <>
              <div className="grid grid-cols-2 gap-3 xl:grid-cols-4">
                <KpiTile
                  label="Connectors healthy"
                  value={checked.length === 0 ? "n/a" : `${healthy} of ${checked.length}`}
                  sub={`${fmtInt(list.length)} connectors configured`}
                  tone={checked.length > 0 && healthy < checked.length ? "danger" : undefined}
                />
                <KpiTile
                  label="Scans queued"
                  value={fmtInt(d.queue?.queued ?? 0)}
                  sub={`${fmtInt(d.queue?.done ?? 0)} done, ${fmtInt(d.queue?.failed ?? 0)} failed`}
                />
                <KpiTile
                  label="SAP mode"
                  value={modeText(d.mode?.sap)}
                  sub="How the console reaches SAP"
                />
                <KpiTile
                  label="Maximo mode"
                  value={modeText(d.mode?.maximo)}
                  sub="How the console reaches Maximo"
                />
              </div>

              <Tabs defaultValue="connectors">
                <TabsList>
                  <TabsTrigger value="connectors">Connectors</TabsTrigger>
                  <TabsTrigger value="queue">Scan queue and webhooks</TabsTrigger>
                  <TabsTrigger value="notifications">Notification drafts</TabsTrigger>
                  <TabsTrigger value="mcp">MCP tools</TabsTrigger>
                </TabsList>
                <TabsContent value="connectors" className="mt-4">
                  <CapabilityMatrix connectors={list} health={healthMap} lastTests={lastTests} onOpen={setOpenName} />
                </TabsContent>
                <TabsContent value="queue" className="mt-4">
                  <QueuePanel webhook={d.webhook} />
                </TabsContent>
                <TabsContent value="notifications" className="mt-4">
                  <NotificationsPanel />
                </TabsContent>
                <TabsContent value="mcp" className="mt-4">
                  <McpPanel />
                </TabsContent>
              </Tabs>
            </>
          )
        }}
      </Query>
      {open ? (
        <ConnectorSheet
          key={open.name}
          connector={open}
          health={healthMap[open.name]}
          onClose={() => setOpenName(null)}
          onTested={(name, t) => setLastTests((s) => ({ ...s, [name]: t }))}
        />
      ) : null}
    </Page>
  )
}
