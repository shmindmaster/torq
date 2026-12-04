"use client"

import * as React from "react"
import { InfoIcon, RefreshCwIcon } from "lucide-react"

import { confPct, RouteError, Stat, StepFrame } from "@/components/onboarding/common"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { NativeSelect, NativeSelectOption } from "@/components/ui/native-select"
import { Popover, PopoverContent, PopoverTrigger } from "@/components/ui/popover"
import { Progress } from "@/components/ui/progress"
import { Spinner } from "@/components/ui/spinner"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { useApiMutation } from "@/lib/api/hooks"
import {
  authConnections,
  mappingSchema,
  type Draft,
  type MappingResult,
  type MappingRow,
  type MappingSuggestion,
} from "@/lib/api/onboarding"
import { fmtInt } from "@/lib/fmt"

type Body = { connections: ReturnType<typeof authConnections> }

const UNMAPPED = ""
const rowKey = (r: MappingRow) => `${r.site}|${r.storeroom}`
const pairValue = (p: { plant?: string | number | null; sloc?: string | number | null }) => `${String(p.plant ?? "")}|${String(p.sloc ?? "")}`
const pairLabel = (v: string) => v.replace("|", " / ")

type Option = { value: string; label: string }

function optionsFor(row: MappingRow, locations: NonNullable<MappingResult["locations"]>): Option[] {
  const seen = new Set<string>()
  const out: Option[] = []
  const add = (value: string, label: string) => {
    if (!value || value === "|" || seen.has(value)) return
    seen.add(value)
    out.push({ value, label })
  }
  if (row.suggestion) add(pairValue(row.suggestion), `${pairLabel(pairValue(row.suggestion))} (suggested)`)
  for (const a of row.alternatives ?? []) add(pairValue(a), `${pairLabel(pairValue(a))} (alternative)`)
  if (row.current) add(pairValue(row.current), `${pairLabel(pairValue(row.current))} (configured)`)
  for (const l of locations) add(pairValue(l), `${pairLabel(pairValue(l))}${l.label ? `, ${l.label}` : ""}`)
  return out
}

function Signals({ s }: { s: MappingSuggestion }) {
  const signals = s.signals ?? []
  return (
    <Popover>
      <PopoverTrigger asChild>
        <Button size="icon-xs" variant="ghost" aria-label="Why this suggestion">
          <InfoIcon />
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-96">
        <div className="mb-2 text-sm font-medium">Evidence for {pairLabel(pairValue(s))}</div>
        {signals.length === 0 ? (
          <p className="text-sm text-muted-foreground">No signals were reported.</p>
        ) : (
          <ul className="space-y-2">
            {signals.map((g, i) => (
              <li key={`${g.signal ?? "signal"}-${i}`} className="text-sm">
                <div className="flex items-baseline justify-between gap-3">
                  <span className="font-medium">{g.signal ?? "Signal"}</span>
                  <span className="tabular-nums text-xs text-muted-foreground">weight {g.weight ?? "n/a"}</span>
                </div>
                {g.why ? <div className="text-xs text-muted-foreground">{g.why}</div> : null}
              </li>
            ))}
          </ul>
        )}
      </PopoverContent>
    </Popover>
  )
}

