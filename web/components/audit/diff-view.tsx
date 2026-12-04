"use client"

import { CheckIcon, CopyIcon } from "lucide-react"
import { diffJson } from "diff"

import { useCopy } from "@/components/audit/code-pre"
import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

type Line = { kind: "add" | "del" | "same"; text: string }

function asObject(v: unknown): object {
  return v !== null && typeof v === "object" ? (v as object) : { value: v ?? null }
}

/** Line-level JSON diff between two values. */
export function jsonDiffLines(before: unknown, after: unknown): Line[] {
  const parts = diffJson(asObject(before), asObject(after))
  const lines: Line[] = []
  for (const part of parts) {
    const kind = part.added ? "add" : part.removed ? "del" : "same"
    const rows = part.value.split("\n")
    if (rows[rows.length - 1] === "") rows.pop()
    for (const text of rows) lines.push({ kind, text })
  }
  return lines
}

const MARK = { add: "+", del: "-", same: " " } as const

/** Red and green JSON diff with a copy button. Copies a unified-style text of the change. */
export function DiffView({ before, after, label = "Change" }: { before: unknown; after: unknown; label?: string }) {
  const lines = jsonDiffLines(before, after)
  const text = lines.map((l) => `${MARK[l.kind]} ${l.text}`).join("\n")
  const { copied, copy } = useCopy(text)
  const added = lines.filter((l) => l.kind === "add").length
  const removed = lines.filter((l) => l.kind === "del").length
  return (
    <div className="overflow-hidden rounded-lg border">
      <div className="flex items-center justify-between gap-2 border-b bg-muted/50 px-3 py-1">
        <span className="text-xs font-medium text-muted-foreground">
          {label}: <span className="text-emerald-600 dark:text-emerald-400">+{added}</span> <span className="text-red-600 dark:text-red-400">-{removed}</span>
        </span>
        <Button type="button" variant="ghost" size="xs" onClick={copy} aria-label="Copy diff">
          {copied ? <CheckIcon data-icon="inline-start" /> : <CopyIcon data-icon="inline-start" />}
          {copied ? "Copied" : "Copy"}
        </Button>
      </div>
      <pre className="max-h-96 overflow-auto font-mono text-xs leading-relaxed">
        {lines.map((l, i) => (
          <div
            key={i}
            className={cn(
              "flex gap-2 px-3 whitespace-pre-wrap break-all",
              l.kind === "add" && "bg-emerald-500/10 text-emerald-800 dark:text-emerald-300",
              l.kind === "del" && "bg-red-500/10 text-red-800 dark:text-red-300",
              l.kind === "same" && "text-muted-foreground"
            )}
          >
            <span aria-hidden="true" className="w-3 shrink-0 select-none">
              {MARK[l.kind]}
            </span>
            <span>{l.text}</span>
          </div>
        ))}
      </pre>
    </div>
  )
}
