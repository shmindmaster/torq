"use client"

import { Page } from "@/components/shared/page-header"
import { PERSONAS, type PersonaId } from "@/lib/domain"
import { cn } from "@/lib/utils"

/** A number tile: a label, a large tabular value and an optional hint. */
export function Stat({
  label,
  value,
  hint,
  tone,
  className,
}: {
  label: React.ReactNode
  value: React.ReactNode
  hint?: React.ReactNode
  tone?: "danger" | "warning" | "success"
  className?: string
}) {
  return (
    <div className={cn("rounded-lg border bg-card p-4", className)}>
      <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{label}</div>
      <div
        className={cn(
          "mt-1.5 text-3xl font-semibold tabular-nums",
          tone === "danger" && "text-red-600 dark:text-red-400",
          tone === "warning" && "text-amber-600 dark:text-amber-400",
          tone === "success" && "text-emerald-600 dark:text-emerald-400"
        )}
      >
        {value}
      </div>
      {hint ? <div className="mt-1 text-xs text-muted-foreground">{hint}</div> : null}
    </div>
  )
}

export function StatGrid({ children, className }: { children: React.ReactNode; className?: string }) {
  return <div className={cn("grid gap-3 sm:grid-cols-2 xl:grid-cols-4", className)}>{children}</div>
}

/** A titled block with a hairline header, used for the sections of a workspace. */
export function Panel({
  title,
  description,
  actions,
  children,
  className,
}: {
  title: React.ReactNode
  description?: React.ReactNode
  actions?: React.ReactNode
  children: React.ReactNode
  className?: string
}) {
  return (
    <section className={cn("flex flex-col gap-3", className)}>
      <div className="flex flex-wrap items-end justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold">{title}</h2>
          {description ? <p className="text-sm text-muted-foreground">{description}</p> : null}
        </div>
        {actions}
      </div>
      {children}
    </section>
  )
}

/** The page frame of a persona home: the title, then the persona's name and role so the screen always says who it is for. */
export function PersonaPage({
  id,
  title,
  place,
  description,
  actions,
  children,
}: {
  id: PersonaId
  title: string
  place?: string | null
  description: React.ReactNode
  actions?: React.ReactNode
  children: React.ReactNode
}) {
  const persona = PERSONAS.find((p) => p.id === id)
  return (
    <Page
      title={title}
      description={
        <>
          {persona ? (
            <span className="text-foreground">
              <span className="font-medium">{persona.name}</span>, {persona.role}
              {place ? `, ${place}` : ""}.{" "}
            </span>
          ) : null}
          {description}
        </>
      }
      actions={actions}
    >
      {children}
    </Page>
  )
}

/** The persona's first name or full name as the API expects it in `person`. */
export function personOf(id: PersonaId) {
  return PERSONAS.find((p) => p.id === id)?.person ?? ""
}
