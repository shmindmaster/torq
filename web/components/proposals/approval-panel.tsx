"use client"

import * as React from "react"
import Link from "next/link"
import { useRouter } from "next/navigation"
import { zodResolver } from "@hookform/resolvers/zod"
import { CheckIcon, MessageSquareIcon, PlayIcon, RadioIcon, XIcon } from "lucide-react"
import { Controller, useForm } from "react-hook-form"
import { toast } from "sonner"
import { z } from "zod"

import { Panel } from "@/components/overview/panel"
import { PolicyBadge } from "@/components/proposals/badges"
import { useApp } from "@/components/shell/providers"
import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from "@/components/ui/dialog"
import { Field, FieldDescription, FieldError, FieldLabel } from "@/components/ui/field"
import { Switch } from "@/components/ui/switch"
import { Textarea } from "@/components/ui/textarea"
import { fmtDateTime, fmtUsd } from "@/lib/fmt"
import { POLICY_AUTO_APPROVER } from "@/lib/domain"
import { useApiMutation } from "@/lib/api/hooks"
import {
  isAwaiting,
  proposalSchema,
  type ApproveBody,
  type ExecuteBody,
  type Proposal,
  type RejectBody,
} from "@/lib/api/proposals"

type Mode = "approve" | "comment" | "reject" | "execute"

const baseSchema = z.object({
  reason: z.string(),
  execute: z.boolean(),
  dryRun: z.boolean(),
})
type Values = z.infer<typeof baseSchema>

function schemaFor(mode: Mode) {
  return baseSchema.refine((v) => mode === "approve" || mode === "execute" || v.reason.trim().length > 0, {
    message: mode === "reject" ? "A reason is required to reject a proposal." : "Write the comment you want recorded.",
    path: ["reason"],
  })
}

const INVALIDATE = ["/proposals", "/audit", "/exceptions", "/overview", "/value", "/analyze"]

const TITLES: Record<Mode, string> = {
  approve: "Approve proposal",
  comment: "Approve with comment",
  reject: "Reject proposal",
  execute: "Execute approved proposal",
}

