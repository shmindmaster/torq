"use client"

import * as React from "react"
import { ArrowLeftIcon, ArrowRightIcon } from "lucide-react"

import { EmptyPanel } from "@/components/shared/states"
import { Button } from "@/components/ui/button"
import { ApiError } from "@/lib/api/core"
import { cn } from "@/lib/utils"

/** A labelled form row with an optional hint and a validation message. */
export function FormRow({
  id,
  label,
  hint,
  error,
  children,
  className,
}: {
  id: string
  label: string
  hint?: React.ReactNode
  error?: string
  children: React.ReactNode
  className?: string
}) {
  return (
    <div className={className}>
      <label htmlFor={id} className="mb-1 block text-xs font-medium text-muted-foreground">
        {label}
      </label>
      {children}
      {error ? (
        <p role="alert" className="mt-1 text-xs text-red-600 dark:text-red-400">
          {error}
        </p>
      ) : hint ? (
        <p className="mt-1 text-xs text-muted-foreground">{hint}</p>
      ) : null}
    </div>
  )
}

/** Shows a failed request: a clear empty state for a missing route, otherwise the console's message. */
export function RouteError({ error }: { error: Error | null | undefined }) {
  if (!error) return null
  if (error instanceof ApiError && error.status === 404) {
    return (
      <EmptyPanel
        className="py-8"
        title="This console does not have the onboarding routes"
        hint="The onboarding API ships on the onboarding branch of the console and is not in this build. Merge that branch or run the console from it, then try again."
      />
    )
  }
  return (
    <p role="alert" className="rounded-md border border-red-500/30 bg-red-500/5 px-3 py-2 text-sm text-red-700 dark:text-red-300">
      {error.message}
    </p>
  )
}

/** The frame every step shares: title, body and back or continue buttons. */
export function StepFrame({
  index,
  title,
  description,
  children,
  onBack,
  onNext,
  nextLabel = "Continue",
  nextDisabled,
  nextHint,
}: {
  index: number
  title: string
  description: React.ReactNode
  children: React.ReactNode
  onBack?: () => void
  onNext?: () => void
  nextLabel?: string
  nextDisabled?: boolean
  nextHint?: string
}) {
  return (
    <section aria-labelledby={`step-title-${index}`} className="flex flex-col gap-5">
      <header>
        <div className="text-xs font-medium text-muted-foreground">Step {index + 1} of 6</div>
        <h2 id={`step-title-${index}`} className="text-xl font-semibold tracking-tight">
          {title}
        </h2>
        <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{description}</p>
      </header>
      {children}
      {onBack || onNext ? (
        <footer className="flex flex-wrap items-center justify-between gap-3 border-t pt-4">
          <div>
            {onBack ? (
              <Button variant="outline" onClick={onBack}>
                <ArrowLeftIcon data-icon="inline-start" />
                Back
              </Button>
            ) : null}
          </div>
          <div className="flex items-center gap-3">
            {nextDisabled && nextHint ? <span className="text-xs text-muted-foreground">{nextHint}</span> : null}
            {onNext ? (
              <Button onClick={onNext} disabled={nextDisabled}>
                {nextLabel}
                <ArrowRightIcon data-icon="inline-end" />
              </Button>
            ) : null}
          </div>
        </footer>
      ) : null}
    </section>
  )
}

/** Confidence from the API as a 0 to 100 number, whether it arrives as a fraction or a percentage. */
export function confPct(n: number | null | undefined): number {
  if (n === null || n === undefined || Number.isNaN(n)) return 0
  return Math.max(0, Math.min(100, n <= 1 ? n * 100 : n))
}

export function isHttpUrl(s: string): boolean {
  try {
    const u = new URL(s)
    return u.protocol === "http:" || u.protocol === "https:"
  } catch {
    return false
  }
}

export function Stat({ label, value, tone }: { label: string; value: React.ReactNode; tone?: "danger" | "success" }) {
  return (
    <div className="rounded-lg border bg-card px-4 py-3">
      <div className="text-xs font-medium text-muted-foreground">{label}</div>
      <div
        className={cn(
          "mt-1 text-2xl font-semibold tabular-nums tracking-tight",
          tone === "danger" && "text-red-600 dark:text-red-400",
          tone === "success" && "text-emerald-600 dark:text-emerald-400"
        )}
      >
        {value}
      </div>
    </div>
  )
}
