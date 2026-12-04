"use client"

import * as React from "react"
import Link from "next/link"
import { useParams } from "next/navigation"
import NumberFlow from "@number-flow/react"
import { useQueryClient } from "@tanstack/react-query"
import { ActivityIcon, ArrowLeftIcon, ExternalLinkIcon } from "lucide-react"

import { ChainStrip } from "@/components/live/chain-strip"
import { RightPane } from "@/components/live/right-pane"
import { RunControls } from "@/components/live/run-controls"
import { StepTimeline } from "@/components/live/step-timeline"
import { Abbr } from "@/components/shared/abbr"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable"
import { useApiQuery } from "@/lib/api/hooks"
import { isNotFound, liveSnapshot, type LiveSnapshot } from "@/lib/api/live"
import { fmtDuration, fmtInt, fmtUsd } from "@/lib/fmt"
import { auditHref, proposalHref } from "@/lib/links"

const DONE = new Set(["completed", "failed", "compensated", "dry_run"])

/** Seconds since the run was seen running, or the console's own final elapsed time once it finished. */
function Elapsed({ run }: { run: LiveSnapshot["run"] }) {
  const running = run.state === "running"
  const [secs, setSecs] = React.useState(0)
  React.useEffect(() => {
    if (!running) return
    const t = setInterval(() => setSecs((s) => s + 1), 1000)
    return () => clearInterval(t)
  }, [running])
  const value = running ? secs : (run.elapsed_s ?? 0)
  return (
    <div className="flex items-baseline gap-1">
      <span className="text-3xl font-semibold tabular-nums">
        <NumberFlow value={value} />
      </span>
      <span className="text-sm text-muted-foreground">s</span>
    </div>
  )
}

function Header({ snap }: { snap: LiveSnapshot }) {
  const run = snap.run
  const callMs = snap.steps.reduce((a, s) => a + (s.latency_ms ?? 0), 0)
  const calls = snap.steps.reduce((a, s) => a + (s.calls ?? 0), 0)
  return (
    <div className="flex flex-col gap-4 rounded-lg border p-4">
      <div className="flex flex-wrap items-center gap-x-8 gap-y-3">
        <div className="flex flex-col gap-1">
          <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Run state</span>
          <div className="flex items-center gap-2">
            <StatusBadge status={run.state} className="px-2.5 py-1 text-sm" />
            {run.dry_run === true ? <Badge variant="outline">Dry run</Badge> : run.dry_run === false ? <Badge variant="outline">{snap.modes?.sap === "real" || snap.modes?.maximo === "real" ? "Real posting" : "Mock posting"}</Badge> : null}
          </div>
        </div>
        <div className="flex flex-col gap-1">
          <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Elapsed</span>
          <Elapsed key={run.started_at ?? "none"} run={run} />
        </div>
        <div className="flex flex-col gap-1">
          <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Calls</span>
          <span className="text-3xl font-semibold tabular-nums">{fmtInt(calls)}</span>
          <span className="text-xs text-muted-foreground">{fmtDuration(callMs)} in calls</span>
        </div>
        <div className="flex flex-col gap-1">
          <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">
            <Abbr term="XBLNR" /> reference
          </span>
          <Mono className="text-base font-semibold">{run.xblnr ?? "n/a"}</Mono>
          <span className="text-xs text-muted-foreground">
            Attempt {run.attempt ?? 0}
            {run.by ? ` by ${run.by}` : ""}
          </span>
        </div>
        <div className="ml-auto flex flex-col items-end gap-1 text-right">
          <span className="text-xs font-medium uppercase tracking-wide text-muted-foreground">Proposal</span>
          <span className="text-sm">
            {snap.proposal.item ? <Mono>{snap.proposal.item}</Mono> : null} {snap.proposal.qty !== null && snap.proposal.qty !== undefined ? `x ${snap.proposal.qty}` : ""}
          </span>
          <span className="text-xs text-muted-foreground">{snap.proposal.value !== null && snap.proposal.value !== undefined ? fmtUsd(snap.proposal.value, true) : ""}</span>
        </div>
      </div>
      {run.error ? (
        <Alert variant="destructive">
          <AlertTitle>The run reported an error</AlertTitle>
          <AlertDescription>{run.error}</AlertDescription>
        </Alert>
      ) : null}
      {(snap.chain ?? []).length ? <ChainStrip nodes={snap.chain ?? []} /> : null}
    </div>
  )
}

