"use client"

import * as React from "react"
import Link from "next/link"
import { keepPreviousData, useQuery } from "@tanstack/react-query"
import { toast } from "sonner"
import { AlertTriangleIcon, CircleCheckIcon, OctagonXIcon, PlusIcon } from "lucide-react"

import { EvidenceChip } from "@/components/harmonize/evidence-chip"
import { useApp } from "@/components/shell/providers"
import { Mono } from "@/components/shared/system-badge"
import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { Dialog, DialogContent, DialogDescription, DialogFooter, DialogHeader, DialogTitle, DialogTrigger } from "@/components/ui/dialog"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Progress } from "@/components/ui/progress"
import { Spinner } from "@/components/ui/spinner"
import { apiPost } from "@/lib/api/core"
import { useApiMutation } from "@/lib/api/hooks"
import { checkResult, requestResult, type CheckResult, type MaterialDraft, type RequestResult } from "@/lib/api/harmonize"
import { fmtInt } from "@/lib/fmt"
import { cn } from "@/lib/utils"

const EMPTY: MaterialDraft = { description: "", manufacturer: "", mpn: "", unspsc: "" }

const FIELDS: { key: keyof MaterialDraft; label: string; placeholder: string }[] = [
  { key: "description", label: "Description", placeholder: "BEARING 25X52X15 2RS" },
  { key: "manufacturer", label: "Manufacturer", placeholder: "SKF" },
  { key: "mpn", label: "Manufacturer part number (MPN)", placeholder: "6205-2RSH" },
  { key: "unspsc", label: "UNSPSC", placeholder: "31171504" },
]

function DecisionBanner({ result, pending }: { result: CheckResult; pending: boolean }) {
  const d = result.decision
  const cfg =
    d === "block"
      ? { icon: <OctagonXIcon />, title: "Blocked: this part already exists", cls: "border-red-500/40 bg-red-500/5" }
      : d === "warn"
        ? { icon: <AlertTriangleIcon />, title: "Warning: possible duplicate, steward review needed", cls: "border-amber-500/40 bg-amber-500/5" }
        : { icon: <CircleCheckIcon />, title: "Clear: no matching material found", cls: "border-emerald-500/40 bg-emerald-500/5" }
  return (
    <Alert className={cn(cfg.cls, pending && "opacity-70")} role="status">
      {cfg.icon}
      <AlertTitle className="font-semibold">{cfg.title}</AlertTitle>
      <AlertDescription>
        <ul className="mt-1 list-disc space-y-0.5 pl-4">
          {(result.reasons ?? []).map((r, i) => (
            <li key={i}>{r}</li>
          ))}
        </ul>
      </AlertDescription>
    </Alert>
  )
}

