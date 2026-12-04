"use client"

import {
  CodeBlock,
  CodeBlockActions,
  CodeBlockContent,
  CodeBlockCopyButton,
  CodeBlockHeader,
  CodeBlockTitle,
} from "@/components/ui/code-block"
import { cn } from "@/lib/utils"

/** Pretty JSON for any value, or the original text if it cannot be serialised. */
export function toJsonText(value: unknown): string {
  if (typeof value === "string") return value
  try {
    return JSON.stringify(value, null, 2) ?? ""
  } catch {
    return String(value)
  }
}

/** A titled, copyable, scrollable block of monospace text. */
export function TextBlock({
  title,
  text,
  variant,
  className,
  contentClassName,
}: {
  title: string
  text: string
  variant?: "default" | "destructive"
  className?: string
  contentClassName?: string
}) {
  return (
    <CodeBlock size="sm" variant={variant} className={className}>
      <CodeBlockHeader>
        <CodeBlockTitle>{title}</CodeBlockTitle>
        <CodeBlockActions>
          <CodeBlockCopyButton value={text} />
        </CodeBlockActions>
      </CodeBlockHeader>
      <CodeBlockContent className={cn("max-h-72", contentClassName)}>{text}</CodeBlockContent>
    </CodeBlock>
  )
}
