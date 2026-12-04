"use client"

import NumberFlow from "@number-flow/react"
import { useQuery } from "@tanstack/react-query"
import { FileTextIcon, MailIcon, ScrollTextIcon, TagIcon } from "lucide-react"

import { EmptyPanel, ErrorPanel, Query } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { SystemBadge } from "@/components/shared/system-badge"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { useApiQuery } from "@/lib/api/hooks"
import { proposalNotifications, type LiveSnapshot, type LiveStock } from "@/lib/api/live"
import { cn } from "@/lib/utils"
import type { LiveChainNode } from "@/lib/api/live"

function StockTable({ rows }: { rows: LiveStock[] }) {
  if (!rows.length) return <EmptyPanel title="No stock rows" hint="This proposal type has no balances to compare." className="py-8" />
  return (
    <div className="overflow-hidden rounded-lg border">
      <table className="w-full text-sm">
        <thead className="bg-muted/50 text-xs uppercase tracking-wide text-muted-foreground">
          <tr>
            <th className="px-3 py-2 text-left font-medium">System</th>
            <th className="px-3 py-2 text-left font-medium">Item and place</th>
            <th className="px-3 py-2 text-right font-medium">Before</th>
            <th className="px-3 py-2 text-right font-medium">Now</th>
            <th className="px-3 py-2 text-right font-medium">Change</th>
          </tr>
        </thead>
        <tbody className="divide-y">
          {rows.map((r, i) => (
            <tr key={`${r.system}-${r.item}-${r.location}-${i}`}>
              <td className="px-3 py-2 align-top">
                <SystemBadge system={r.system} />
              </td>
              <td className="px-3 py-2">
                <div className="font-mono text-[0.8125rem]">{r.item}</div>
                <div className="text-xs text-muted-foreground">
                  {r.label} <span className="font-mono">({r.location})</span>
                  {r.role ? <span> · {r.role}</span> : null}
                </div>
              </td>
              <td className="px-3 py-2 text-right text-lg tabular-nums text-muted-foreground">{r.before === null || r.before === undefined ? "n/a" : r.before}</td>
              <td className="px-3 py-2 text-right text-lg font-semibold tabular-nums">
                {r.now === null || r.now === undefined ? "n/a" : <NumberFlow value={r.now} />}
              </td>
              <td
                className={cn(
                  "px-3 py-2 text-right text-lg font-semibold tabular-nums",
                  (r.delta ?? 0) > 0 ? "text-emerald-600 dark:text-emerald-400" : (r.delta ?? 0) < 0 ? "text-red-600 dark:text-red-400" : "text-muted-foreground"
                )}
              >
                {r.delta === null || r.delta === undefined ? "n/a" : <NumberFlow value={r.delta} format={{ signDisplay: "exceptZero" }} />}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

function HtmlFrame({ id, file, title, version }: { id: string; file: string; title: string; version: string }) {
  const q = useQuery({
    queryKey: ["api-html", id, file, version],
    queryFn: async ({ signal }) => {
      const res = await fetch(`/api/docs/${encodeURIComponent(id)}/${file}`, { cache: "no-store", signal })
      if (res.status === 404) return null
      if (!res.ok) throw new Error(`Request failed (${res.status})`)
      return res.text()
    },
    retry: false,
  })
  return (
    <section className="flex flex-col gap-2">
      <h3 className="flex items-center gap-2 text-sm font-semibold">
        {file.startsWith("label") ? <TagIcon className="size-4" /> : <FileTextIcon className="size-4" />}
        {title}
      </h3>
      {q.isPending ? (
        <Skeleton className="h-64 w-full" />
      ) : q.isError ? (
        <ErrorPanel error={q.error} onRetry={() => q.refetch()} className="py-6" />
      ) : q.data === null ? (
        <EmptyPanel title="Not written yet" hint="The printable document is created when a real execution posts its documents. A dry run does not write one." className="py-8" />
      ) : (
        <iframe title={title} sandbox="" srcDoc={q.data} className="h-[26rem] w-full rounded-lg border bg-white" />
      )}
    </section>
  )
}

function Notifications({ id }: { id: string }) {
  const q = useApiQuery(`/proposals/${encodeURIComponent(id)}`, proposalNotifications)
  return (
    <div className="flex flex-col gap-3">
      <Alert>
        <MailIcon />
        <AlertTitle>Draft, never sent</AlertTitle>
        <AlertDescription>The agent writes these mails as drafts after a transfer posts. It has no way to send them. A person reviews and sends from their own mailbox.</AlertDescription>
      </Alert>
      <Query
        q={q}
        isEmpty={(d) => (d.execution?.notifications ?? []).length === 0}
        empty={<EmptyPanel icon={<ScrollTextIcon className="size-6" />} title="No drafts yet" hint="Drafted notifications appear after a real execution completes." className="py-8" />}
      >
        {(d) => (
          <ul className="flex flex-col gap-3">
            {(d.execution?.notifications ?? []).map((n, i) => (
              <li key={i} className="overflow-hidden rounded-lg border">
                <div className="flex flex-wrap items-center justify-between gap-2 border-b bg-muted/40 px-3 py-2">
                  <div className="min-w-0">
                    <div className="truncate text-sm font-medium">{n.subject ?? "(no subject)"}</div>
                    <div className="truncate text-xs text-muted-foreground">
                      To {Array.isArray(n.to) ? n.to.join(", ") : n.to}
                      {n.cc && (Array.isArray(n.cc) ? n.cc.length : n.cc) ? ` · Cc ${Array.isArray(n.cc) ? n.cc.join(", ") : n.cc}` : ""}
                      {n.role ? ` · ${n.role}` : ""}
                    </div>
                  </div>
                  <StatusBadge status="skipped" label={n.status ?? "draft - not sent"} />
                </div>
                <pre className="max-h-56 overflow-auto whitespace-pre-wrap break-words p-3 font-mono text-xs leading-relaxed">{n.body}</pre>
              </li>
            ))}
          </ul>
        )}
      </Query>
    </div>
  )
}

function ChainList({ nodes }: { nodes: LiveChainNode[] }) {
  return (
    <ul className="divide-y rounded-lg border" aria-label="Document chain">
      {nodes.map((n) => (
        <li key={n.id} className="flex items-center gap-3 px-3 py-2">
          <span className="min-w-28 text-sm font-medium">{n.label ?? n.id}</span>
          {n.system ? <SystemBadge system={n.system} /> : null}
          <span className={cn("ml-auto font-mono text-sm tabular-nums", n.doc ? "" : "text-muted-foreground")}>{n.doc ? String(n.doc) : "no document"}</span>
          <StatusBadge status={n.state} />
        </li>
      ))}
    </ul>
  )
}

export function RightPane({ id, snap }: { id: string; snap: LiveSnapshot }) {
  const version = `${snap.run.state}-${snap.run.finished_at ?? ""}-${snap.run.attempt ?? 0}`
  const done = snap.run.state === "completed" || snap.run.state === "compensated"
  return (
    <Tabs defaultValue="stock" className="h-full gap-0">
      <div className="border-b px-3 py-2">
        <TabsList>
          <TabsTrigger value="stock">Stock</TabsTrigger>
          <TabsTrigger value="docs">Documents</TabsTrigger>
          <TabsTrigger value="mail">Notifications</TabsTrigger>
        </TabsList>
      </div>
      <div className="min-h-0 flex-1 overflow-auto p-3">
        <TabsContent value="stock" className="flex flex-col gap-3">
          <p className="text-sm text-muted-foreground">Balances read live from both systems. Before is taken at the pre-check; now updates as postings land.</p>
          <StockTable rows={snap.stock ?? []} />
          {(snap.chain ?? []).length ? (
            <div className="flex flex-col gap-2">
              <h3 className="text-sm font-semibold">Document chain</h3>
              <ChainList nodes={snap.chain ?? []} />
            </div>
          ) : null}
        </TabsContent>
        <TabsContent value="docs" className="flex flex-col gap-5">
          <HtmlFrame id={id} file="delivery_note.html" title="Delivery note" version={version} />
          <HtmlFrame id={id} file="label.html" title="Shipping label" version={version} />
          {!done ? <p className="text-xs text-muted-foreground">Documents are written once the run completes.</p> : null}
        </TabsContent>
        <TabsContent value="mail">
          <Notifications id={id} />
        </TabsContent>
      </div>
    </Tabs>
  )
}
