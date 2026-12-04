import * as React from "react"
import {
  ActivityIcon,
  CircleCheckIcon,
  CircleXIcon,
  FileTextIcon,
  PlayIcon,
  SearchIcon,
  ShieldCheckIcon,
  SlidersHorizontalIcon,
  TriangleAlertIcon,
  PlusCircleIcon,
} from "lucide-react"

import { eventMeta, type AuditEvent } from "@/lib/api/audit"
import { cn } from "@/lib/utils"

const TONE_BG: Record<string, string> = {
  neutral: "bg-muted text-muted-foreground",
  info: "bg-blue-500/10 text-blue-600 dark:text-blue-300",
  success: "bg-emerald-500/10 text-emerald-600 dark:text-emerald-300",
  warning: "bg-amber-500/10 text-amber-600 dark:text-amber-300",
  danger: "bg-red-500/10 text-red-600 dark:text-red-300",
  violet: "bg-violet-500/10 text-violet-600 dark:text-violet-300",
}

function iconFor(e: AuditEvent) {
  if (e.event === "decision") return e.decision === "reject" ? CircleXIcon : CircleCheckIcon
  switch (e.event) {
    case "proposal_created":
      return PlusCircleIcon
    case "scan_started":
    case "scan_completed":
      return SearchIcon
    case "execution_started":
    case "execution_finished":
      return PlayIcon
    case "execution_refused":
    case "fulfilment_failed":
    case "compensation_failed":
      return TriangleAlertIcon
    case "fulfilment_pack":
      return FileTextIcon
    case "guardrails_saved":
      return SlidersHorizontalIcon
    case "http":
    case "step":
      return ActivityIcon
    default:
      return ShieldCheckIcon
  }
}

/** Round icon chip for an audit event, tinted by its tone. */
export function EventIcon({ event, className }: { event: AuditEvent; className?: string }) {
  const Icon = iconFor(event)
  const tone = event.event === "decision" ? (event.decision === "reject" ? "danger" : "success") : eventMeta(event.event).tone
  return (
    <span className={cn("inline-flex size-6 shrink-0 items-center justify-center rounded-full", TONE_BG[tone], className)}>
      {React.createElement(Icon, { className: "size-3.5" })}
    </span>
  )
}
