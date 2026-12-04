import { Card } from "@/components/ui/card"
import { cn } from "@/lib/utils"

/** A titled section with a header row (title, count, actions) and a body. Used across the governance screens. */
export function Panel({
  title,
  count,
  description,
  actions,
  children,
  className,
  bodyClassName,
}: {
  title: React.ReactNode
  count?: React.ReactNode
  description?: React.ReactNode
  actions?: React.ReactNode
  children: React.ReactNode
  className?: string
  bodyClassName?: string
}) {
  return (
    <Card className={cn("gap-0 py-0", className)}>
      <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 border-b px-4 py-3">
        <div className="min-w-0">
          <div className="flex items-center gap-2">
            <h2 className="text-sm font-semibold">{title}</h2>
            {count !== undefined && count !== null ? (
              <span className="rounded-md bg-muted px-1.5 py-0.5 text-xs font-medium tabular-nums text-muted-foreground">{count}</span>
            ) : null}
          </div>
          {description ? <p className="mt-0.5 text-xs text-muted-foreground">{description}</p> : null}
        </div>
        {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
      </div>
      <div className={bodyClassName}>{children}</div>
    </Card>
  )
}
