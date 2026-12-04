"use client"

import * as React from "react"
import { PlayIcon } from "lucide-react"

import { confPct, RouteError, Stat, StepFrame } from "@/components/onboarding/common"
import { DataGrid, gridColumns } from "@/components/shared/data-grid"
import { Mono } from "@/components/shared/system-badge"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Progress } from "@/components/ui/progress"
import { Spinner } from "@/components/ui/spinner"
import { Textarea } from "@/components/ui/textarea"
import { useApiMutation } from "@/lib/api/hooks"
import {
  authConnections,
  materialsSchema,
  unmatchedLabel,
  valueText,
  type Draft,
  type MaterialsResult,
} from "@/lib/api/onboarding"
import { fmtInt, titleCase } from "@/lib/fmt"

type Body = { connections: ReturnType<typeof authConnections>; import?: string }
type Row = MaterialsResult["rows"][number]

const h = gridColumns<Row>()
const columns = h.columns([
  h.accessor((r) => r.item, { id: "item", header: "Maximo item", cell: ({ row }) => <Mono className="font-medium">{row.original.item}</Mono> }),
  h.accessor((r) => r.description ?? "", { id: "description", header: "Description", cell: ({ row }) => <span className="block max-w-[26rem] truncate">{row.original.description || "n/a"}</span> }),
  h.accessor((r) => r.material ?? "", {
    id: "material",
    header: "SAP material",
    cell: ({ row }) => (row.original.material ? <Mono>{row.original.material}</Mono> : <span className="text-muted-foreground">Unmatched</span>),
  }),
  h.accessor((r) => r.method ?? "", { id: "method", header: "Method", cell: ({ row }) => <Badge variant="outline">{titleCase(row.original.method ?? "none")}</Badge> }),
  h.accessor((r) => r.confidence ?? 0, { id: "confidence", header: "Confidence", cell: ({ row }) => <span className="tabular-nums">{Math.round(confPct(row.original.confidence))}%</span> }),
  h.accessor((r) => r.note ?? "", { id: "note", header: "Note", cell: ({ row }) => <span className="text-muted-foreground">{row.original.note ?? ""}</span> }),
])

export function StepMaterials({
  draft,
  setDraft,
  onBack,
  onNext,
}: {
  draft: Draft
  setDraft: (fn: (d: Draft) => Draft) => void
  onBack: () => void
  onNext: () => void
}) {
  const [csv, setCsv] = React.useState("")
  const [result, setResult] = React.useState<MaterialsResult | null>(null)
  const match = useApiMutation<Body, MaterialsResult>("/onboarding/materials/match", materialsSchema)

  function run() {
    const body: Body = { connections: authConnections(draft.connections) }
    if (csv.trim()) body.import = csv
    match.mutate(body, { onSuccess: (r) => setResult(r) })
  }

  function accept() {
    if (!result) return
    setDraft((d) => ({ ...d, material_map: result.material_map ?? {}, match_rate: result.summary?.match_rate ?? null }))
    onNext()
  }

  const sum = result?.summary
  const ratePct = Math.round((sum?.match_rate ?? 0) * 100)
  const methods = Object.entries(sum?.by_method ?? {})
  const unmatched = result?.unmatched ?? []
  const importErrors = result?.import_errors ?? []

  return (
    <StepFrame
      index={3}
      title="Match materials"
      description="Maximo items need a SAP material number before a transfer can be posted. The console matches by configured mapping, exact number and normalised description. You can add your own pairs below."
      onBack={onBack}
      onNext={accept}
      nextDisabled={!result}
      nextHint="Run the match to continue"
    >
      <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
        <div>
          <label htmlFor="mat-csv" className="mb-1 block text-xs font-medium text-muted-foreground">
            Optional import: one pair per line, Maximo item then SAP material, separated by a comma
          </label>
          <Textarea id="mat-csv" value={csv} onChange={(e) => setCsv(e.target.value)} rows={5} spellCheck={false} className="font-mono text-[0.8125rem]" />
          <p className="mt-1 text-xs text-muted-foreground">Imported pairs take priority over automatic matches for this draft only.</p>
        </div>
        <div className="flex items-end">
          <Button onClick={run} disabled={match.isPending}>
            {match.isPending ? <Spinner data-icon="inline-start" /> : <PlayIcon data-icon="inline-start" />}
            {match.isPending ? "Matching" : result ? "Match again" : "Match materials"}
          </Button>
        </div>
      </div>

      <RouteError error={match.error} />

      {result ? (
        <div className="space-y-4" aria-live="polite">
          <div className="rounded-lg border p-4">
            <div className="mb-2 flex items-baseline justify-between gap-3">
              <span className="text-sm font-medium">Match rate</span>
              <span className="text-2xl font-semibold tabular-nums">{ratePct}%</span>
            </div>
            <Progress value={ratePct} className="h-2" aria-label={`Match rate ${ratePct} percent`} />
            <div className="mt-3 flex flex-wrap items-center gap-2 text-sm">
              {methods.map(([m, n]) => (
                <Badge key={m} variant="secondary">
                  {titleCase(m)} {fmtInt(n)}
                </Badge>
              ))}
              {result.imported !== undefined && result.imported !== null ? <Badge variant="outline">Imported {fmtInt(result.imported)}</Badge> : null}
              {result.sap_materials !== undefined && result.sap_materials !== null ? <span className="text-muted-foreground">{fmtInt(result.sap_materials)} SAP materials searched</span> : null}
            </div>
          </div>

          <div className="grid grid-cols-3 gap-3">
            <Stat label="Items" value={fmtInt(sum?.total)} />
            <Stat label="Matched" value={fmtInt(sum?.matched)} tone="success" />
            <Stat label="Unmatched" value={fmtInt(unmatched.length)} tone={unmatched.length > 0 ? "danger" : undefined} />
          </div>

          {importErrors.length > 0 ? (
            <div role="alert" className="rounded-md border border-red-500/30 bg-red-500/5 p-3 text-sm">
              <div className="mb-1 font-medium text-red-700 dark:text-red-300">{importErrors.length} import {importErrors.length === 1 ? "line was" : "lines were"} skipped</div>
              <ul className="list-inside list-disc text-muted-foreground">
                {importErrors.slice(0, 10).map((e, i) => (
                  <li key={i}>{valueText(e)}</li>
                ))}
              </ul>
            </div>
          ) : null}

          {unmatched.length > 0 ? (
            <details className="rounded-lg border p-3">
              <summary className="cursor-pointer text-sm font-medium">Unmatched items ({unmatched.length})</summary>
              <ul className="mt-2 max-h-48 space-y-1 overflow-auto font-mono text-xs text-muted-foreground">
                {unmatched.map((u, i) => (
                  <li key={i}>{unmatchedLabel(u)}</li>
                ))}
              </ul>
            </details>
          ) : null}

          <DataGrid
            data={result.rows}
            columns={columns}
            getRowId={(r) => r.item}
            pageSize={10}
            searchPlaceholder="Search items"
            searchText={(r) => `${r.item} ${r.description ?? ""} ${r.material ?? ""}`}
            facets={[{ id: "method", label: "Method", value: (r) => r.method, display: titleCase }]}
            initialSort={[{ id: "confidence", desc: false }]}
            dense
          />
        </div>
      ) : null}
    </StepFrame>
  )
}
