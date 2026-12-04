import { cn } from "@/lib/utils"
import { STATUS, type StatusTone } from "@/lib/domain"
import { titleCase } from "@/lib/fmt"

const TONE: Record<StatusTone, string> = {
  neutral: "bg-muted text-muted-foreground border-border",
  info: "bg-blue-500/10 text-blue-700 border-blue-500/25 dark:text-blue-300",
  success: "bg-emerald-500/10 text-emerald-700 border-emerald-500/25 dark:text-emerald-300",
  warning: "bg-amber-500/10 text-amber-700 border-amber-500/30 dark:text-amber-300",
  danger: "bg-red-500/10 text-red-700 border-red-500/25 dark:text-red-300",
  violet: "bg-violet-500/10 text-violet-700 border-violet-500/25 dark:text-violet-300",
}
const DOT: Record<StatusTone, string> = {
  neutral: "bg-muted-foreground/60",
  info: "bg-blue-500",
  success: "bg-emerald-500",
  warning: "bg-amber-500",
  danger: "bg-red-500",
  violet: "bg-violet-500",
}

export function statusTone(status: string | null | undefined): StatusTone {
  return STATUS[(status ?? "").toLowerCase()]?.tone ?? "neutral"
}

/** One status chip for every screen: same words and colours for proposals, steps, runs and chain nodes. */
export function StatusBadge({ status, className, label }: { status: string | null | undefined; className?: string; label?: string }) {
  const key = (status ?? "").toLowerCase()
  const def = STATUS[key]
  const tone = def?.tone ?? "neutral"
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 whitespace-nowrap rounded-md border px-2 py-0.5 text-xs font-medium",
        TONE[tone],
        className
      )}
    >
      <span className={cn("size-1.5 rounded-full", DOT[tone], tone === "violet" && "animate-pulse")} />
      {label ?? def?.label ?? titleCase(key || "unknown")}
    </span>
  )
}

export function StatusDot({ tone, className }: { tone: StatusTone; className?: string }) {
  return <span className={cn("inline-block size-2 rounded-full", DOT[tone], className)} />
}

const CRIT: Record<string, string> = {
  A: "bg-red-500/10 text-red-700 border-red-500/25 dark:text-red-300",
  B: "bg-amber-500/10 text-amber-700 border-amber-500/30 dark:text-amber-300",
  C: "bg-muted text-muted-foreground border-border",
}

export function CriticalityBadge({ value }: { value: string | null | undefined }) {
  const v = (value ?? "").toUpperCase()
  return (
    <span className={cn("inline-flex size-6 items-center justify-center rounded-md border text-xs font-semibold", CRIT[v] ?? CRIT.C)} title={`Criticality ${v}`}>
      {v || "?"}
    </span>
  )
}
