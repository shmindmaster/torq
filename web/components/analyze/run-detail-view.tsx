"use client"

import * as React from "react"
import Link from "next/link"
import { useParams } from "next/navigation"
import { ArrowLeftIcon, CheckCircle2Icon, CircleDotIcon, FileTextIcon, Undo2Icon, XCircleIcon, type LucideIcon } from "lucide-react"

import { runDurationMs } from "@/components/analyze/runs-view"
import { TextBlock, toJsonText } from "@/components/analyze/json-block"
import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { CriticalityBadge, StatusBadge } from "@/components/shared/status-badge"
import { DocNumber, Mono, SystemBadge } from "@/components/shared/system-badge"
import {
  ChainOfThought,
  ChainOfThoughtContent,
  ChainOfThoughtHeader,
  ChainOfThoughtStep,
} from "@/components/ai-elements/chain-of-thought"
import {
  Test,
  TestError,
  TestErrorMessage,
  TestResults,
  TestResultsHeader,
  TestResultsProgress,
  TestResultsSummary,
} from "@/components/ai-elements/test-results"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { ResizableHandle, ResizablePanel, ResizablePanelGroup } from "@/components/ui/resizable"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { runDetailSchema, snapshotText, stepDoc, type RunDetail, type RunStep } from "@/lib/api/analyze"
import { ApiError } from "@/lib/api/core"
import { useApiQuery } from "@/lib/api/hooks"
import { PROPOSAL_TYPES } from "@/lib/domain"
import { fmtDateTime, fmtDuration, fmtInt, fmtTime, fmtUsd, titleCase } from "@/lib/fmt"
import { auditHref, proposalHref } from "@/lib/links"

function safeDecode(s: string): string {
  try {
    return decodeURIComponent(s)
  } catch {
    return s
  }
}

function stepIcon(status: string | null | undefined): LucideIcon {
  switch ((status ?? "").toLowerCase()) {
    case "ok":
    case "completed":
    case "done":
      return CheckCircle2Icon
    case "failed":
    case "error":
      return XCircleIcon
    case "compensated":
      return Undo2Icon
    default:
      return CircleDotIcon
  }
}

function detailText(v: unknown): string {
  if (v === null || v === undefined || v === "") return ""
  return typeof v === "string" ? v : toJsonText(v)
}

function Fact({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <div className="min-w-0">
      <div className="text-xs text-muted-foreground">{label}</div>
      <div className="mt-0.5 truncate text-sm font-medium">{children}</div>
    </div>
  )
}

function SectionTitle({ children, count }: { children: React.ReactNode; count?: number }) {
  return (
    <h2 className="mb-2 flex items-baseline gap-2 text-sm font-medium">
      {children}
      {count !== undefined ? <span className="text-xs font-normal text-muted-foreground">{count}</span> : null}
    </h2>
  )
}

function StepTrace({ run }: { run: RunDetail }) {
  const steps = run.steps ?? []
  if (steps.length === 0) return <EmptyPanel title="No steps recorded" hint="This run has no step events in the audit log." />
  return (
    <ChainOfThought defaultOpen>
      <ChainOfThoughtHeader>
        {steps.length} {steps.length === 1 ? "step" : "steps"}, in the order they ran
      </ChainOfThoughtHeader>
      <ChainOfThoughtContent>
        {steps.map((s, i) => (
          <StepRow key={`${s.n ?? i}-${s.step ?? ""}`} step={s} index={i} />
        ))}
      </ChainOfThoughtContent>
    </ChainOfThought>
  )
}