function DecisionDialog({ proposal, mode, onClose }: { proposal: Proposal; mode: Mode; onClose: () => void }) {
  const { actor } = useApp()
  const router = useRouter()
  const form = useForm<Values>({
    resolver: zodResolver(schemaFor(mode)),
    defaultValues: { reason: "", execute: false, dryRun: true },
  })
  const base = `/proposals/${proposal.id}`
  const approve = useApiMutation<ApproveBody, Proposal>(`${base}/approve`, proposalSchema, INVALIDATE)
  const reject = useApiMutation<RejectBody, Proposal>(`${base}/reject`, proposalSchema, INVALIDATE)
  const execute = useApiMutation<ExecuteBody, Proposal>(`${base}/execute`, proposalSchema, INVALIDATE)
  const busy = approve.isPending || reject.isPending || execute.isPending
  const wantsExecute = form.watch("execute")
  const dryRun = form.watch("dryRun")
  const showDryRun = mode === "execute" || ((mode === "approve" || mode === "comment") && wantsExecute)

  const openLive = (label: string) =>
    toast.success(label, {
      action: { label: "Open live execution", onClick: () => router.push(`/live/${proposal.id}`) },
    })

  const onSubmit = form.handleSubmit((v) => {
    const reason = v.reason.trim()
    const fail = (e: Error) => toast.error(`Could not record this: ${e.message}`)
    if (mode === "reject") {
      reject.mutate(
        { approver: actor, reason },
        {
          onSuccess: () => {
            toast.success(`Rejected ${proposal.id}. The reason is in the audit log.`)
            onClose()
          },
          onError: fail,
        }
      )
    } else if (mode === "execute") {
      execute.mutate(
        { approver: actor, dry_run: v.dryRun },
        {
          onSuccess: () => {
            openLive(v.dryRun ? "Dry run finished. Nothing was posted." : "Executed. Documents were posted to SAP and Maximo.")
            onClose()
          },
          onError: fail,
        }
      )
    } else {
      approve.mutate(
        { approver: actor, reason, execute: v.execute, dry_run: v.dryRun },
        {
          onSuccess: () => {
            openLive(
              v.execute
                ? v.dryRun
                  ? "Approved and dry run finished. Nothing was posted."
                  : "Approved and executed. Documents were posted."
                : "Approved. Execution has not started."
            )
            onClose()
          },
          onError: fail,
        }
      )
    }
  })

  return (
    <Dialog open onOpenChange={(o) => (!o && !busy ? onClose() : undefined)}>
      <DialogContent className="sm:max-w-lg">
        <form onSubmit={onSubmit} className="flex flex-col gap-4" noValidate>
          <DialogHeader>
            <DialogTitle>{TITLES[mode]}</DialogTitle>
            <DialogDescription>
              {proposal.item ?? proposal.id}, {fmtUsd(proposal.value)}. Recorded under your name, {actor}.
            </DialogDescription>
          </DialogHeader>

          {mode !== "execute" ? (
            <Field data-invalid={!!form.formState.errors.reason}>
              <FieldLabel htmlFor="decision-reason">{mode === "reject" ? "Reason (required)" : mode === "comment" ? "Comment (required)" : "Comment (optional)"}</FieldLabel>
              <Textarea
                id="decision-reason"
                rows={4}
                autoFocus
                aria-invalid={!!form.formState.errors.reason}
                placeholder={mode === "reject" ? "Why this should not go ahead" : "Anything the next person should know"}
                {...form.register("reason")}
              />
              <FieldError errors={[form.formState.errors.reason]} />
            </Field>
          ) : null}

          {mode === "approve" || mode === "comment" ? (
            <Field orientation="horizontal">
              <Controller
                control={form.control}
                name="execute"
                render={({ field }) => <Switch id="decision-execute" checked={field.value} onCheckedChange={field.onChange} />}
              />
              <div className="flex flex-col gap-0.5">
                <FieldLabel htmlFor="decision-execute">Execute right after approval</FieldLabel>
                <FieldDescription>Off by default. Approving alone records the decision and posts nothing.</FieldDescription>
              </div>
            </Field>
          ) : null}

          {showDryRun ? (
            <div className="flex flex-col gap-2 rounded-lg border bg-muted/40 p-3">
              <Field orientation="horizontal">
                <Controller
                  control={form.control}
                  name="dryRun"
                  render={({ field }) => <Switch id="decision-dry" checked={field.value} onCheckedChange={field.onChange} />}
                />
                <div className="flex flex-col gap-0.5">
                  <FieldLabel htmlFor="decision-dry">Dry run</FieldLabel>
                  <FieldDescription>Runs the SAP test calls and the checks. Nothing is posted.</FieldDescription>
                </div>
              </Field>
              {!dryRun ? (
                <p role="alert" className="text-sm text-red-600 dark:text-red-400">
                  Dry run is off. This posts real documents to SAP and Maximo, and the console refuses it if a real system is connected without permission.
                </p>
              ) : null}
            </div>
          ) : null}

          <DialogFooter>
            <Button type="button" variant="outline" onClick={onClose} disabled={busy}>
              Cancel
            </Button>
            <Button type="submit" variant={mode === "reject" ? "destructive" : "default"} disabled={busy}>
              {busy ? "Working" : mode === "reject" ? "Reject" : mode === "execute" ? (dryRun ? "Run dry run" : "Execute") : wantsExecute ? (dryRun ? "Approve and dry run" : "Approve and execute") : "Approve"}
            </Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}

const EXECUTABLE = ["approved", "dry_run_done", "failed", "compensated"]

/** Approve, approve with a comment, reject (reason required) or execute. Every action is recorded per proposal. */
export function ApprovalPanel({ proposal }: { proposal: Proposal }) {
  const { actor } = useApp()
  const [mode, setMode] = React.useState<Mode | null>(null)
  const policyApprove = useApiMutation<ApproveBody, Proposal>(`/proposals/${proposal.id}/approve`, proposalSchema, INVALIDATE)
  const decisions = proposal.decisions ?? []
  const last = decisions[decisions.length - 1]
  const awaiting = isAwaiting(proposal)
  const canAutoApprove = proposal.status === "auto_approvable" && proposal.approval?.auto_approvable === true
  const informational = proposal.actionable === false
  const finished = proposal.status === "executed" || proposal.status === "rejected"
  const canExecute = !informational && EXECUTABLE.includes(proposal.status)
  const canReject = !informational && !finished && proposal.status !== "executing"
  const hasRun = (proposal.execution?.status ?? "none") !== "none" || proposal.status === "approved"
  const named = proposal.approval?.approver

  return (
    <Panel title="Approval" actions={<PolicyBadge proposal={proposal} />}>
      <div className="flex flex-col gap-4 p-4">
        {proposal.approval?.auto_approvable ? (
          <p className="text-sm text-muted-foreground">
            This proposal qualifies for policy approval.
          </p>
        ) : named?.name ? (
          <p className="text-sm text-muted-foreground">
            Policy names <span className="font-medium text-foreground">{named.name}</span>
            {named.title ? `, ${named.title},` : ""} as approver. You are acting as <span className="font-medium text-foreground">{actor}</span>.
          </p>
        ) : (
          <p className="text-sm text-muted-foreground">
            You are acting as <span className="font-medium text-foreground">{actor}</span>.
          </p>
        )}

        {last ? (
          <div className="rounded-lg border bg-muted/40 px-3 py-2 text-sm">
            <div className="flex flex-wrap items-center gap-x-2">
              <span className="font-medium capitalize">{last.decision ?? "decision"}</span>
              <span className="text-muted-foreground">
                by {last.who === POLICY_AUTO_APPROVER ? "policy" : (last.who ?? "n/a")}
                {last.role ? ` (${last.role})` : ""}
              </span>
              <span className="ml-auto text-xs text-muted-foreground">{fmtDateTime(last.ts)}</span>
            </div>
            {last.reason ? <p className="mt-1 text-muted-foreground">&ldquo;{last.reason}&rdquo;</p> : null}
          </div>
        ) : null}

        {informational ? (
          <p className="text-sm text-muted-foreground">This proposal is informational. No write is proposed, so there is nothing to approve.</p>
        ) : (
          <div className="flex flex-col gap-2">
            {awaiting ? (
              <div className="grid grid-cols-2 gap-2">
                <Button onClick={() => setMode("approve")}>
                  <CheckIcon data-icon="inline-start" />
                  Approve
                </Button>
                <Button variant="outline" onClick={() => setMode("comment")}>
                  <MessageSquareIcon data-icon="inline-start" />
                  With comment
                </Button>
              </div>
            ) : null}
            {canAutoApprove ? (
              <Button
                variant="outline"
                disabled={policyApprove.isPending}
                onClick={() => policyApprove.mutate(
                  { approver: POLICY_AUTO_APPROVER, reason: "Auto-approved by policy", execute: false, dry_run: true },
                  { onError: (error) => toast.error(`Could not run auto-approval: ${error.message}`) }
                )}
              >
                Run auto-approve
              </Button>
            ) : null}
            {canReject ? (
              <Button variant="destructive" onClick={() => setMode("reject")}>
                <XIcon data-icon="inline-start" />
                Reject with reason
              </Button>
            ) : null}
            {canExecute ? (
              <Button variant={awaiting ? "outline" : "default"} onClick={() => setMode("execute")}>
                <PlayIcon data-icon="inline-start" />
                Execute (dry run by default)
              </Button>
            ) : null}
            {finished ? (
              <p className="text-sm text-muted-foreground">
                {proposal.status === "executed" ? "Executed and closed. Reverse it with a new transfer instead." : "Rejected and closed. The reason is in the audit trail."}
              </p>
            ) : null}
            {proposal.status === "executing" ? <p className="text-sm text-muted-foreground">Execution is running. This page updates as steps finish.</p> : null}
          </div>
        )}

        {hasRun ? (
          <Button variant="secondary" asChild>
            <Link href={`/live/${proposal.id}`}>
              <RadioIcon data-icon="inline-start" />
              Open live execution
            </Link>
          </Button>
        ) : null}
      </div>
      {mode ? <DecisionDialog key={mode} proposal={proposal} mode={mode} onClose={() => setMode(null)} /> : null}
    </Panel>
  )
}
