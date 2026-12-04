"use client"

import * as React from "react"
import { CheckCircle2Icon, PlayIcon, SaveIcon } from "lucide-react"
import { toast } from "sonner"

import { TextBlock, toJsonText } from "@/components/analyze/json-block"
import { RouteError, Stat, StepFrame } from "@/components/onboarding/common"
import { useApp } from "@/components/shell/providers"
import { Mono } from "@/components/shared/system-badge"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import {
  AlertDialog,
  AlertDialogAction,
  AlertDialogCancel,
  AlertDialogContent,
  AlertDialogDescription,
  AlertDialogFooter,
  AlertDialogHeader,
  AlertDialogTitle,
  AlertDialogTrigger,
} from "@/components/ui/alert-dialog"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Spinner } from "@/components/ui/spinner"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useApiMutation } from "@/lib/api/hooks"
import { draftBody, firstScanSchema, saveSchema, type Draft, type FirstScan, type SaveResult } from "@/lib/api/onboarding"
import { PROPOSAL_TYPES } from "@/lib/domain"
import { fmtDateTime, fmtInt, fmtPct, fmtUsd, titleCase } from "@/lib/fmt"

function FindingCard({ title, rows }: { title: string; rows: [string, React.ReactNode][] }) {
  return (
    <div className="rounded-lg border p-4">
      <h4 className="mb-2 text-sm font-medium">{title}</h4>
      <dl className="grid grid-cols-[1fr_auto] gap-x-4 gap-y-1 text-sm">
        {rows.map(([k, v]) => (
          <React.Fragment key={k}>
            <dt className="text-muted-foreground">{k}</dt>
            <dd className="text-right tabular-nums">{v}</dd>
          </React.Fragment>
        ))}
      </dl>
    </div>
  )
}

function short(v: unknown): string {
  if (v === null || v === undefined || v === "") return "none"
  const s = typeof v === "string" ? v : toJsonText(v)
  return s.length > 14 ? `${s.slice(0, 14)}...` : s
}

function ScanResult({ scan }: { scan: FirstScan }) {
  const f = scan.findings
  const pv = scan.projected_value
  const byType = Object.entries(scan.proposals?.by_type ?? {})
  const top = scan.top ?? []
  return (
    <div className="space-y-4" aria-live="polite">
      <Alert>
        <AlertTitle>Dry run: nothing was written</AlertTitle>
        <AlertDescription>
          This scan read SAP and Maximo only. No document was posted and no setting was saved.
          {scan.as_of ? ` Data as of ${fmtDateTime(scan.as_of)}.` : ""}
        </AlertDescription>
      </Alert>

      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label="Items scanned" value={fmtInt(scan.items)} />
        <Stat label="Stock positions" value={fmtInt(scan.positions)} />
        <Stat label="Proposals found" value={fmtInt(scan.proposals?.total)} />
        <Stat label="Projected value" value={fmtUsd(pv?.total)} tone="success" />
      </div>

      <div className="grid gap-3 md:grid-cols-2 xl:grid-cols-4">
        <FindingCard
          title="Duplicate items"
          rows={[
            ["Clusters", fmtInt(f?.duplicates?.clusters)],
            ["Need review", fmtInt(f?.duplicates?.review)],
            ["Duplicate items", fmtInt(f?.duplicates?.duplicate_items)],
            ["Value", fmtUsd(f?.duplicates?.value)],
          ]}
        />
        <FindingCard
          title="Shortages"
          rows={[
            ["Short positions", fmtInt(f?.shortages?.short_positions)],
            ["Transfers", fmtInt(f?.shortages?.transfers)],
            ["Requisitions", fmtInt(f?.shortages?.requisitions)],
            ["Covered in transit", fmtInt(f?.shortages?.covered_by_in_transit)],
          ]}
        />
        <FindingCard
          title="Excess and obsolete"
          rows={[
            ["Items", fmtInt(f?.eo?.items)],
            ["Positions", fmtInt(f?.eo?.positions)],
            ["Value", fmtUsd(f?.eo?.value)],
            ["Idle months", fmtInt(f?.eo?.idle_months)],
          ]}
        />
        <FindingCard title="Stock drift" rows={[["Items with drift", fmtInt(f?.drift?.items)]]} />
      </div>

      {(pv?.categories ?? []).length > 0 ? (
        <section className="space-y-2" aria-label="Projected value">
          <h3 className="text-sm font-medium">Projected value by category</h3>
          <div className="overflow-x-auto rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Category</TableHead>
                  <TableHead className="text-right">Proposals</TableHead>
                  <TableHead className="text-right">Value</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {(pv?.categories ?? []).map((c, i) => (
                  <TableRow key={`${c.key ?? "category"}-${i}`}>
                    <TableCell>{c.label ?? titleCase(c.key ?? "category")}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtInt(c.count)}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtUsd(c.value)}</TableCell>
                  </TableRow>
                ))}
                {pv?.requisition_spend ? (
                  <TableRow>
                    <TableCell className="text-muted-foreground">Requisition spend (not counted as value)</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtInt(pv.requisition_spend.count)}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtUsd(pv.requisition_spend.value)}</TableCell>
                  </TableRow>
                ) : null}
              </TableBody>
            </Table>
          </div>
          {pv?.basis ? <p className="text-xs text-muted-foreground">Basis: {pv.basis}</p> : null}
        </section>
      ) : null}

      {byType.length > 0 ? (
        <div className="flex flex-wrap items-center gap-2 text-sm">
          <span className="text-muted-foreground">Proposals by type</span>
          {byType.map(([t, n]) => (
            <Badge key={t} variant="secondary">
              {PROPOSAL_TYPES[t]?.label ?? titleCase(t)} {fmtInt(n)}
            </Badge>
          ))}
        </div>
      ) : null}

      {top.length > 0 ? (
        <section className="space-y-2" aria-label="Largest proposals">
          <h3 className="text-sm font-medium">Largest proposals</h3>
          <div className="overflow-x-auto rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Item</TableHead>
                  <TableHead>Type</TableHead>
                  <TableHead>Summary</TableHead>
                  <TableHead className="text-right">Value</TableHead>
                  <TableHead>Risk</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {top.map((t, i) => (
                  <TableRow key={`${t.item ?? "item"}-${i}`}>
                    <TableCell>
                      <Mono>{t.item ?? "n/a"}</Mono>
                    </TableCell>
                    <TableCell>{t.type ? (PROPOSAL_TYPES[t.type]?.label ?? titleCase(t.type)) : "n/a"}</TableCell>
                    <TableCell className="max-w-[32rem]">{t.summary ?? ""}</TableCell>
                    <TableCell className="text-right tabular-nums">{fmtUsd(t.value)}</TableCell>
                    <TableCell>{t.risk ?? "n/a"}</TableCell>
                  </TableRow>
                ))}
              </TableBody>
            </Table>
          </div>
        </section>
      ) : null}
    </div>
  )
}