function StepRow({ step, index }: { step: RunStep; index: number }) {
  const doc = stepDoc(step)
  const before = snapshotText(step.before)
  const after = snapshotText(step.after)
  const detail = detailText(step.detail)
  const failed = ["failed", "error"].includes((step.status ?? "").toLowerCase())
  return (
    <ChainOfThoughtStep
      icon={stepIcon(step.status)}
      status={failed ? "active" : "complete"}
      label={
        <span className="inline-flex flex-wrap items-center gap-2">
          <span className="font-medium text-foreground">
            {step.n ?? index + 1}. {titleCase(step.step ?? "step")}
          </span>
          <SystemBadge system={step.system} />
          <StatusBadge status={step.status} />
          {doc ? <DocNumber system={step.system} type={doc.type} number={doc.year ? `${doc.number}/${doc.year}` : doc.number} /> : null}
        </span>
      }
      description={
        <span className="flex flex-col gap-1">
          {step.action ? <span>{step.action}</span> : null}
          {detail ? <span className="whitespace-pre-wrap break-words">{detail}</span> : null}
          {step.ts ? <span>{fmtTime(step.ts)}</span> : null}
        </span>
      }
    >
      {before || after ? (
        <details className="group">
          <summary className="cursor-pointer text-xs text-muted-foreground hover:text-foreground">Before and after</summary>
          <div className="mt-2 grid gap-2 lg:grid-cols-2">
            {before ? <TextBlock title="Before" text={before} /> : null}
            {after ? <TextBlock title="After" text={after} /> : null}
          </div>
        </details>
      ) : null}
    </ChainOfThoughtStep>
  )
}

