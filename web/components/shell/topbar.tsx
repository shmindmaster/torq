"use client"

import * as React from "react"
import Link from "next/link"
import { usePathname, useRouter } from "next/navigation"
import { useTheme } from "next-themes"
import { z } from "zod"
import { BotIcon, BuildingIcon, ChevronsUpDownIcon, MoonIcon, SearchIcon, SunIcon } from "lucide-react"

import { Avatar, AvatarFallback } from "@/components/ui/avatar"
import { Badge } from "@/components/ui/badge"
import { Breadcrumb, BreadcrumbItem, BreadcrumbLink, BreadcrumbList, BreadcrumbPage, BreadcrumbSeparator } from "@/components/ui/breadcrumb"
import { Button } from "@/components/ui/button"
import { DropdownMenu, DropdownMenuContent, DropdownMenuItem, DropdownMenuLabel, DropdownMenuRadioGroup, DropdownMenuRadioItem, DropdownMenuSeparator, DropdownMenuTrigger } from "@/components/ui/dropdown-menu"
import { Kbd } from "@/components/ui/kbd"
import { Separator } from "@/components/ui/separator"
import { SidebarTrigger } from "@/components/ui/sidebar"
import { Tooltip, TooltipContent, TooltipTrigger } from "@/components/ui/tooltip"
import { useApiQuery } from "@/lib/api/hooks"
import { loose } from "@/lib/api/core"
import { PERSONAS, SITES } from "@/lib/domain"
import { titleCase } from "@/lib/fmt"
import { useApp } from "@/components/shell/providers"

const connectionsSchema = loose({
  systems: z.array(loose({ name: z.string(), mode: z.string(), healthy: z.boolean().nullish() })),
})

function initials(name: string) {
  return name.split(" ").map((p) => p[0]).slice(0, 2).join("")
}

function Crumbs() {
  const pathname = usePathname()
  const parts = pathname.split("/").filter(Boolean)
  if (!parts.length) {
    return (
      <Breadcrumb>
        <BreadcrumbList>
          <BreadcrumbItem><BreadcrumbPage>Overview</BreadcrumbPage></BreadcrumbItem>
        </BreadcrumbList>
      </Breadcrumb>
    )
  }
  return (
    <Breadcrumb>
      <BreadcrumbList>
        {parts.map((p, i) => {
          const href = `/${parts.slice(0, i + 1).join("/")}`
          const last = i === parts.length - 1
          const label = /^[A-Z]-?[0-9A-F]{4,}|^\d|^[A-Z]{2,}-/.test(p) ? p : titleCase(p)
          return (
            <React.Fragment key={href}>
              {i > 0 ? <BreadcrumbSeparator /> : null}
              <BreadcrumbItem>
                {last ? <BreadcrumbPage>{label}</BreadcrumbPage> : <BreadcrumbLink asChild><Link href={href}>{label}</Link></BreadcrumbLink>}
              </BreadcrumbItem>
            </React.Fragment>
          )
        })}
      </BreadcrumbList>
    </Breadcrumb>
  )
}

