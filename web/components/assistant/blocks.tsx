"use client"

import * as React from "react"
import Link from "next/link"

import { Mono, SystemBadge } from "@/components/shared/system-badge"
import { StatusBadge } from "@/components/shared/status-badge"
import type { AssistantBlock, AssistantCell } from "@/lib/api/assistant"
import { toAppHref } from "@/lib/links"

const SYSTEM_CHIPS = new Set(["SAP", "MAXIMO", "SUPPLIER", "NOTIFY", "AGENT"])

/** An app link for internal paths, a plain anchor for absolute URLs. */
export function AppLink({ href, children, className }: { href: string; children: React.ReactNode; className?: string }) {
  const target = toAppHref(href)
  const cls = className ?? "text-primary underline-offset-4 hover:underline"
  if (/^https?:\/\//.test(target)) {
    return (
      <a href={target} target="_blank" rel="noreferrer" className={cls}>
        {children}
      </a>
    )
  }
  return (
    <Link href={target} className={cls}>
      {children}
    </Link>
  )
}

export function Cell({ cell }: { cell: AssistantCell | undefined }) {
  if (cell === null || cell === undefined || cell === "") return <span className="text-muted-foreground">-</span>
  if (typeof cell === "number") return <span className="tabular-nums">{cell}</span>
  if (typeof cell === "boolean") return <span>{cell ? "yes" : "no"}</span>
  if (typeof cell === "string") return <span>{cell}</span>

  const text = cell.text === null || cell.text === undefined ? "" : String(cell.text)
  let node: React.ReactNode
  if (cell.chip) {
    node = SYSTEM_CHIPS.has(cell.chip.toUpperCase()) ? (
      <SystemBadge system={cell.chip} />
    ) : (
      <StatusBadge status={cell.chip} label={text || undefined} />
    )
  } else if (cell.system) {
    node = (
      <span className="inline-flex items-center gap-1.5">
        <SystemBadge system={cell.system} />
        <Mono>{text}</Mono>
      </span>
    )
  } else if (cell.mono) {
    node = <Mono>{text}</Mono>
  } else {
    node = <span>{text}</span>
  }
  return cell.href ? <AppLink href={cell.href}>{node}</AppLink> : <>{node}</>
}

function cellKey(cell: AssistantCell | undefined): string {
  if (cell === null || cell === undefined) return ""
  if (typeof cell === "object") return cell.text === null || cell.text === undefined ? "" : String(cell.text)
  return String(cell)
}

function CardBlock({ block }: { block: AssistantBlock }) {
  const chips = block.chips ?? []
  const facts = block.facts ?? []
  const sections = (block.sections ?? []).filter((s) => (s.lines ?? []).length > 0)
  return (
    <div className="rounded-lg border bg-card text-card-foreground">
      <div className="flex flex-col gap-2 px-3 py-2.5">
        <div>
          {block.title ? <div className="text-sm font-medium leading-snug">{block.title}</div> : null}
          {block.subtitle ? <div className="mt-0.5 text-xs text-muted-foreground">{String(block.subtitle)}</div> : null}
        </div>
        {chips.length > 0 ? (
          <div className="flex flex-wrap gap-1.5">
            {chips.map((c, i) => (
              <StatusBadge key={`${c.text}-${i}`} status={c.tone ?? "none"} label={c.text} />
            ))}
          </div>
        ) : null}
      </div>
      {facts.length > 0 ? (
        <dl className="grid grid-cols-[auto_1fr] gap-x-4 gap-y-1.5 border-t px-3 py-2.5 text-sm">
          {facts.map((f, i) => (
            <React.Fragment key={`${cellKey(f[0])}-${i}`}>
              <dt className="text-muted-foreground">{cellKey(f[0])}</dt>
              <dd className="min-w-0 break-words">
                <Cell cell={f[1]} />
              </dd>
            </React.Fragment>
          ))}
        </dl>
      ) : null}
      {sections.map((s, i) => (
        <div key={`${s.title ?? "section"}-${i}`} className="border-t px-3 py-2.5">
          {s.title ? <div className="mb-1 text-xs font-medium uppercase tracking-wide text-muted-foreground">{s.title}</div> : null}
          <ul className="flex flex-col gap-1 text-sm">
            {(s.lines ?? []).map((line, j) => (
              <li key={j} className="leading-snug">
                {line}
              </li>
            ))}
          </ul>
        </div>
      ))}
    </div>
  )
}

function TableBlock({ block }: { block: AssistantBlock }) {
  const columns = block.columns ?? []
  const rows = block.rows ?? []
  return (
    <div className="flex flex-col gap-1.5">
      {block.title ? <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{block.title}</div> : null}
      <div className="overflow-x-auto rounded-lg border">
        <table className="w-full min-w-max border-collapse text-xs">
          <thead>
            <tr className="bg-muted/50 text-left text-muted-foreground">
              {columns.map((c, i) => (
                <th key={`${c}-${i}`} scope="col" className="whitespace-nowrap px-2.5 py-1.5 font-medium">
                  {c}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {rows.map((row, ri) => (
              <tr key={ri} className="border-t align-top">
                {row.map((cell, ci) => (
                  <td key={ci} className="max-w-[22rem] px-2.5 py-1.5">
                    <Cell cell={cell} />
                  </td>
                ))}
              </tr>
            ))}
            {rows.length === 0 ? (
              <tr className="border-t">
                <td colSpan={Math.max(columns.length, 1)} className="px-2.5 py-3 text-center text-muted-foreground">
                  No rows.
                </td>
              </tr>
            ) : null}
          </tbody>
        </table>
      </div>
    </div>
  )
}

function ListBlock({ block }: { block: AssistantBlock }) {
  return (
    <div className="flex flex-col gap-1.5">
      {block.title ? <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{block.title}</div> : null}
      <ul className="flex flex-col gap-1.5 rounded-lg border bg-card px-3 py-2.5 text-sm">
        {(block.items ?? []).map((item, i) => (
          <li key={i} className="leading-snug">
            {item}
          </li>
        ))}
      </ul>
    </div>
  )
}

export function BlockView({ block }: { block: AssistantBlock }) {
  switch (block.type) {
    case "card":
      return <CardBlock block={block} />
    case "table":
      return <TableBlock block={block} />
    case "list":
      return <ListBlock block={block} />
    case "notice":
      return block.text ? <div className="rounded-lg border border-dashed px-3 py-2 text-sm text-muted-foreground">{block.text}</div> : null
    default:
      // "draft" blocks are rendered from the answer's `drafts`; unknown types are skipped.
      return null
  }
}