function Documents({ run }: { run: RunDetail }) {
  const docs = run.documents ?? []
  return (
    <section>
      <SectionTitle count={docs.length}>Documents posted</SectionTitle>
      {docs.length === 0 ? (
        <p className="text-sm text-muted-foreground">This run posted no SAP or Maximo documents.</p>
      ) : (
        <div className="overflow-x-auto rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>Document</TableHead>
                <TableHead>Year</TableHead>
                <TableHead>Step</TableHead>
                <TableHead>Status</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {docs.map((d, i) => (
                <TableRow key={`${d.system ?? ""}-${String(d.number ?? "")}-${i}`}>
                  <TableCell>
                    <DocNumber system={d.system} type={d.type} number={d.number} />
                  </TableCell>
                  <TableCell className="tabular-nums">{d.year ?? "n/a"}</TableCell>
                  <TableCell>{d.step ? titleCase(d.step) : "n/a"}</TableCell>
                  <TableCell>
                    <StatusBadge status={d.status} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      )}
    </section>
  )
}

function checkValue(v: unknown): string {
  if (v === null || v === undefined) return "none"
  return typeof v === "object" ? toJsonText(v) : String(v)
}

function Reconciliation({ run }: { run: RunDetail }) {
  const rec = run.reconcile
  if (!rec) {
    return (
      <section>
        <SectionTitle>Reconciliation</SectionTitle>
        <p className="text-sm text-muted-foreground">No reconciliation was recorded for this run.</p>
      </section>
    )
  }
  const checks = rec.checks ?? []
  const passed = checks.filter((c) => c.ok).length
  const failed = checks.length - passed
  return (
    <section>
      <SectionTitle count={checks.length}>Reconciliation checks</SectionTitle>
      <div className="mb-2 flex flex-wrap items-center gap-2 text-sm">
        <Badge variant={rec.ok ? "secondary" : "destructive"}>{rec.ok ? "Reconciled" : "Reconciliation failed"}</Badge>
        {rec.detail ? <span className="text-muted-foreground">{rec.detail}</span> : null}
      </div>
      {checks.length === 0 ? (
        <p className="text-sm text-muted-foreground">
          Check-level results are recorded on the last run of each proposal. This run has none.
        </p>
      ) : (
        <TestResults summary={{ passed, failed, skipped: 0, total: checks.length }}>
          <TestResultsHeader>
            <TestResultsSummary />
          </TestResultsHeader>
          <div className="space-y-3 p-4">
            <TestResultsProgress />
            <div className="divide-y rounded-md border">
              {checks.map((c, i) => (
                <div key={`${c.name ?? "check"}-${i}`}>
                  <Test
                    name={`${c.name ?? "Check"}: expected ${checkValue(c.expected)}, actual ${checkValue(c.actual)}`}
                    status={c.ok ? "passed" : "failed"}
                  />
                  {!c.ok ? (
                    <div className="px-4 pb-3">
                      <TestError>
                        <TestErrorMessage>
                          Expected {checkValue(c.expected)} but found {checkValue(c.actual)}.
                        </TestErrorMessage>
                      </TestError>
                    </div>
                  ) : null}
                </div>
              ))}
            </div>
          </div>
        </TestResults>
      )}
    </section>
  )
}

function Calls({ run }: { run: RunDetail }) {
  const calls = run.calls ?? []
  const failures = calls.filter((c) => Boolean(c.error))
  const failureText = failures
    .map((c) => `${c.ts ?? ""}  ${c.system ?? "?"}  ${c.protocol ?? ""}  ${c.operation ?? ""}  status ${String(c.status ?? "n/a")}  ${String(c.error_kind ?? "")}`.trimEnd())
    .join("\n")
  return (
    <section>
      <SectionTitle count={calls.length}>Calls to SAP and Maximo</SectionTitle>
      {calls.length === 0 ? (
        <p className="text-sm text-muted-foreground">No calls were recorded for this run.</p>
      ) : (
        <div className="space-y-3">
          <div className="max-h-80 overflow-auto rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Time</TableHead>
                  <TableHead>System</TableHead>
                  <TableHead>Protocol</TableHead>
                  <TableHead>Operation</TableHead>
                  <TableHead className="text-right">Status</TableHead>
                  <TableHead className="text-right">Time (ms)</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {calls.map((c, i) => (
                  <TableRow key={`${c.ts ?? ""}-${i}`} className={c.error ? "bg-red-500/5" : undefined}>
                    <TableCell className="whitespace-nowrap tabular-nums text-muted-foreground">{fmtTime(c.ts)}</TableCell>
                    <TableCell>
                      <SystemBadge system={c.system} />
                    </TableCell>
                    <TableCell className="text-muted-foreground">{c.protocol ?? "n/a"}</TableCell>
                    <TableCell className="font-mono text-[0.8125rem]">{c.operation ?? "n/a"}</TableCell>
                    <TableCell className="text-right tabular-nums">{String(c.status ?? "n/a")}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtInt(c.ms)}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
          {failures.length > 0 ? (
            <TextBlock title={`${failures.length} failed ${failures.length === 1 ? "call" : "calls"}`} text={failureText} variant="destructive" />
          ) : null}
        </div>
      )}
    </section>
  )
}

function Notes({ run }: { run: RunDetail }) {
  const notes = run.notes ?? []
  if (notes.length === 0) return null
  return (
    <section>
      <SectionTitle count={notes.length}>Notes</SectionTitle>
      <ul className="space-y-1.5 text-sm">
        {notes.map((n, i) => (
          <li key={`${n.event ?? "note"}-${i}`} className="flex flex-wrap items-baseline gap-2">
            <span className="tabular-nums text-xs text-muted-foreground">{fmtTime(n.ts)}</span>
            <span className="font-medium">{n.event ? titleCase(n.event) : "Note"}</span>
            <span className="text-muted-foreground">{detailText(n.detail)}</span>
          </li>
        ))}
      </ul>
    </section>
  )
}

function Decisions({ run }: { run: RunDetail }) {
  const decisions = run.proposal_info?.decisions ?? []
  if (decisions.length === 0) return null
  return (
    <section>
      <SectionTitle count={decisions.length}>Proposal decisions</SectionTitle>
      <TextBlock title="Decision history" text={toJsonText(decisions)} />
    </section>
  )
}

function Summary({ run }: { run: RunDetail }) {
  const dur = runDurationMs(run)
  return (
    <div className="grid grid-cols-2 gap-x-6 gap-y-3 rounded-lg border bg-card px-4 py-3 md:grid-cols-4 xl:grid-cols-8">
      <Fact label="Status">
        <span className="inline-flex items-center gap-1.5">
          <StatusBadge status={run.status} />
          {run.dry_run ? <Badge variant="outline">Dry run</Badge> : null}
        </span>
      </Fact>
      <Fact label="Type">{run.type ? (PROPOSAL_TYPES[run.type]?.label ?? titleCase(run.type)) : "n/a"}</Fact>
      <Fact label="Item">
        <Mono>{run.item || "n/a"}</Mono>
        {run.qty !== undefined && run.qty !== null ? <span className="ml-2 text-muted-foreground">qty {String(run.qty)}</span> : null}
      </Fact>
      <Fact label="Plants">{run.plants || "n/a"}</Fact>
      <Fact label="Criticality">
        <CriticalityBadge value={run.criticality} />
      </Fact>
      <Fact label="Value">{fmtUsd(run.value)}</Fact>
      <Fact label="Started">{fmtDateTime(run.started_at)}</Fact>
      <Fact label="Duration">{fmtDuration(dur)}</Fact>
      <Fact label="Actor">{run.actor || "n/a"}</Fact>
      <Fact label="Attempt">{run.attempt ?? "n/a"}</Fact>
      <Fact label="Calls">
        {fmtInt(run.http?.calls ?? 0)}
        {(run.http?.errors ?? 0) > 0 ? <span className="ml-1 text-red-600 dark:text-red-400">({run.http?.errors} failed)</span> : null}
      </Fact>
      <Fact label="Reversed">{run.compensated ? "Yes, steps were reversed" : "No"}</Fact>
    </div>
  )
}

export function RunDetailView() {
  const params = useParams<{ id: string }>()
  const id = safeDecode(params?.id ?? "")
  const q = useApiQuery(`/analyze/runs/${encodeURIComponent(id)}`, runDetailSchema, { enabled: id !== "" })

  if (q.isError && q.error instanceof ApiError && q.error.status === 404) {
    return (
      <Page title="Run not found">
        <EmptyPanel
          icon={<FileTextIcon className="size-6" />}
          title={`No run with id ${id}`}
          hint="It may have been removed from the audit log, or the link is wrong."
          action={
            <Button asChild size="sm" variant="outline">
              <Link href="/analyze/runs">
                <ArrowLeftIcon data-icon="inline-start" />
                Back to runs
              </Link>
            </Button>
          }
        />
      </Page>
    )
  }

  return (
    <Page
      wide
      title={`Run ${id}`}
      description="Step trace, documents, reconciliation and calls for one execution."
      actions={
        <>
          <Button asChild size="sm" variant="outline">
            <Link href="/analyze/runs">
              <ArrowLeftIcon data-icon="inline-start" />
              All runs
            </Link>
          </Button>
          {q.data?.proposal ? (
            <>
              <Button asChild size="sm" variant="outline">
                <Link href={proposalHref(q.data.proposal)}>Proposal {q.data.proposal}</Link>
              </Button>
              <Button asChild size="sm" variant="outline">
                <Link href={auditHref(q.data.proposal)}>Audit trail</Link>
              </Button>
            </>
          ) : null}
        </>
      }
    >
      <Query q={q}>
        {(run) => (
          <>
            <Summary run={run} />
            <div className="h-[calc(100vh-22rem)] min-h-[520px] overflow-hidden rounded-lg border">
              <ResizablePanelGroup orientation="horizontal">
                <ResizablePanel defaultSize="42%" minSize="25%">
                  <div className="h-full overflow-y-auto p-4">
                    <SectionTitle>Step trace</SectionTitle>
                    <StepTrace run={run} />
                  </div>
                </ResizablePanel>
                <ResizableHandle withHandle />
                <ResizablePanel defaultSize="58%" minSize="30%">
                  <div className="h-full space-y-6 overflow-y-auto p-4">
                    <Documents run={run} />
                    <Reconciliation run={run} />
                    <Calls run={run} />
                    <Notes run={run} />
                    <Decisions run={run} />
                  </div>
                </ResizablePanel>
              </ResizablePanelGroup>
            </div>
          </>
        )}
      </Query>
    </Page>
  )
}