function SaveResultView({ r }: { r: SaveResult }) {
  const files = Object.entries(r.files ?? {})
  return (
    <div className="space-y-3" aria-live="polite">
      <Alert>
        <CheckCircle2Icon className="size-4 text-emerald-600 dark:text-emerald-400" />
        <AlertTitle>Saved</AlertTitle>
        <AlertDescription>
          {r.saved_by ? `Saved by ${r.saved_by}` : "Saved"}
          {r.saved_at ? ` at ${fmtDateTime(r.saved_at)}` : ""}. The console now uses these settings.
        </AlertDescription>
      </Alert>
      {files.length > 0 ? (
        <div className="overflow-x-auto rounded-lg border">
          <Table>
            <TableHeader>
              <TableRow>
                <TableHead>File</TableHead>
                <TableHead>Written</TableHead>
                <TableHead>Before</TableHead>
                <TableHead>After</TableHead>
              </TableRow>
            </TableHeader>
            <TableBody>
              {files.map(([name, f]) => (
                <TableRow key={name}>
                  <TableCell className="font-mono text-[0.8125rem]">{name}</TableCell>
                  <TableCell>{f.written ? "Yes" : "Unchanged"}</TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground">{short(f.before)}</TableCell>
                  <TableCell className="font-mono text-xs text-muted-foreground">{short(f.after)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </div>
      ) : null}
      {r.changes ? <TextBlock title="What changed" text={toJsonText(r.changes)} /> : null}
    </div>
  )
}

export function StepScanSave({
  draft,
  saved,
  setSaved,
  onBack,
}: {
  draft: Draft
  saved: SaveResult | null
  setSaved: (r: SaveResult) => void
  onBack: () => void
}) {
  const { actor } = useApp()
  const [scan, setScan] = React.useState<FirstScan | null>(null)
  const [reviewed, setReviewed] = React.useState(false)
  const [policyOk, setPolicyOk] = React.useState(false)
  const [approver, setApprover] = React.useState(actor)

  const runScan = useApiMutation<{ draft: ReturnType<typeof draftBody> }, FirstScan>("/onboarding/first-scan", firstScanSchema)
  const save = useApiMutation<Record<string, unknown>, SaveResult>("/onboarding/save", saveSchema, ["/connectors", "/policy", "/proposals"])

  const policyKeys = Object.keys(draft.policy)
  const policyEdited = policyKeys.length > 0
  const materialCount = Object.keys(draft.material_map).length
  const canSave = scan !== null && reviewed && (!policyEdited || policyOk) && approver.trim() !== "" && saved === null

  function doSave() {
    save.mutate(
      { ...draftBody(draft, false), approver: approver.trim(), confirm_policy: policyEdited },
      {
        onSuccess: (r) => {
          setSaved(r)
          toast.success("Onboarding saved")
        },
        onError: (e) => toast.error(e.message),
      }
    )
  }

  return (
    <StepFrame
      index={5}
      title="Run a dry-run scan, then save"
      description="The dry run applies your draft to the live data and shows what the agent would find and the value it could release. Then review the draft and save it."
      onBack={saved ? undefined : onBack}
    >
      <Alert>
        <AlertTitle>Nothing is written until you press Save</AlertTitle>
        <AlertDescription>
          Steps 1 to 5 and the dry run only read data. Your draft lives in this page. If you leave without saving, it is lost and the console keeps its current settings.
        </AlertDescription>
      </Alert>

      <div>
        <Button onClick={() => runScan.mutate({ draft: draftBody(draft, true) }, { onSuccess: (r) => setScan(r) })} disabled={runScan.isPending}>
          {runScan.isPending ? <Spinner data-icon="inline-start" /> : <PlayIcon data-icon="inline-start" />}
          {runScan.isPending ? "Scanning" : scan ? "Run the dry run again" : "Run the dry-run scan"}
        </Button>
      </div>
      <RouteError error={runScan.error} />
      {scan ? <ScanResult scan={scan} /> : null}

      <section className="space-y-4 rounded-lg border p-4" aria-label="Review and save">
        <h3 className="text-base font-semibold">Review and save</h3>
        <dl className="grid grid-cols-[auto_1fr] gap-x-6 gap-y-1.5 text-sm">
          <dt className="text-muted-foreground">SAP</dt>
          <dd className="font-mono text-[0.8125rem]">
            {draft.connections.sap.base_url} client {draft.connections.sap.client}, {draft.connections.sap.mode}
          </dd>
          <dt className="text-muted-foreground">Maximo</dt>
          <dd className="font-mono text-[0.8125rem]">{draft.connections.maximo.base_url}</dd>
          <dt className="text-muted-foreground">Storeroom mappings</dt>
          <dd className="tabular-nums">{fmtInt(draft.mapping.length)}</dd>
          <dt className="text-muted-foreground">Material mappings</dt>
          <dd className="tabular-nums">
            {fmtInt(materialCount)}
            {draft.match_rate !== null ? `, match rate ${fmtPct(draft.match_rate * 100, 0)}` : ""}
          </dd>
          <dt className="text-muted-foreground">Policy settings changed</dt>
          <dd>{policyEdited ? policyKeys.map((k) => titleCase(k)).join(", ") : "None, the current policy stays"}</dd>
        </dl>
        <p className="text-sm text-muted-foreground">
          Saving writes these settings to the console&apos;s configuration files. Credentials you typed in steps 1 and 2 are not saved.
        </p>

        {saved ? (
          <SaveResultView r={saved} />
        ) : (
          <>
            {!scan ? <p className="text-sm text-muted-foreground">Run the dry-run scan first so you can see the effect of this draft.</p> : null}
            <div className="max-w-sm">
              <label htmlFor="save-approver" className="mb-1 block text-xs font-medium text-muted-foreground">
                Saved by
              </label>
              <Input id="save-approver" value={approver} onChange={(e) => setApprover(e.target.value)} autoComplete="off" />
            </div>
            <label className="flex items-start gap-2 text-sm">
              <input type="checkbox" className="mt-0.5 size-4 accent-[var(--primary)]" checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} />
              I have reviewed the connections, mappings, materials and dry-run result above.
            </label>
            {policyEdited ? (
              <label className="flex items-start gap-2 text-sm">
                <input type="checkbox" className="mt-0.5 size-4 accent-[var(--primary)]" checked={policyOk} onChange={(e) => setPolicyOk(e.target.checked)} />
                I confirm the policy changes from step 5. They change what the agent proposes and what it may approve.
              </label>
            ) : null}
            <RouteError error={save.error} />
            <AlertDialog>
              <AlertDialogTrigger asChild>
                <Button disabled={!canSave || save.isPending}>
                  {save.isPending ? <Spinner data-icon="inline-start" /> : <SaveIcon data-icon="inline-start" />}
                  {save.isPending ? "Saving" : "Save onboarding"}
                </Button>
              </AlertDialogTrigger>
              <AlertDialogContent>
                <AlertDialogHeader>
                  <AlertDialogTitle>Save these settings?</AlertDialogTitle>
                  <AlertDialogDescription>
                    This writes the connections, storeroom mapping, material mapping{policyEdited ? " and policy changes" : ""} to the console&apos;s configuration as {approver.trim() || "you"}. The change is recorded in the audit log.
                  </AlertDialogDescription>
                </AlertDialogHeader>
                <AlertDialogFooter>
                  <AlertDialogCancel>Cancel</AlertDialogCancel>
                  <AlertDialogAction onClick={doSave}>Save</AlertDialogAction>
                </AlertDialogFooter>
              </AlertDialogContent>
            </AlertDialog>
          </>
        )}
      </section>
    </StepFrame>
  )
}
