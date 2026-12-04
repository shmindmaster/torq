"use client"

import * as React from "react"
import { PlayIcon } from "lucide-react"

import { LabeledSelect } from "@/components/analyze/controls"
import { TextBlock, toJsonText } from "@/components/analyze/json-block"
import { HealthCell, type LastTest } from "@/components/connections/matrix"
import { maskDeep } from "@/components/connections/mask"
import { SystemBadge } from "@/components/shared/system-badge"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Sheet, SheetContent, SheetDescription, SheetHeader, SheetTitle } from "@/components/ui/sheet"
import { Spinner } from "@/components/ui/spinner"
import { useApiMutation } from "@/lib/api/hooks"
import {
  CAPABILITY_KINDS,
  opsOf,
  testErrorText,
  testResultSchema,
  type CapabilityKind,
  type CapabilityOp,
  type Connector,
  type ConnectorHealth,
  type TestResult,
} from "@/lib/api/connections"
import { fmtDateTime, fmtDuration } from "@/lib/fmt"

type TestBody = { operation: string; params: Record<string, unknown> }

function TestOutcome({ result }: { result: TestResult }) {
  const err = testErrorText(result.error)
  return (
    <div className="mt-2 space-y-2 rounded-lg border bg-muted/30 p-3">
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <Badge variant={result.ok ? "secondary" : "destructive"}>{result.ok ? "Call succeeded" : "Call failed"}</Badge>
        <span className="tabular-nums text-muted-foreground">{fmtDuration(result.latency_ms)}</span>
      </div>
      {err ? <p className="text-sm text-red-600 dark:text-red-400">{err}</p> : null}
      {result.request !== undefined && result.request !== null ? (
        <TextBlock title="Request" text={toJsonText(maskDeep(result.request))} />
      ) : null}
      {result.response !== undefined && result.response !== null ? (
        <TextBlock title="Response" text={toJsonText(maskDeep(result.response))} />
      ) : null}
    </div>
  )
}

function ReadTest({ connector, op, onTested }: { connector: Connector; op: CapabilityOp; onTested: (t: LastTest) => void }) {
  const test = useApiMutation<TestBody, TestResult>(`/connectors/${encodeURIComponent(connector.name)}/test`, testResultSchema, ["/connectors/health"])
  const params = op.example ?? {}
  return (
    <div>
      <div className="flex flex-wrap items-center gap-2">
        <Button
          size="xs"
          variant="outline"
          disabled={test.isPending}
          onClick={() =>
            test.mutate(
              { operation: op.name, params },
              {
                onSuccess: (r) =>
                  onTested({ operation: op.name, ok: r.ok === true, latency_ms: r.latency_ms ?? null, at: new Date().toISOString() }),
                onError: () => onTested({ operation: op.name, ok: false, latency_ms: null, at: new Date().toISOString() }),
              }
            )
          }
        >
          {test.isPending ? <Spinner data-icon="inline-start" /> : <PlayIcon data-icon="inline-start" />}
          Test
        </Button>
        {Object.keys(params).length > 0 ? (
          <span className="font-mono text-xs text-muted-foreground">{JSON.stringify(maskDeep(params))}</span>
        ) : (
          <span className="text-xs text-muted-foreground">No parameters</span>
        )}
      </div>
      {test.isError ? <p className="mt-2 text-sm text-red-600 dark:text-red-400">{test.error.message}</p> : null}
      {test.data ? <TestOutcome result={test.data} /> : null}
    </div>
  )
}

