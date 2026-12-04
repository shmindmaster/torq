import { cn } from "@/lib/utils"

const SYS: Record<string, string> = {
  SAP: "bg-sky-500/10 text-sky-700 border-sky-500/25 dark:text-sky-300",
  MAXIMO: "bg-indigo-500/10 text-indigo-700 border-indigo-500/25 dark:text-indigo-300",
  SUPPLIER: "bg-teal-500/10 text-teal-700 border-teal-500/25 dark:text-teal-300",
  NOTIFY: "bg-pink-500/10 text-pink-700 border-pink-500/25 dark:text-pink-300",
  AGENT: "bg-muted text-muted-foreground border-border",
}

export function SystemBadge({ system, className }: { system: string | null | undefined; className?: string }) {
  const s = (system ?? "AGENT").toUpperCase()
  return (
    <span className={cn("inline-flex items-center rounded border px-1.5 py-px font-mono text-[11px] font-semibold tracking-wide", SYS[s] ?? SYS.AGENT, className)}>
      {s === "MAXIMO" ? "MAXIMO" : s}
    </span>
  )
}

/** A SAP or Maximo document number in monospace with its system badge. */
export function DocNumber({ system, type, number, className }: { system?: string | null; type?: string | null; number: string | number | null | undefined; className?: string }) {
  if (number === null || number === undefined || number === "") return <span className="text-muted-foreground">n/a</span>
  return (
    <span className={cn("inline-flex items-center gap-1.5", className)}>
      {system ? <SystemBadge system={system} /> : null}
      {type ? <span className="text-xs text-muted-foreground">{type}</span> : null}
      <span className="font-mono text-sm tabular-nums">{number}</span>
    </span>
  )
}

export function Mono({ children, className }: { children: React.ReactNode; className?: string }) {
  return <span className={cn("font-mono text-[0.8125rem] tabular-nums", className)}>{children}</span>
}
