"use client"

import { HoverCard, HoverCardContent, HoverCardTrigger } from "@/components/ui/hover-card"
import type { EvidenceItem } from "@/lib/api/harmonize"
import { cn } from "@/lib/utils"

const LABEL: Record<string, string> = {
  exact_mpn: "Exact MPN",
  normalized_mpn: "Normalized MPN",
  interchange: "Interchange",
  attributes: "Attributes + UNSPSC",
  fuzzy_text: "Text similarity",
}

const RULE: Record<string, string> = {
  exact_mpn: "Same manufacturer and the same manufacturer part number as entered.",
  normalized_mpn: "Same manufacturer and the same part number after normalizing case, punctuation and suffix family.",
  interchange: "Different manufacturers, but the part numbers sit in one interchange group.",
  attributes: "Same class, designation, dimensions and sealing, and the same UNSPSC code.",
  fuzzy_text: "Descriptions overlap. Text alone is shown but never merges items.",
}

function tone(score: number | null | undefined) {
  if ((score ?? 0) >= 0.9) return "border-emerald-500/30 bg-emerald-500/10 text-emerald-700 dark:text-emerald-300"
  if ((score ?? 0) >= 0.75) return "border-blue-500/30 bg-blue-500/10 text-blue-700 dark:text-blue-300"
  return "border-border bg-muted text-muted-foreground"
}

/** One evidence chip. Hovering or focusing it shows the rule that fired and the sentence the harmonizer wrote. */
export function EvidenceChip({ evidence, className }: { evidence: EvidenceItem; className?: string }) {
  const key = evidence.type ?? "evidence"
  const label = LABEL[key] ?? key.replace(/_/g, " ")
  return (
    <HoverCard openDelay={120} closeDelay={60}>
      <HoverCardTrigger asChild>
        <span
          tabIndex={0}
          className={cn(
            "inline-flex cursor-help items-center gap-1.5 whitespace-nowrap rounded-md border px-2 py-0.5 text-xs font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring",
            tone(evidence.score),
            className
          )}
        >
          {label}
          {evidence.score !== null && evidence.score !== undefined ? <span className="font-mono tabular-nums opacity-80">{evidence.score.toFixed(2)}</span> : null}
        </span>
      </HoverCardTrigger>
      <HoverCardContent className="w-80 text-sm" align="start">
        <div className="flex items-center justify-between gap-2">
          <span className="font-medium">{label}</span>
          <span className="font-mono text-xs text-muted-foreground">{key}</span>
        </div>
        {RULE[key] ? <p className="mt-1 text-muted-foreground">{RULE[key]}</p> : null}
        {evidence.detail ? <p className="mt-2 rounded bg-muted px-2 py-1.5 font-mono text-xs leading-relaxed">{evidence.detail}</p> : null}
        <div className="mt-2 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs text-muted-foreground">
          {evidence.score !== null && evidence.score !== undefined ? <span>Score {evidence.score.toFixed(2)}</span> : null}
          {evidence.a && evidence.b ? (
            <span className="font-mono">
              {evidence.a} / {evidence.b}
            </span>
          ) : evidence.against ? (
            <span className="font-mono">vs {evidence.against}</span>
          ) : null}
        </div>
      </HoverCardContent>
    </HoverCard>
  )
}
