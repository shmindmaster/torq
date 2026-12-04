"use client"

import * as React from "react"
import { toast } from "sonner"
import { PlayIcon, ZapIcon } from "lucide-react"

import { useApp } from "@/components/shell/providers"
import { AlertDialog, AlertDialogAction, AlertDialogCancel, AlertDialogContent, AlertDialogDescription, AlertDialogFooter, AlertDialogHeader, AlertDialogTitle } from "@/components/ui/alert-dialog"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Input } from "@/components/ui/input"
import { Label } from "@/components/ui/label"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Spinner } from "@/components/ui/spinner"
import { Switch } from "@/components/ui/switch"
import { useApiMutation, useApiQuery } from "@/lib/api/hooks"
import {
  faultStatus,
  injectResult,
  INJECT_CHOICES,
  runStarted,
  type FaultStatus,
  type InjectResult,
  type LiveSnapshot,
  type RunBody,
  type RunStarted,
} from "@/lib/api/live"

const PACES = [
  { value: "0", label: "No pause" },
  { value: "700", label: "Demo pace, 0.7 s a call" },
  { value: "1500", label: "Slow, 1.5 s a call" },
]

export function RunControls({ id, snap, onStarted }: { id: string; snap: LiveSnapshot; onStarted: () => void }) {
  const { actor } = useApp()
  const [dry, setDry] = React.useState(true)
  const [pace, setPace] = React.useState("700")
  const [reason, setReason] = React.useState("")
  const [confirmOpen, setConfirmOpen] = React.useState(false)
  const [inject, setInject] = React.useState(false)
  const [choice, setChoice] = React.useState("maximo:complete")
  const [sapArmed, setSapArmed] = React.useState<string | null>(null)

  const modes = snap.modes
  const real = modes?.sap === "real" || modes?.maximo === "real"
  const running = snap.run.state === "running"
  const canRun = snap.can_run === true && !running

  const fault = useApiQuery("/demo/fault", faultStatus, { retry: false })
  const run = useApiMutation<RunBody, RunStarted>(`/live/${encodeURIComponent(id)}/run`, runStarted, ["/live", "/proposals"])
  const armMaximo = useApiMutation<{ op: string; approver: string }, FaultStatus>("/demo/fault", faultStatus, ["/demo"])
  const armSap = useApiMutation<{ system: string; op: string }, InjectResult>(`/live/${encodeURIComponent(id)}/inject`, injectResult, [])

  function start(confirmReal: boolean) {
    const body: RunBody = { approver: actor, dry_run: dry, pace_ms: Number(pace), reason: reason.trim() || undefined }
    if (!dry && confirmReal) body.confirm_real = true
    run.mutate(body, {
      onSuccess: () => {
        onStarted()
        toast.success(dry ? "Dry run started" : "Execution started", { description: "Watch the steps post in order." })
      },
      onError: (e) => toast.error("Could not start the run", { description: e.message }),
    })
  }

  function onRunClick() {
    if (dry) start(false)
    else setConfirmOpen(true)
  }

  const sel = INJECT_CHOICES.find((c) => c.value === choice) ?? INJECT_CHOICES[0]
  const selDisabled = (sel.system === "sap" ? modes?.sap : modes?.maximo) === "real"

  function arm() {
    if (sel.system === "maximo") {
      armMaximo.mutate(
        { op: sel.op, approver: actor },
        {
          onSuccess: (r) => toast.warning(r.label || "Failure armed", { description: "The next real execution will fail at this call so compensation shows." }),
          onError: (e) => toast.error("Could not arm the failure", { description: e.message }),
        }
      )
    } else {
      armSap.mutate(
        { system: "sap", op: sel.op },
        {
          onSuccess: () => {
            setSapArmed(`DEMO FAULT: the next SAP ${sel.op} call fails`)
            toast.warning("Failure armed", { description: "The next SAP call of this kind fails once." })
          },
          onError: (e) => toast.error("Could not arm the failure", { description: e.message }),
        }
      )
    }
  }

  const armedLabel = fault.data?.label || sapArmed

  return (
    <div className="flex flex-col gap-3 border-b p-3">
      <div className="flex flex-wrap items-center gap-x-4 gap-y-2">
        <Button onClick={onRunClick} disabled={!canRun || run.isPending} variant={dry ? "default" : "destructive"}>
          {run.isPending || running ? <Spinner data-icon="inline-start" /> : <PlayIcon data-icon="inline-start" />}
          {running ? "Running" : dry ? "Run dry run" : "Post for real"}
        </Button>
        <div className="flex items-center gap-2">
          <Switch id="lv-dry" checked={dry} onCheckedChange={setDry} disabled={running} />
          <Label htmlFor="lv-dry">Dry run</Label>
        </div>
        <div className="flex items-center gap-2">
          <Label htmlFor="lv-pace" className="text-muted-foreground">
            Pace
          </Label>
          <Select value={pace} onValueChange={setPace} disabled={running}>
            <SelectTrigger id="lv-pace" size="sm" className="w-52">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {PACES.map((p) => (
                <SelectItem key={p.value} value={p.value}>
                  {p.label}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </div>
        <Input value={reason} onChange={(e) => setReason(e.target.value)} placeholder="Reason (optional)" className="h-7 max-w-52" aria-label="Reason" />
        <div className="ml-auto flex items-center gap-1.5 text-xs text-muted-foreground">
          <Badge variant="outline">SAP {modes?.sap ?? "unknown"}</Badge>
          <Badge variant="outline">Maximo {modes?.maximo ?? "unknown"}</Badge>
        </div>
      </div>

      {snap.can_run === false && !running ? (
        <p className="text-xs text-muted-foreground">
          This proposal has nothing to run now. Status: {snap.proposal.status ?? "unknown"} (runnable only when approved or awaiting a decision you can make here).
        </p>
      ) : null}
      {real ? <p className="text-xs font-medium text-amber-700 dark:text-amber-300">A real system is configured. Dry runs only read; posting writes documents and needs a confirmation.</p> : null}

      <div className="flex flex-wrap items-center gap-x-4 gap-y-2 rounded-lg border border-dashed px-3 py-2">
        <div className="flex items-center gap-2">
          <Switch id="lv-inject" checked={inject} onCheckedChange={setInject} />
          <Label htmlFor="lv-inject">Failure injection</Label>
          <Badge variant="outline" className="border-amber-500/50 text-amber-700 dark:text-amber-300">
            DEMO FAULT
          </Badge>
        </div>
        {inject ? (
          <>
            <Select value={choice} onValueChange={setChoice}>
              <SelectTrigger size="sm" className="w-72" aria-label="Failure to inject">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {INJECT_CHOICES.map((c) => (
                  <SelectItem key={c.value} value={c.value} disabled={(c.system === "sap" ? modes?.sap : modes?.maximo) === "real"}>
                    {c.label}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
            <Button size="sm" variant="outline" onClick={arm} disabled={selDisabled || armMaximo.isPending || armSap.isPending}>
              <ZapIcon data-icon="inline-start" />
              Arm for the next run
            </Button>
          </>
        ) : null}
        {armedLabel ? <span className="text-xs font-medium text-amber-700 dark:text-amber-300">{armedLabel}</span> : null}
        {inject && selDisabled ? <span className="text-xs text-muted-foreground">Failure injection exists only on mock systems.</span> : null}
        {inject ? <span className="text-xs text-muted-foreground">Fails once on a real execution (dry run off), so the reversal steps show.</span> : null}
      </div>

      <AlertDialog open={confirmOpen} onOpenChange={setConfirmOpen}>
        <AlertDialogContent>
          <AlertDialogHeader>
            <AlertDialogTitle>Post documents for real?</AlertDialogTitle>
            <AlertDialogDescription>
              This approves the proposal as {actor} and posts the documents to SAP ({modes?.sap ?? "unknown"}) and Maximo ({modes?.maximo ?? "unknown"}). Stock balances change.
              {real ? " A real system is configured: these postings are real." : " Both systems are mocks, so nothing leaves the lab."} A failed step reverses what was posted.
            </AlertDialogDescription>
          </AlertDialogHeader>
          <AlertDialogFooter>
            <AlertDialogCancel>Cancel</AlertDialogCancel>
            <AlertDialogAction
              variant="destructive"
              onClick={() => {
                start(real)
              }}
            >
              Post documents
            </AlertDialogAction>
          </AlertDialogFooter>
        </AlertDialogContent>
      </AlertDialog>
    </div>
  )
}