function OpRow({ connector, op, kind, onTested }: { connector: Connector; op: CapabilityOp; kind: CapabilityKind; onTested: (t: LastTest) => void }) {
  const params = Object.entries(op.params ?? {})
  const required = new Set(op.required ?? [])
  return (
    <li className="rounded-lg border p-3">
      <div className="flex flex-wrap items-center gap-2">
        <span className="font-mono text-[0.8125rem] font-medium">{op.name}</span>
        {op.group ? <Badge variant="outline">{op.group}</Badge> : null}
      </div>
      {op.summary ? <p className="mt-1 text-sm text-muted-foreground">{op.summary}</p> : null}
      {params.length > 0 ? (
        <dl className="mt-2 grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
          {params.map(([k, v]) => (
            <React.Fragment key={k}>
              <dt className="font-mono">
                {k}
                {required.has(k) ? <span className="text-red-600 dark:text-red-400">*</span> : null}
              </dt>
              <dd className="text-muted-foreground">{v}</dd>
            </React.Fragment>
          ))}
        </dl>
      ) : null}
      {kind === "reads" ? (
        <div className="mt-3">
          <ReadTest connector={connector} op={op} onTested={onTested} />
        </div>
      ) : null}
      {kind === "writes" ? (
        <div className="mt-3 space-y-1 text-xs text-muted-foreground">
          <p>
            Reversal: <span className="font-mono text-foreground">{op.reversal ?? "none"}</span>
          </p>
          <p>This page does not run writes. Test calls are read-only so nothing changes in SAP or Maximo.</p>
        </div>
      ) : null}
      {kind === "reversals" ? (
        <div className="mt-3 space-y-1 text-xs text-muted-foreground">
          {(op.reverses ?? []).length > 0 ? (
            <p>
              Undoes: <span className="font-mono text-foreground">{(op.reverses ?? []).join(", ")}</span>
            </p>
          ) : null}
          <p>This page does not run reversals. Test calls are read-only.</p>
        </div>
      ) : null}
      {kind === "triggers" ? <p className="mt-3 text-xs text-muted-foreground">Started by the source system, not by this page.</p> : null}
    </li>
  )
}

function SamplePayloads({ connector }: { connector: Connector }) {
  const samples = connector.samples ?? {}
  const keys = Object.keys(samples)
  const [pick, setPick] = React.useState(keys[0] ?? "")
  if (keys.length === 0) return <p className="text-sm text-muted-foreground">This connector publishes no sample payloads.</p>
  const s = samples[pick] ?? samples[keys[0]!]
  return (
    <div className="space-y-3">
      <LabeledSelect label="Operation" value={pick} onChange={setPick} options={keys.map((k) => ({ value: k, label: k }))} className="w-64" />
      <p className="text-xs text-muted-foreground">Credential values are masked to their last four characters.</p>
      {s?.request ? <TextBlock title="Request" text={toJsonText(maskDeep(s.request))} /> : null}
      {s?.response ? <TextBlock title="Response" text={toJsonText(maskDeep(s.response))} /> : null}
    </div>
  )
}

export function ConnectorSheet({
  connector,
  health,
  onClose,
  onTested,
}: {
  connector: Connector
  health: ConnectorHealth | undefined
  onClose: () => void
  onTested: (name: string, t: LastTest) => void
}) {
  const err = health?.last_error
  return (
    <Sheet open onOpenChange={(o) => (o ? undefined : onClose())}>
      <SheetContent side="right" className="w-full sm:max-w-2xl">
        <SheetHeader>
          <SheetTitle className="flex items-center gap-2">
            <span className="font-mono">{connector.name}</span>
            <SystemBadge system={connector.system} />
          </SheetTitle>
          <SheetDescription>{connector.description ?? "Connector"}</SheetDescription>
        </SheetHeader>
        <div className="flex-1 space-y-6 overflow-y-auto px-4 pb-6">
          <section>
            <h3 className="mb-2 text-sm font-medium">Health</h3>
            <HealthCell health={health} />
            {health?.checked_at ? <p className="mt-1 text-xs text-muted-foreground">Checked {fmtDateTime(health.checked_at)}</p> : null}
            {err ? (
              <TextBlock
                className="mt-2"
                variant="destructive"
                title="Last error"
                text={toJsonText(maskDeep(err))}
              />
            ) : null}
            {connector.auth_mode ? <p className="mt-2 text-xs text-muted-foreground">Authentication: {connector.auth_mode}</p> : null}
          </section>

          {CAPABILITY_KINDS.map((k) => {
            const ops = opsOf(connector, k.key)
            if (ops.length === 0) return null
            return (
              <section key={k.key}>
                <h3 className="mb-2 text-sm font-medium">
                  {k.label} <span className="ml-1 text-xs font-normal text-muted-foreground">{ops.length}</span>
                </h3>
                <ul className="space-y-2">
                  {ops.map((o) => (
                    <OpRow key={o.name} connector={connector} op={o} kind={k.key} onTested={(t) => onTested(connector.name, t)} />
                  ))}
                </ul>
              </section>
            )
          })}

          <section>
            <h3 className="mb-2 text-sm font-medium">Sample payloads</h3>
            <SamplePayloads connector={connector} />
          </section>

          {(connector.problems ?? []).length > 0 ? (
            <section>
              <h3 className="mb-2 text-sm font-medium">Open problems</h3>
              <TextBlock title="Reported by the connector" text={toJsonText(connector.problems)} variant="destructive" />
            </section>
          ) : null}
        </div>
      </SheetContent>
    </Sheet>
  )
}
