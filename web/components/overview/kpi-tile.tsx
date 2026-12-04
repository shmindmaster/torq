"use client"

import Link from "next/link"
import NumberFlow, { type Format } from "@number-flow/react"

import { Card } from "@/components/ui/card"
import { Sparkline } from "@/components/ui/sparkline"
import { cn } from "@/lib/utils"

export type KpiKind = "usd" | "int" | "percent"

/**
 * One headline tile: label, rolling digits, a recommended-versus-executed bar and an optional sparkline.
 * `value` for "percent" is a fraction (0.42 for 42%). The whole tile links to the screen that explains the number.
 */
export function KpiTile({
  label,
  value,
  kind = "usd",
  href,
  context,
  progress,
  progressLabel,
  trend,
  trendLabel,
  className,
}: {
  label: string
  value: number
  kind?: KpiKind
  href: string
  /** One line under the number, for example the recommended total. */
  context?: React.ReactNode
  /** Fraction 0 to 1 for the thin bar. */
  progress?: number
  progressLabel?: string
  trend?: number[]
  trendLabel?: string
  className?: string
}) {
  const format: Format =
    kind === "usd"
      ? { style: "currency", currency: "USD", maximumFractionDigits: 0 }
      : kind === "percent"
        ? { style: "percent", maximumFractionDigits: 0 }
        : { maximumFractionDigits: 0 }
  return (
    <Link href={href} className={cn("group block rounded-xl outline-none focus-visible:ring-3 focus-visible:ring-ring/50", className)}>
      <Card className="h-full gap-3 py-4 transition-colors group-hover:bg-muted/40">
        <div className="flex flex-col gap-1 px-4">
          <div className="text-sm text-muted-foreground">{label}</div>
          <NumberFlow value={value} format={format} className="text-3xl font-semibold tabular-nums tracking-tight" />
          {context ? <div className="text-xs text-muted-foreground">{context}</div> : null}
        </div>
        {progress !== undefined ? (
          <div className="flex flex-col gap-1 px-4">
            <div className="h-1.5 w-full overflow-hidden rounded-full bg-muted">
              <div className="h-full rounded-full bg-primary transition-all" style={{ width: `${Math.max(0, Math.min(1, progress)) * 100}%` }} />
            </div>
            {progressLabel ? <div className="text-xs text-muted-foreground">{progressLabel}</div> : null}
          </div>
        ) : null}
        {trend && trend.length > 1 ? (
          <div className="px-4">
            <Sparkline data={trend} className="h-9" />
            {trendLabel ? <div className="mt-0.5 text-xs text-muted-foreground">{trendLabel}</div> : null}
          </div>
        ) : null}
      </Card>
    </Link>
  )
}
