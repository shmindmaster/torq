"use client"

import * as React from "react"
import { useRouter } from "next/navigation"
import { useQuery } from "@tanstack/react-query"
import { z } from "zod"
import { BotIcon } from "lucide-react"

import { useApp } from "@/components/shell/providers"
import { NavIcon } from "@/components/shell/nav-icons"
import { StatusBadge } from "@/components/shared/status-badge"
import {
  Command,
  CommandDialog,
  CommandEmpty,
  CommandGroup,
  CommandInput,
  CommandItem,
  CommandList,
  CommandSeparator,
} from "@/components/ui/command"
import { Kbd } from "@/components/ui/kbd"
import { apiGet, loose } from "@/lib/api/core"
import { NAV, PERSONAS, PROPOSAL_TYPES } from "@/lib/domain"
import { fmtUsd } from "@/lib/fmt"
import { proposalHref } from "@/lib/links"

const MAX_PROPOSALS = 60

const proposalsSchema = loose({
  proposals: z.array(
    loose({
      id: z.string(),
      item: z.string().nullish(),
      type: z.string().nullish(),
      status: z.string().nullish(),
      value: z.number().nullish(),
    })
  ),
})

export function CommandPalette({
  open,
  onOpenChange,
  onOpenAssistant,
}: {
  open: boolean
  onOpenChange: (open: boolean) => void
  onOpenAssistant: () => void
}) {
  const router = useRouter()
  const { persona, setPersona } = useApp()

  // A separate cache key keeps this list independent of any page's own /proposals query; the "/proposals" prefix still invalidates it.
  const proposals = useQuery({
    queryKey: ["api-palette", "/proposals"],
    queryFn: ({ signal }) => apiGet("/proposals", proposalsSchema, signal),
    enabled: open,
    staleTime: 10_000,
    retry: false,
  })

  const go = React.useCallback(
    (href: string) => {
      onOpenChange(false)
      router.push(href)
    },
    [onOpenChange, router]
  )

  const rows = (proposals.data?.proposals ?? []).slice(0, MAX_PROPOSALS)

  return (
    <CommandDialog
      open={open}
      onOpenChange={onOpenChange}
      title="Command palette"
      description="Jump to a page, a proposal or a persona, or ask the assistant."
      className="sm:max-w-xl"
    >
      <Command>
        <CommandInput placeholder="Search pages, proposals, personas and actions" />
        <CommandList className="max-h-96">
          <CommandEmpty>No matches.</CommandEmpty>

          <CommandGroup heading="Actions">
            <CommandItem
              value="ask the assistant question help"
              onSelect={() => {
                onOpenChange(false)
                onOpenAssistant()
              }}
            >
              <BotIcon />
              <span>Ask the assistant...</span>
            </CommandItem>
          </CommandGroup>
          <CommandSeparator />

          {NAV.map((group) => (
            <CommandGroup key={group.label} heading={`Pages: ${group.label}`}>
              {group.items.map((item) => (
                <CommandItem key={item.href} value={`page ${item.title} ${group.label}`} keywords={[item.href]} onSelect={() => go(item.href)}>
                  <NavIcon name={item.icon} />
                  <span>{item.title}</span>
                  <span className="ml-auto font-mono text-xs text-muted-foreground">{item.href}</span>
                </CommandItem>
              ))}
            </CommandGroup>
          ))}
          <CommandSeparator />

          <CommandGroup heading="Proposals">
            {proposals.isPending ? (
              <div className="px-2 py-1.5 text-sm text-muted-foreground">Loading proposals...</div>
            ) : proposals.isError ? (
              <div className="px-2 py-1.5 text-sm text-muted-foreground">{`Proposals could not be loaded: ${proposals.error.message}`}</div>
            ) : (
              rows.map((p) => (
                <CommandItem
                  key={p.id}
                  value={`proposal ${p.id} ${p.item ?? ""} ${p.status ?? ""} ${p.type ?? ""}`}
                  onSelect={() => go(proposalHref(p.id))}
                >
                  <span className="font-mono text-[0.8125rem] tabular-nums">{p.id}</span>
                  <span className="truncate font-medium">{p.item ?? ""}</span>
                  <span className="truncate text-xs text-muted-foreground">{p.type ? (PROPOSAL_TYPES[p.type]?.label ?? p.type) : ""}</span>
                  <span className="ml-auto flex shrink-0 items-center gap-2">
                    {typeof p.value === "number" ? <span className="text-xs tabular-nums text-muted-foreground">{fmtUsd(p.value)}</span> : null}
                    <StatusBadge status={p.status} />
                  </span>
                </CommandItem>
              ))
            )}
          </CommandGroup>
          <CommandSeparator />

          <CommandGroup heading="Switch persona">
            {PERSONAS.map((p) => (
              <CommandItem
                key={p.id}
                value={`persona ${p.name} ${p.role}`}
                onSelect={() => {
                  setPersona(p.id)
                  go(p.home)
                }}
              >
                <span className="font-medium">{p.name}</span>
                <span className="text-xs text-muted-foreground">{p.role}</span>
                {p.id === persona ? <span className="ml-auto text-xs text-muted-foreground">Current</span> : null}
              </CommandItem>
            ))}
          </CommandGroup>
        </CommandList>
        <div className="flex items-center gap-3 border-t px-2 py-1.5 text-xs text-muted-foreground">
          <span className="inline-flex items-center gap-1">
            <Kbd>↑</Kbd>
            <Kbd>↓</Kbd> navigate
          </span>
          <span className="inline-flex items-center gap-1">
            <Kbd>Enter</Kbd> open
          </span>
          <span className="inline-flex items-center gap-1">
            <Kbd>Esc</Kbd> close
          </span>
        </div>
      </Command>
    </CommandDialog>
  )
}