/** The create gate: checks a new material request against the item master while the requester types. */
export function NewMaterialDialog({ trigger }: { trigger?: React.ReactNode }) {
  const { actor } = useApp()
  const [open, setOpen] = React.useState(false)
  const [draft, setDraft] = React.useState<MaterialDraft>(EMPTY)
  const [debounced, setDebounced] = React.useState<MaterialDraft>(EMPTY)

  React.useEffect(() => {
    const t = setTimeout(() => setDebounced(draft), 300)
    return () => clearTimeout(t)
  }, [draft])

  const hasDescription = draft.description.trim().length > 0
  const check = useQuery({
    queryKey: ["api-post", "/personas/steward/check", debounced],
    queryFn: () => apiPost("/personas/steward/check", debounced, checkResult),
    enabled: open && debounced.description.trim().length > 0,
    placeholderData: keepPreviousData,
    staleTime: 0,
  })

  const submit = useApiMutation<MaterialDraft & { person: string }, RequestResult>("/personas/steward/request", requestResult, ["/personas/steward", "/harmonize"])

  const settling = draft !== debounced || check.isFetching
  const result = hasDescription ? check.data : undefined
  const blocked = result?.decision === "block"
  const canSubmit = !!result && !blocked && !settling && !submit.isPending && hasDescription

  function onSubmit() {
    submit.mutate(
      { ...draft, person: actor },
      {
        onSuccess: (r) => {
          if (r.submitted) {
            toast.success(`Request ${r.request ?? ""} sent`, {
              description: r.state === "steward_review" ? "Sent to the data steward for review." : "Cleared: the material can be created.",
            })
            setOpen(false)
            setDraft(EMPTY)
            setDebounced(EMPTY)
          } else {
            toast.error("Not submitted", { description: r.use_instead ? `Use existing material ${r.use_instead} instead.` : "The request was blocked." })
          }
        },
        onError: (e) => toast.error("Could not submit the request", { description: e.message }),
      }
    )
  }

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        {trigger ?? (
          <Button>
            <PlusIcon data-icon="inline-start" />
            New material
          </Button>
        )}
      </DialogTrigger>
      <DialogContent className="max-h-[92vh] overflow-y-auto sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>New material request</DialogTitle>
          <DialogDescription>
            The gate checks the item master as you type. Nothing is created or written until you submit, and a blocked request cannot be submitted.
          </DialogDescription>
        </DialogHeader>

        <div className="grid gap-3 sm:grid-cols-2">
          {FIELDS.map((f) => (
            <div key={f.key} className={cn("flex flex-col gap-1.5", f.key === "description" && "sm:col-span-2")}>
              <Label htmlFor={`nm-${f.key}`}>{f.label}</Label>
              <Input
                id={`nm-${f.key}`}
                value={draft[f.key]}
                placeholder={f.placeholder}
                onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.value }))}
                autoComplete="off"
              />
            </div>
          ))}
        </div>

        <div className="flex min-h-24 flex-col gap-3" aria-live="polite">
          {!hasDescription ? (
            <p className="rounded-lg border border-dashed px-3 py-6 text-center text-sm text-muted-foreground">Type a description to run the check.</p>
          ) : check.isError && !result ? (
            <Alert variant="destructive">
              <AlertTriangleIcon />
              <AlertTitle>The check could not run</AlertTitle>
              <AlertDescription>{check.error.message}</AlertDescription>
            </Alert>
          ) : result ? (
            <>
              <DecisionBanner result={result} pending={settling} />
              {(result.matches ?? []).length ? (
                <div className="overflow-hidden rounded-lg border">
                  <div className="grid grid-cols-[minmax(0,1.2fr)_120px_minmax(0,1.6fr)_72px] gap-3 border-b bg-muted/50 px-3 py-1.5 text-xs font-medium uppercase tracking-wide text-muted-foreground">
                    <span>Existing item</span>
                    <span>Match</span>
                    <span>Evidence</span>
                    <span className="text-right">On hand</span>
                  </div>
                  <ul className="divide-y">
                    {(result.matches ?? []).map((m) => (
                      <li key={m.itemnum} className="grid grid-cols-[minmax(0,1.2fr)_120px_minmax(0,1.6fr)_72px] items-center gap-3 px-3 py-2">
                        <div className="min-w-0">
                          <Mono>{m.itemnum}</Mono>
                          <div className="truncate text-xs text-muted-foreground" title={m.description ?? ""}>
                            {m.description}
                          </div>
                          {result.use_instead === m.itemnum ? (
                            <Button asChild size="xs" variant="outline" className="mt-1">
                              <Link href={`/records/inventory/${encodeURIComponent(m.itemnum)}`}>Use instead</Link>
                            </Button>
                          ) : null}
                        </div>
                        <div className="flex items-center gap-2">
                          <Progress value={Math.round((m.score ?? 0) * 100)} className="h-1.5 flex-1" aria-label={`Match score ${m.score ?? 0}`} />
                          <span className="font-mono text-xs tabular-nums">{(m.score ?? 0).toFixed(2)}</span>
                        </div>
                        <div className="flex flex-wrap gap-1">
                          {(m.evidence ?? []).map((e, i) => (
                            <EvidenceChip key={i} evidence={e} />
                          ))}
                        </div>
                        <div className="text-right font-mono text-sm tabular-nums">{fmtInt(m.on_hand)}</div>
                      </li>
                    ))}
                  </ul>
                </div>
              ) : null}
            </>
          ) : (
            <div className="flex items-center gap-2 px-1 py-6 text-sm text-muted-foreground">
              <Spinner /> Checking the item master
            </div>
          )}
        </div>

        <DialogFooter>
          <span className="mr-auto self-center text-xs text-muted-foreground">
            {settling && hasDescription ? "Checking" : `Requested by ${actor}`}
          </span>
          <Button variant="outline" onClick={() => setOpen(false)}>
            Cancel
          </Button>
          <Button onClick={onSubmit} disabled={!canSubmit}>
            {submit.isPending ? <Spinner data-icon="inline-start" /> : null}
            Submit request
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
