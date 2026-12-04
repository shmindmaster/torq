import { cn } from "@/lib/utils"

/** Dense KPI tile: label, large number, one line of context. */
export function KpiTile({
  label,
  value,
  sub,
  tone,
}: {
  label: string
  value: React.ReactNode
  sub?: React.ReactNode
  tone?: "warning" | "danger"
}) {
  return (
    <div className="flex min-w-0 flex-col gap-1 rounded-lg border bg-card px-4 py-3">
      <div className="truncate text-xs font-medium text-muted-foreground">{label}</div>
      <div
        className={cn(
          "text-3xl font-semibold tabular-nums tracking-tight",
          tone === "warning" && "text-amber-600 dark:text-amber-400",
          tone === "danger" && "text-red-600 dark:text-red-400"
        )}
      >
        {value}
      </div>
      {sub ? <div className="line-clamp-2 text-xs text-muted-foreground">{sub}</div> : null}
    </div>
  )
}

/** A bordered panel with a title and the unit the chart is drawn in. */
export function ChartCard({
  title,
  unit,
  children,
  className,
}: {
  title: string
  unit?: string | null
  children: React.ReactNode
  className?: string
}) {
  return (
    <section className={cn("flex min-w-0 flex-col gap-3 rounded-lg border bg-card p-4", className)}>
      <header className="flex items-baseline justify-between gap-3">
        <h2 className="text-sm font-medium">{title}</h2>
        {unit ? <span className="truncate text-xs text-muted-foreground">{unit}</span> : null}
      </header>
      {children}
    </section>
  )
}