export function StepMapping({
  active,
  draft,
  setDraft,
  onBack,
  onNext,
}: {
  active: boolean
  draft: Draft
  setDraft: (fn: (d: Draft) => Draft) => void
  onBack: () => void
  onNext: () => void
}) {
  const [result, setResult] = React.useState<MappingResult | null>(null)
  const [choices, setChoices] = React.useState<Record<string, string>>({})
  const asked = React.useRef(false)
  const { mutate, isPending, error } = useApiMutation<Body, MappingResult>("/onboarding/mapping/suggest", mappingSchema)
  const connections = draft.connections

  const suggest = React.useCallback(() => {
    asked.current = true
    mutate(
      { connections: authConnections(connections) },
      {
        onSuccess: (r) => {
          setResult(r)
          setChoices((prev) => {
            const next = { ...prev }
            for (const row of r.rows) {
              const k = rowKey(row)
              if (next[k] === undefined) next[k] = row.current ? pairValue(row.current) : row.suggestion ? pairValue(row.suggestion) : UNMAPPED
            }
            return next
          })
        },
      }
    )
  }, [mutate, connections])

  React.useEffect(() => {
    if (active && !asked.current) suggest()
  }, [active, suggest])

  const rows = result?.rows ?? []
  const locations = result?.locations ?? []
  const mapped = rows.filter((r) => (choices[rowKey(r)] ?? UNMAPPED) !== UNMAPPED).length

  function confirm() {
    setDraft((d) => ({
      ...d,
      mapping: rows
        .map((r) => ({ r, v: choices[rowKey(r)] ?? UNMAPPED }))
        .filter((x) => x.v !== UNMAPPED)
        .map(({ r, v }) => {
          const [plant = "", sloc = ""] = v.split("|")
          return { site: r.site, storeroom: r.storeroom, plant, sloc }
        }),
    }))
    onNext()
  }

  return (
    <StepFrame
      index={2}
      title="Map plants and storage locations"
      description="Each Maximo storeroom needs the SAP plant and storage location it mirrors. The console suggests a match and shows the evidence behind it. Change any row you disagree with."
      onBack={onBack}
      onNext={confirm}
      nextLabel="Confirm mapping and continue"
      nextDisabled={!result || mapped === 0}
      nextHint="Map at least one storeroom"
    >
      <div className="flex flex-wrap items-center gap-3">
        <Button variant="outline" size="sm" onClick={suggest} disabled={isPending}>
          {isPending ? <Spinner data-icon="inline-start" /> : <RefreshCwIcon data-icon="inline-start" />}
          {result ? "Suggest again" : "Suggest mapping"}
        </Button>
        {result ? (
          <span className="text-sm text-muted-foreground">
            {fmtInt(mapped)} of {fmtInt(rows.length)} storerooms mapped
          </span>
        ) : null}
      </div>

      <RouteError error={error} />

      {result ? (
        <>
          <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
            <Stat label="Storerooms" value={fmtInt(rows.length)} />
            <Stat label="Mapped" value={fmtInt(mapped)} tone={mapped === rows.length ? "success" : undefined} />
            <Stat label="Unmapped" value={fmtInt(rows.length - mapped)} tone={rows.length - mapped > 0 ? "danger" : undefined} />
            <Stat label="SAP locations" value={fmtInt(locations.length)} />
          </div>
          <div className="overflow-x-auto rounded-lg border">
            <Table>
              <TableHeader>
                <TableRow>
                  <TableHead>Maximo storeroom</TableHead>
                  <TableHead className="text-right">Items</TableHead>
                  <TableHead>Configured</TableHead>
                  <TableHead>Suggestion</TableHead>
                  <TableHead>Confidence</TableHead>
                  <TableHead>Map to (plant / location)</TableHead>
                </TableRow>
              </TableHeader>
              <TableBody>
                {rows.map((r) => {
                  const k = rowKey(r)
                  const s = r.suggestion
                  const pct = confPct(s?.confidence)
                  return (
                    <TableRow key={k}>
                      <TableCell>
                        <div className="font-mono text-[0.8125rem] font-medium">{r.storeroom}</div>
                        <div className="text-xs text-muted-foreground">Site {r.site}</div>
                      </TableCell>
                      <TableCell className="text-right tabular-nums">{fmtInt(r.items)}</TableCell>
                      <TableCell className="font-mono text-[0.8125rem]">{r.current ? pairLabel(pairValue(r.current)) : <span className="text-muted-foreground">none</span>}</TableCell>
                      <TableCell>
                        {s ? (
                          <span className="inline-flex items-center gap-1">
                            <span className="font-mono text-[0.8125rem]">{pairLabel(pairValue(s))}</span>
                            <Signals s={s} />
                          </span>
                        ) : (
                          <span className="text-muted-foreground">No suggestion</span>
                        )}
                      </TableCell>
                      <TableCell>
                        {s ? (
                          <div className="flex w-36 items-center gap-2">
                            <Progress value={pct} className="h-1.5" aria-label={`Confidence ${Math.round(pct)} percent`} />
                            <span className="w-10 text-right text-xs tabular-nums">{Math.round(pct)}%</span>
                            {s.level ? <Badge variant="outline">{s.level}</Badge> : null}
                          </div>
                        ) : (
                          <span className="text-muted-foreground">n/a</span>
                        )}
                      </TableCell>
                      <TableCell>
                        <NativeSelect
                          size="sm"
                          className="w-full min-w-48"
                          aria-label={`Map ${r.storeroom} to`}
                          value={choices[k] ?? UNMAPPED}
                          onChange={(e) => setChoices((c) => ({ ...c, [k]: e.target.value }))}
                        >
                          <NativeSelectOption value={UNMAPPED}>Not mapped</NativeSelectOption>
                          {optionsFor(r, locations).map((o) => (
                            <NativeSelectOption key={o.value} value={o.value}>
                              {o.label}
                            </NativeSelectOption>
                          ))}
                        </NativeSelect>
                      </TableCell>
                    </TableRow>
                  )
                })}
              </TableBody>
            </Table>
          </div>
        </>
      ) : null}
    </StepFrame>
  )
}
