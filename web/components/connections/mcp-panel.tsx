"use client"

import { ChartCard } from "@/components/analyze/tiles"
import { TextBlock } from "@/components/analyze/json-block"
import { Accordion, AccordionContent, AccordionItem, AccordionTrigger } from "@/components/ui/accordion"
import { Badge } from "@/components/ui/badge"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { MCP_SERVER, MCP_TOOLS } from "@/lib/api/connections"

export function McpPanel() {
  const reads = MCP_TOOLS.filter((t) => t.kind === "read").length
  const writes = MCP_TOOLS.length - reads
  return (
    <div className="grid gap-4 xl:grid-cols-3">
      <ChartCard className="xl:col-span-2" title="MCP tools" unit={`${reads} read, ${writes} gated write`}>
        <p className="text-sm text-muted-foreground">
          The {MCP_SERVER.title} server lets an MCP client such as Claude read proposals, items, execution traces, value and connector health. It has no tool that approves, rejects, executes, posts or reverses anything.
        </p>
        <Accordion type="multiple" className="rounded-lg border">
          {MCP_TOOLS.map((t) => (
            <AccordionItem key={t.name} value={t.name}>
              <AccordionTrigger className="px-3 hover:no-underline">
                <span className="flex min-w-0 flex-1 flex-wrap items-center gap-x-3 gap-y-1 pr-3">
                  <span className="font-mono text-[0.8125rem] font-medium">{t.name}</span>
                  <Badge variant={t.kind === "read" ? "outline" : "secondary"}>{t.kind === "read" ? "Read" : "Gated write"}</Badge>
                  <span className="min-w-0 truncate text-xs font-normal text-muted-foreground">{t.summary}</span>
                </span>
              </AccordionTrigger>
              <AccordionContent className="space-y-3 px-3">
                <p>{t.summary}</p>
                {t.inputs.length === 0 ? (
                  <p className="text-muted-foreground">Takes no input.</p>
                ) : (
                  <div className="overflow-x-auto rounded-lg border">
                    <Table>
                      <TableHeader>
                        <TableRow>
                          <TableHead>Input</TableHead>
                          <TableHead>Type</TableHead>
                          <TableHead>Notes</TableHead>
                        </TableRow>
                      </TableHeader>
                      <TableBody>
                        {t.inputs.map((i) => (
                          <TableRow key={i.name}>
                            <TableCell className="font-mono text-[0.8125rem]">{i.name}</TableCell>
                            <TableCell className="text-muted-foreground">{i.type}</TableCell>
                            <TableCell>{i.note}</TableCell>
                          </TableRow>
                        ))}
                      </TableBody>
                    </Table>
                  </div>
                )}
                {t.kind === "gated write" ? (
                  <p className="text-muted-foreground">
                    The only write. It refuses unless confirm is true, and it only appends to the scan queue. A person runs the queue from the Scan queue tab.
                  </p>
                ) : null}
              </AccordionContent>
            </AccordionItem>
          ))}
        </Accordion>
      </ChartCard>

      <ChartCard title="Server">
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 text-sm">
          <dt className="text-muted-foreground">Name</dt>
          <dd className="font-mono text-[0.8125rem]">{MCP_SERVER.name}</dd>
          <dt className="text-muted-foreground">Title</dt>
          <dd>{MCP_SERVER.title}</dd>
          <dt className="text-muted-foreground">Version</dt>
          <dd className="tabular-nums">{MCP_SERVER.version}</dd>
          <dt className="text-muted-foreground">Protocol</dt>
          <dd className="tabular-nums">{MCP_SERVER.protocol}</dd>
          <dt className="text-muted-foreground">Transport</dt>
          <dd>{MCP_SERVER.transport}</dd>
        </dl>
        <TextBlock title="Register with Claude Code" text={MCP_SERVER.register} contentClassName="max-h-24" />
        <p className="text-xs text-muted-foreground">
          Set LAB_RUNTIME, SAP_BASE_URL and MAXIMO_BASE_URL in the server environment. A real system also needs SAP_USER, SAP_PASSWORD and MAXIMO_APIKEY in the environment, never in the repository. Set MRO_MCP_READ_ONLY=1 to remove the request_scan tool.
        </p>
      </ChartCard>
    </div>
  )
}