function Body({ id, snap, onStarted }: { id: string; snap: LiveSnapshot; onStarted: () => void }) {
  const qc = useQueryClient()
  const state = snap.run.state
  React.useEffect(() => {
    if (!DONE.has(state)) return
    qc.invalidateQueries({
      predicate: (q) => {
        const k = q.queryKey[1]
        return typeof k === "string" && (k.startsWith("/proposals") || k === "/live")
      },
    })
  }, [state, qc])

  return (
    <div className="flex flex-col gap-4">
      <Header snap={snap} />
      <ResizablePanelGroup orientation="horizontal" className="h-[calc(100vh-22rem)] min-h-[34rem] rounded-lg border">
        <ResizablePanel defaultSize="56%" minSize="35%">
          <div className="flex h-full flex-col">
            <RunControls id={id} snap={snap} onStarted={onStarted} />
            <div className="flex items-center justify-between px-3 pt-3 pb-1">
              <h2 className="text-sm font-semibold">Steps ({snap.steps.length})</h2>
              <span className="text-xs text-muted-foreground">Forward steps, then any failure and its reversals</span>
            </div>
            <div className="min-h-0 flex-1 overflow-auto px-3 pb-3">
              {snap.steps.length ? <StepTimeline steps={snap.steps} /> : <EmptyPanel title="No steps yet" hint="Press Run to start. Steps appear here as they post." className="py-10" />}
            </div>
          </div>
        </ResizablePanel>
        <ResizableHandle withHandle />
        <ResizablePanel defaultSize="44%" minSize="28%">
          <RightPane id={id} snap={snap} />
        </ResizablePanel>
      </ResizablePanelGroup>
    </div>
  )
}

export function MissionControl() {
  const params = useParams<{ id: string }>()
  const id = decodeURIComponent(String(params.id ?? ""))
  const watchUntil = React.useRef(0)
  const q = useApiQuery(`/live/${encodeURIComponent(id)}`, liveSnapshot, {
    refetchInterval: (query) => {
      const d = query.state.data
      if (!d) return false
      const ms = d.polling?.interval_ms ?? 700
      const active = d.run.state === "running" || Date.now() < watchUntil.current
      return d.polling?.done === false && active ? ms : false
    },
  })
  const unavailable = q.isError && isNotFound(q.error)

  const onStarted = React.useCallback(() => {
    watchUntil.current = Date.now() + 20_000
    q.refetch()
  }, [q])

  return (
    <Page
      wide
      title={`Mission control ${id}`}
      description={
        <>
          Live view of one execution: the numbered steps posting to SAP and Maximo, the <Abbr term="PO" /> to <Abbr term="INVUSE" /> document chain, and stock before and now.
        </>
      }
      actions={
        <>
          <Button asChild variant="outline">
            <Link href="/live">
              <ArrowLeftIcon data-icon="inline-start" />
              All runs
            </Link>
          </Button>
          <Button asChild variant="outline">
            <Link href={proposalHref(id)}>
              Proposal
              <ExternalLinkIcon data-icon="inline-end" />
            </Link>
          </Button>
          <Button asChild variant="outline">
            <Link href={auditHref(id)}>Audit trail</Link>
          </Button>
        </>
      }
    >
      {unavailable ? (
        <EmptyPanel
          icon={<ActivityIcon className="size-6" />}
          title="This run is not available"
          hint="The console did not serve /api/live/{id}: either the proposal does not exist or this console build has no live execution routes."
        />
      ) : (
        <Query q={q}>{(d) => <Body id={id} snap={d} onStarted={onStarted} />}</Query>
      )}
    </Page>
  )
}
