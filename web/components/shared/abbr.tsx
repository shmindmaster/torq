"use client"

import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { GLOSSARY } from "@/lib/domain"
import { cn } from "@/lib/utils"

/** An abbreviation with its meaning on hover and keyboard focus. Unknown terms render plain. */
export function Abbr({ term, children, className }: { term: string; children?: React.ReactNode; className?: string }) {
  const meaning = GLOSSARY[term]
  if (!meaning) return <span className={className}>{children ?? term}</span>
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span tabIndex={0} className={cn("cursor-help underline decoration-dotted decoration-muted-foreground/60 underline-offset-4", className)}>
          {children ?? term}
        </span>
      </TooltipTrigger>
      <TooltipContent className="max-w-xs">
        <b>{term}</b>: {meaning}
      </TooltipContent>
    </Tooltip>
  )
}