export function Topbar({ onOpenPalette, onOpenAssistant }: { onOpenPalette: () => void; onOpenAssistant: () => void }) {
  const { persona, setPersona, site, setSite } = useApp()
  const router = useRouter()
  const { resolvedTheme, setTheme } = useTheme()
  const conn = useApiQuery("/connections", connectionsSchema, { refetchInterval: 15_000 })
  const sap = conn.data?.systems.find((s) => s.name.toLowerCase().includes("sap"))
  const me = PERSONAS.find((p) => p.id === persona)!
  const siteLabel = site === "all" ? "All plants" : `${site} ${SITES.find((s) => s.plant === site)?.name ?? ""}`

  return (
    <header className="sticky top-0 z-30 flex h-14 shrink-0 items-center gap-2 border-b bg-background/85 px-3 backdrop-blur sm:px-4">
      <SidebarTrigger className="-ml-1 shrink-0" />
      <Separator orientation="vertical" className="mx-0.5 h-5 shrink-0 sm:mx-1" />
      {/* No room for it on a phone, where each page has its own title and back link. */}
      <div className="hidden min-w-0 overflow-hidden sm:block">
        <Crumbs />
      </div>
      <div className="ml-auto flex shrink-0 items-center gap-1.5 sm:gap-2">
        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="outline" size="sm" aria-label="Switch site">
              <BuildingIcon data-icon="inline-start" />
              <span className="hidden md:inline">{siteLabel}</span>
              <ChevronsUpDownIcon data-icon="inline-end" className="hidden md:inline" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-64">
            <DropdownMenuLabel>Site</DropdownMenuLabel>
            <DropdownMenuRadioGroup value={site} onValueChange={setSite}>
              <DropdownMenuRadioItem value="all">All plants</DropdownMenuRadioItem>
              {SITES.map((s) => (
                <DropdownMenuRadioItem key={s.plant} value={s.plant}>
                  <span className="font-mono text-xs">{s.plant}</span>&nbsp;{s.name}
                  <span className="ml-auto pl-3 text-xs text-muted-foreground">{s.city}</span>
                </DropdownMenuRadioItem>
              ))}
            </DropdownMenuRadioGroup>
          </DropdownMenuContent>
        </DropdownMenu>

        <DropdownMenu>
          <DropdownMenuTrigger asChild>
            <Button variant="outline" size="sm" aria-label="Switch persona">
              <Avatar className="size-5">
                <AvatarFallback className="text-[10px]">{initials(me.name)}</AvatarFallback>
              </Avatar>
              <span className="hidden sm:inline">{me.name}</span>
              <Badge variant="secondary" className="hidden md:inline-flex">{me.role}</Badge>
              <ChevronsUpDownIcon data-icon="inline-end" />
            </Button>
          </DropdownMenuTrigger>
          <DropdownMenuContent align="end" className="w-72">
            <DropdownMenuLabel>Act as</DropdownMenuLabel>
            <DropdownMenuSeparator />
            {PERSONAS.map((p) => (
              <DropdownMenuItem
                key={p.id}
                onSelect={() => {
                  setPersona(p.id)
                  router.push(p.home)
                }}
              >
                <Avatar className="size-6">
                  <AvatarFallback className="text-[10px]">{initials(p.name)}</AvatarFallback>
                </Avatar>
                <div className="flex flex-col">
                  <span className="text-sm">{p.name}</span>
                  <span className="text-xs text-muted-foreground">{p.role}</span>
                </div>
                {p.id === persona ? <span className="ml-auto text-xs text-muted-foreground">Current</span> : null}
              </DropdownMenuItem>
            ))}
          </DropdownMenuContent>
        </DropdownMenu>

        <Tooltip>
          <TooltipTrigger asChild>
            <Badge
              variant="outline"
              data-testid="sap-mode-badge"
              className={sap?.mode?.toLowerCase() === "mock" ? "shrink-0 gap-1.5 border-amber-500/40 px-1.5 text-amber-700 sm:px-2 dark:text-amber-300" : "shrink-0 gap-1.5 border-emerald-500/40 px-1.5 text-emerald-700 sm:px-2 dark:text-emerald-300"}
            >
              <span aria-hidden="true" className={`size-1.5 rounded-full ${sap?.healthy === false ? "bg-red-500" : "bg-emerald-500"}`} />
              {/* Compact on small screens, full text from lg up: the live-system signal stays visible at every width. */}
              <span aria-hidden="true" className="lg:hidden">{sap ? (sap.mode.toLowerCase() === "mock" ? "SAP Mock" : "SAP Live") : "SAP …"}</span>
              <span className="sr-only lg:not-sr-only">{sap ? (sap.mode.toLowerCase() === "mock" ? "SAP: Mock" : "SAP: Live S/4HANA") : "SAP: checking"}</span>
            </Badge>
          </TooltipTrigger>
          <TooltipContent>{sap ? `${sap.name} in ${sap.mode} mode, ${sap.healthy === false ? "unreachable" : "reachable"}` : "Reading connection status"}</TooltipContent>
        </Tooltip>

        <Button variant="outline" size="sm" onClick={onOpenPalette} aria-label="Open command palette" className="text-muted-foreground">
          <SearchIcon data-icon="inline-start" />
          <span className="hidden lg:inline">Search</span>
          <Kbd className="hidden lg:inline-flex">Ctrl K</Kbd>
        </Button>
        <Button size="sm" onClick={onOpenAssistant} aria-label="Open assistant">
          <BotIcon data-icon="inline-start" />
          <span className="hidden sm:inline">Assistant</span>
        </Button>
        <Button variant="ghost" size="icon" className="size-8" aria-label="Toggle theme" onClick={() => setTheme(resolvedTheme === "dark" ? "light" : "dark")}>
          <SunIcon className="dark:hidden" />
          <MoonIcon className="hidden dark:block" />
        </Button>
      </div>
    </header>
  )
}
