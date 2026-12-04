"use client"

import * as React from "react"
import Link from "next/link"
import { ChevronDownIcon, ChevronRightIcon } from "lucide-react"

import { Panel } from "@/components/overview/panel"
import { EmptyPanel } from "@/components/shared/states"
import { CriticalityBadge, StatusBadge } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { Collapsible, CollapsibleContent, CollapsibleTrigger } from "@/components/ui/collapsible"
import { PROPOSAL_TYPES } from "@/lib/domain"
import { fmtUsd } from "@/lib/fmt"
import { toAppHref } from "@/lib/links"
import type { ExceptionItem } from "@/lib/api/overview"

export type ExceptionGroupView = {
  reason: string
  title: string
  explain?: string | null
  items: ExceptionItem[]
}

const PER_GROUP = 4

function ItemRow({ item }: { item: ExceptionItem }) {
  const facts = (item.facts ?? []).slice(0, 2)
  return (
    <li className="flex flex-col gap-1.5 border-t px-4 py-2.5 first:border-t-0">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <Link href={`/proposals/${item.id}`} className="hover:underline">
          <Mono className="font-medium">{item.item ?? item.id}</Mono>
        </Link>
        <span className="text-xs text-muted-foreground">{PROPOSAL_TYPES[item.type ?? ""]?.label ?? item.type}</span>
        {item.criticality ? <CriticalityBadge value={item.criticality} /> : null}
        {item.status ? <StatusBadge status={item.status} /> : null}
        <span className="ml-auto text-sm font-medium tabular-nums">{fmtUsd(item.value)}</span>
      </div>
      {item.why ? <p className="text-sm leading-snug">{item.why}</p> : null}
      {facts.length ? (
        <ul className="list-disc pl-4 text-xs text-muted-foreground">
          {facts.map((f, i) => (
            <li key={i}>{f}</li>
          ))}
        </ul>
      ) : null}
      {item.evidence?.length ? (
        <div className="flex flex-wrap gap-x-3 gap-y-1 text-xs">
          {item.evidence.map((ev, i) => (
            <Link key={i} href={toAppHref(ev.href)} className="text-primary hover:underline">
              {ev.label ?? "Evidence"}
            </Link>
          ))}
        </div>
      ) : null}
    </li>
  )
}

function Group({ group, defaultOpen }: { group: ExceptionGroupView; defaultOpen: boolean }) {
  const [open, setOpen] = React.useState(defaultOpen)
  const [all, setAll] = React.useState(false)
  const shown = all ? group.items : group.items.slice(0, PER_GROUP)
  return (
    <Collapsible open={open} onOpenChange={setOpen} className="border-t first:border-t-0">
      <CollapsibleTrigger asChild>
        <button
          type="button"
          className="flex w-full items-center gap-2 bg-muted/40 px-4 py-2 text-left hover:bg-muted focus-visible:bg-muted focus-visible:outline-none"
        >
          {open ? <ChevronDownIcon className="size-4 text-muted-foreground" /> : <ChevronRightIcon className="size-4 text-muted-foreground" />}
          <span className="text-sm font-medium">{group.title}</span>
          <span className="rounded-md bg-background px-1.5 py-0.5 text-xs font-medium tabular-nums text-muted-foreground ring-1 ring-border">
            {group.items.length}
          </span>
          {group.explain ? <span className="hidden min-w-0 flex-1 truncate text-xs text-muted-foreground xl:block">{group.explain}</span> : null}
        </button>
      </CollapsibleTrigger>
      <CollapsibleContent>
        <ul>
          {shown.map((it) => (
            <ItemRow key={it.id} item={it} />
          ))}
        </ul>
        {group.items.length > PER_GROUP ? (
          <button type="button" className="w-full border-t px-4 py-2 text-left text-xs text-primary hover:bg-muted/50" onClick={() => setAll((v) => !v)}>
            {all ? "Show fewer" : `Show all ${group.items.length}`}
          </button>
        ) : null}
      </CollapsibleContent>
    </Collapsible>
  )
}

/** Everything the agent could not simply move, grouped by primary reason, each with why, facts and evidence. */
export function ExceptionsInbox({ groups }: { groups: ExceptionGroupView[] }) {
  const total = groups.reduce((n, g) => n + g.items.length, 0)
  return (
    <Panel title="Exceptions inbox" count={total} description="Grouped by the main reason the agent did not propose a plain move.">
      {groups.length === 0 ? (
        <EmptyPanel className="m-4 border-0" title="No open exceptions" hint="Every proposal in this scope is either routine or already decided." />
      ) : (
        groups.map((g, i) => <Group key={g.reason} group={g} defaultOpen={i < 2} />)
      )}
    </Panel>
  )
}
