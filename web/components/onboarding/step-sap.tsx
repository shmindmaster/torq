"use client"

import { zodResolver } from "@hookform/resolvers/zod"
import { useForm } from "react-hook-form"
import { z } from "zod"

import { FormRow, isHttpUrl, RouteError, StepFrame } from "@/components/onboarding/common"
import { StatusDot } from "@/components/shared/status-badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { Spinner } from "@/components/ui/spinner"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useApiMutation } from "@/lib/api/hooks"
import { errorText, sapTestSchema, type Draft, type SapTest } from "@/lib/api/onboarding"
import { fmtDuration } from "@/lib/fmt"

const schema = z.object({
  base_url: z.string().trim().min(1, "Enter the SAP base URL").refine(isHttpUrl, "Enter a full http or https address"),
  client: z.string().trim().regex(/^\d{1,3}$/, "The client is a number of up to three digits"),
  mode: z.enum(["mock", "real"]),
  user: z.string(),
  password: z.string(),
})
type Values = z.infer<typeof schema>

type TestBody = { base_url: string; client: string; mode: "mock" | "real"; user?: string; password?: string }

export function StepSap({
  draft,
  setDraft,
  result,
  setResult,
  onNext,
}: {
  draft: Draft
  setDraft: (fn: (d: Draft) => Draft) => void
  result: SapTest | null
  setResult: (r: SapTest | null) => void
  onNext: () => void
}) {
  const sap = draft.connections.sap
  const form = useForm<Values>({
    resolver: zodResolver(schema),
    defaultValues: { base_url: sap.base_url, client: sap.client, mode: sap.mode, user: sap.user ?? "", password: sap.password ?? "" },
    mode: "onTouched",
  })
  const test = useApiMutation<TestBody, SapTest>("/onboarding/test-sap", sapTestSchema)
  const errors = form.formState.errors

  const submit = form.handleSubmit((v) => {
    setDraft((d) => ({
      ...d,
      connections: { ...d.connections, sap: { base_url: v.base_url, client: v.client, mode: v.mode, user: v.user || undefined, password: v.password || undefined } },
    }))
    setResult(null)
    test.mutate(
      { base_url: v.base_url, client: v.client, mode: v.mode, ...(v.user ? { user: v.user } : {}), ...(v.password ? { password: v.password } : {}) },
      { onSuccess: (r) => setResult(r) }
    )
  })

  const ok = result?.ok === true
  const resultError = result && !ok ? errorText(result.error) || result.detail || "The connection test failed." : ""

  return (
    <StepFrame
      index={0}
      title="Connect SAP"
      description="Point the console at the SAP S/4HANA system. The test reads the service catalogue and checks that the OData and RFC services the agent needs are there."
      onNext={onNext}
      nextDisabled={!ok}
      nextHint="Run a passing test to continue"
    >
      <form onSubmit={submit} className="grid gap-4 md:grid-cols-2" noValidate>
        <FormRow id="sap-url" label="Base URL" error={errors.base_url?.message} className="md:col-span-2">
          <Input id="sap-url" autoComplete="off" spellCheck={false} className="font-mono" {...form.register("base_url")} aria-invalid={Boolean(errors.base_url)} />
        </FormRow>
        <FormRow id="sap-client" label="Client" error={errors.client?.message}>
          <Input id="sap-client" inputMode="numeric" autoComplete="off" className="font-mono" {...form.register("client")} aria-invalid={Boolean(errors.client)} />
        </FormRow>
        <FormRow id="sap-mode" label="Mode" hint="Mock uses the built-in SAP simulator. Real calls the system at the URL above.">
          <NativeSelect id="sap-mode" className="w-full" {...form.register("mode")}>
            <NativeSelectOption value="mock">Mock</NativeSelectOption>
            <NativeSelectOption value="real">Real</NativeSelectOption>
          </NativeSelect>
        </FormRow>
        <FormRow id="sap-user" label="User (optional)" hint="Leave blank to use the console's own credentials. They apply only when the URL matches the configured address.">
          <Input id="sap-user" autoComplete="off" {...form.register("user")} />
        </FormRow>
        <FormRow id="sap-password" label="Password (optional)" hint="Held in this page only. It is never saved and is not sent when you save.">
          <Input id="sap-password" type="password" autoComplete="new-password" {...form.register("password")} />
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
        <div className="space-y-3 rounded-lg border p-4" aria-live="polite">
          <div className="flex flex-wrap items-center gap-3 text-sm">
            <span className="inline-flex items-center gap-2 font-medium">
              <StatusDot tone={ok ? "success" : "danger"} />
              {ok ? "Connected" : "Not connected"}
            </span>
            {result.mode ? <span className="text-muted-foreground">Mode {result.mode}</span> : null}
            <span className="tabular-nums text-muted-foreground">{fmtDuration(result.latency_ms)}</span>
            {result.base_url ? <span className="font-mono text-xs text-muted-foreground">{result.base_url}</span> : null}
          </div>
          {resultError ? <p className="text-sm text-red-600 dark:text-red-400">{resultError}</p> : null}
          {ok && result.detail ? <p className="text-sm text-muted-foreground">{result.detail}</p> : null}
          {(result.services ?? []).length > 0 ? (
            <div className="overflow-x-auto rounded-lg border">
              <Table>
                <TableHeader>
                  <TableRow>
                    <TableHead>Service</TableHead>
                    <TableHead>Protocol</TableHead>
                    <TableHead>Path</TableHead>
                    <TableHead>Found</TableHead>
                    <TableHead className="text-right">HTTP</TableHead>
                    <TableHead className="text-right">Time (ms)</TableHead>
                    <TableHead>Note</TableHead>
                  </TableRow>
                </TableHeader>
                <TableBody>
                  {(result.services ?? []).map((s) => (
                    <TableRow key={s.name}>
                      <TableCell className="font-mono text-[0.8125rem]">{s.name}</TableCell>
                      <TableCell>{s.protocol ?? "n/a"}</TableCell>
                      <TableCell className="font-mono text-xs text-muted-foreground">{s.path ?? "n/a"}</TableCell>
                      <TableCell>
                        <span className="inline-flex items-center gap-2">
                          <StatusDot tone={s.found ? "success" : "danger"} />
                          {s.found ? "Yes" : "No"}
                        </span>
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{String(s.status ?? "n/a")}</TableCell>
                      <TableCell className="text-right tabular-nums">{s.ms ?? "n/a"}</TableCell>
                      <TableCell className="text-muted-foreground">{s.note ?? ""}</TableCell>
                    </TableRow>
                  ))}
                </TableBody>
              </Table>
            </div>
          ) : null}
        </div>
      ) : null}
    </StepFrame>
  )
}
