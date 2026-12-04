"use client"

import * as React from "react"
import { CheckIcon, CopyIcon } from "lucide-react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

/** Copy text to the clipboard and flip an icon for a moment. Falls back silently when the clipboard is blocked. */
export function useCopy(text: string) {
  const [copied, setCopied] = React.useState(false)
  const copy = React.useCallback(() => {
    try {
      void navigator.clipboard.writeText(text).then(() => {
        setCopied(true)
        window.setTimeout(() => setCopied(false), 1500)
      })
    } catch {
      /* clipboard unavailable: nothing to do */
    }
  }, [text])
  return { copied, copy }
}

/** A labelled monospace block with a copy button. Used for masked request and response bodies. */
export function CodePre({ text, label, className, maxHeight = "16rem" }: { text: string; label?: string; className?: string; maxHeight?: string }) {
  const { copied, copy } = useCopy(text)
  return (
    <div className={cn("overflow-hidden rounded-lg border bg-muted/30", className)}>
      <div className="flex items-center justify-between gap-2 border-b bg-muted/50 px-3 py-1">
        <span className="text-xs font-medium text-muted-foreground">{label ?? "Text"}</span>
        <Button type="button" variant="ghost" size="xs" onClick={copy} aria-label={`Copy ${label ?? "text"}`}>
          {copied ? <CheckIcon data-icon="inline-start" /> : <CopyIcon data-icon="inline-start" />}
          {copied ? "Copied" : "Copy"}
        </Button>
      </div>
      <pre className="overflow-auto p-3 font-mono text-xs leading-relaxed whitespace-pre-wrap break-all" style={{ maxHeight }}>
        {text || "(empty)"}
      </pre>
    </div>
  )
}
