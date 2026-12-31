"use client"

import * as React from "react"
import Link from "next/link"
import { useParams } from "next/navigation"
import { ChevronLeftIcon } from "lucide-react"

import { AuditTimeline } from "@/components/proposals/audit-timeline"
import { ApprovalPanel } from "@/components/proposals/approval-panel"
import { PlaceStrip, TypeCell } from "@/components/proposals/badges"
import {
  ChainStrip,
  DocumentsPanel,
  EvidencePanel,
  LinkedRecords,
  PlannedPostings,
  PolicyCard,
  RecommendationPanel,
} from "@/components/proposals/detail-sections"
import { JobView } from "@/components/proposals/job-view"
import { TraceView } from "@/components/proposals/trace-view"
import { Query } from "@/components/shared/states"
import { CriticalityBadge, StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { fmtInt, fmtUsd } from "@/lib/fmt"
import { auditPath, auditSchema } from "@/lib/api/audit"
import { useApiQuery } from "@/lib/api/hooks"
import { proposalSchema, proposalsSchema, traceSchema, type Proposal } from "@/lib/api/proposals"

function Header({ p }: { p: Proposal }) {
  return (
    <div className="flex flex-col gap-2">
      <Link href="/proposals" className="inline-flex w-fit items-center gap-1 text-sm text-muted-foreground hover:text-foreground">
        <ChevronLeftIcon className="size-4" />
        Proposals
      </Link>
      <div className="flex flex-wrap items-end justify-between gap-x-8 gap-y-3">
        <div className="flex min-w-0 flex-col gap-2">
          <div className="flex flex-wrap items-center gap-3">
            <h1 className="text-2xl font-semibold tracking-tight">
              <Mono className="text-2xl">{p.item ?? p.id}</Mono>
            </h1>
            <StatusBadge status={p.status} />
            <CriticalityBadge value={p.criticality} />
            <Mono className="text-muted-foreground">{p.id}</Mono>
          </div>
          <p className="max-w-3xl text-sm text-muted-foreground">{p.description}</p>
          <div className="flex flex-wrap items-center gap-x-6 gap-y-1 text-sm">
            <TypeCell proposal={p} />
            <PlaceStrip proposal={p} />
            {p.qty != null ? (
              <span className="tabular-nums">
                {fmtInt(p.qty)} <span className="text-muted-foreground">{p.uom}</span>
              </span>
            ) : null}
          </div>
        </div>
        <div className="flex flex-col items-end">
          <span className="text-xs text-muted-foreground">Value</span>
          <span className="text-3xl font-semibold tabular-nums tracking-tight">{fmtUsd(p.value)}</span>
        </div>
      </div>
    </div>
  )
}

export function ProposalDetail() {
  const params = useParams<{ id: string }>()
  const id = decodeURIComponent(params.id)
  const [tab, setTab] = React.useState("overview")

  const q = useApiQuery(`/proposals/${id}`, proposalSchema, {
    refetchInterval: (query) => (query.state.data?.execution?.status === "running" ? 2000 : 15000),
  })
  const trace = useApiQuery(`/proposals/${id}/trace`, traceSchema, { enabled: tab === "trace", retry: false })
  const audit = useApiQuery(auditPath({ proposal: id, limit: 300 }), auditSchema, { refetchInterval: 15000 })
  // The list is only used to scale the risk meter to the highest score in view.
  const all = useApiQuery("/proposals", proposalsSchema)
  const maxRisk = Math.max(20, ...(all.data?.proposals ?? []).map((x) => x.risk?.score ?? 0))

  return (
    <div className="mx-auto flex w-full max-w-[1600px] flex-col gap-6 px-4 py-4 sm:px-6 sm:py-6">
      <Query q={q} skeleton={<Skeleton className="h-96 w-full" />}>
        {(p) => (
          <>
            <Header p={p} />
            <div className="grid items-start gap-6 xl:grid-cols-[minmax(0,1fr)_26rem]">
              <Tabs value={tab} onValueChange={setTab} className="min-w-0 gap-4">
                <TabsList className="max-w-full overflow-x-auto">
                  <TabsTrigger value="overview">Overview</TabsTrigger>
                  <TabsTrigger value="trace">Run trace</TabsTrigger>
                  <TabsTrigger value="audit">Audit{audit.data ? ` (${audit.data.events.filter((e) => e.event !== "http").length})` : ""}</TabsTrigger>
                </TabsList>
                <TabsContent value="overview" className="flex flex-col gap-6">
                  {p.job ? <JobView job={p.job} /> : null}
                  <RecommendationPanel p={p} />
                  {p.chain?.length ? <ChainStrip chain={p.chain} /> : null}
                  <EvidencePanel p={p} />
                  <PlannedPostings p={p} />
                </TabsContent>
                <TabsContent value="trace">
                  <TraceView q={trace} />
                </TabsContent>
                <TabsContent value="audit">
                  <AuditTimeline q={audit} proposalId={p.id} />
                </TabsContent>
              </Tabs>
              <div className="flex min-w-0 flex-col gap-6">
                <ApprovalPanel proposal={p} />
                <PolicyCard p={p} maxRisk={maxRisk} />
                <DocumentsPanel p={p} />
                <LinkedRecords p={p} />
              </div>
            </div>
          </>
        )}
      </Query>
    </div>
  )
}
