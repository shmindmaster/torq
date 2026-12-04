"use client"

import { zodResolver } from "@hookform/resolvers/zod"
import { useForm } from "react-hook-form"
import { z } from "zod"

import { FormRow, isHttpUrl, RouteError, Stat, StepFrame } from "@/components/onboarding/common"
import { StatusDot } from "@/components/shared/status-badge"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useApiMutation } from "@/lib/api/hooks"
import { errorText, maximoTestSchema, type Draft, type MaximoTest } from "@/lib/api/onboarding"
import { fmtDuration, fmtInt } from "@/lib/fmt"

const schema = z.object({
  base_url: z.string().trim().min(1, "Enter the Maximo base URL").refine(isHttpUrl, "Enter a full http or https address"),
  apikey: z.string(),
})
type Values = z.infer<typeof schema>

type TestBody = { base_url: string; apikey?: string }

function siteName(s: unknown): string {
  if (typeof s === "string") return s
  if (s && typeof s === "object") {
    const o = s as Record<string, unknown>
    const id = o.siteid ?? o.site ?? o.id
    if (typeof id === "string") return id
  }
  return String(s)
}

export function StepMaximo({
  draft,
  setDraft,
  result,
  setResult,
  onBack,
  onNext,
}: {
  draft: Draft
  setDraft: (fn: (d: Draft) => Draft) => void
  result: MaximoTest | null
  setResult: (r: MaximoTest | null) => void
  onBack: () => void
  onNext: () => void
}) {
  const mx = draft.connections.maximo
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { base_url: mx.base_url, apikey: mx.apikey ?? "" },
    mode: "onTouched",
  })
  const test = useApiMutation<TestBody, MaximoTest>("/onboarding/test-maximo", maximoTestSchema)
  const errors = form.formState.errors

  const submit = form.handleSubmit((v) => {
    setDraft((d) => ({ ...d, connections: { ...d.connections, maximo: { base_url: v.base_url, apikey: v.apikey || undefined } } }))
    setResult(null)
    test.mutate({ base_url: v.base_url, ...(v.apikey ? { apikey: v.apikey } : {}) }, { onSuccess: (r) => setResult(r) })
  })

  const ok = result?.ok === true
  const storerooms = result?.storerooms ?? []
  const sites = result?.sites ?? []

  return (
    <StepFrame
      index={1}
      title="Connect Maximo"
      description="Point the console at IBM Maximo. The test lists the sites and storerooms the agent can see, which the next step maps to SAP plants."
      onBack={onBack}
      onNext={onNext}
      nextDisabled={!ok}
      nextHint="Run a passing test to continue"
    >
      <form onSubmit={submit} className="grid gap-4 md:grid-cols-2" noValidate>
        <FormRow id="mx-url" label="Base URL" error={errors.base_url?.message} className="md:col-span-2">
          <Input id="mx-url" autoComplete="off" spellCheck={false} className="font-mono" {...form.register("base_url")} aria-invalid={Boolean(errors.base_url)} />
        </FormRow>
        <FormRow
          id="mx-key"
          label="API key (optional)"
          hint="Leave blank to use the console's own key. It applies only when the URL matches the configured address. The key is held in this page only and is never saved."
          className="md:col-span-2"
        >
          <Input id="mx-key" type="password" autoComplete="new-password" {...form.register("apikey")} />
        </FormRow>
        <div className="md:col-span-2">
          <Button type="submit" disabled={test.isPending}>
            {test.isPending ? <Spinner data-icon="inline-start" /> : null}
            {test.isPending ? "Testing" : "Test connection"}
          </Button>
        </div>
      </form>

      <RouteError error={test.error} />

      {result ? (
        <div className="space-y-4 rounded-lg border p-4" aria-live="polite">
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <span className="inline-flex items-center gap-2 font-medium">
              <StatusDot tone={ok ? "success" : "danger"} />
              {ok ? "Connected" : "Not connected"}
            </span>
            {result.mode ? <span className="text-muted-foreground">Mode {result.mode}</span> : null}
            <span className="tabular-nums text-muted-foreground">{fmtDuration(result.latency_ms)}</span>
          </div>
          {!ok ? <p className="text-sm text-red-600 dark:text-red-400">{errorText(result.error) || "The connection test failed."}</p> : null}
          {ok ? (
            <>
              <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
                <Stat label="Items" value={fmtInt(result.counts?.items)} />
                <Stat label="Inventory records" value={fmtInt(result.counts?.inventory)} />
                <Stat label="Work orders" value={fmtInt(result.counts?.work_orders)} />
                <Stat label="Transfers" value={fmtInt(result.counts?.transfers)} />
              </div>
              {sites.length > 0 ? (
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <span className="text-muted-foreground">Sites</span>
                  {sites.map((s) => (
                    <Badge key={siteName(s)} variant="outline" className="font-mono">
                      {siteName(s)}
                    </Badge>
                  ))}
                </div>
              ) : null}
              {storerooms.length > 0 ? (
                <div className="max-h-72 overflow-auto rounded-lg border">
                  <Table>
                    <TableHeader>
                      <TableRow>
                        <TableHead>Site</TableHead>
                        <TableHead>Storeroom</TableHead>
                        <TableHead>Description</TableHead>
                        <TableHead>Status</TableHead>
                      </TableRow>
                    </TableHeader>
                    <TableBody>
                      {storerooms.map((s, i) => (
                        <TableRow key={`${s.site ?? ""}-${s.storeroom ?? ""}-${i}`}>
                          <TableCell className="font-mono text-[0.8125rem]">{s.site ?? "n/a"}</TableCell>
                          <TableCell className="font-mono text-[0.8125rem]">{s.storeroom ?? "n/a"}</TableCell>
                          <TableCell>{s.description ?? ""}</TableCell>
                          <TableCell>{s.status ?? "n/a"}</TableCell>
                        </TableRow>
                      ))}
                    </TableBody>
                  </Table>
                </div>
              ) : null}
            </>
          ) : null}
        </div>
      ) : null}
    </StepFrame>
  )
}
