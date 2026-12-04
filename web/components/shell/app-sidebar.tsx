"use client"

import Link from "next/link"
import { usePathname } from "next/navigation"
import { BoxesIcon } from "lucide-react"

import {
  Sidebar, SidebarContent, SidebarFooter, SidebarGroup, SidebarGroupContent, SidebarGroupLabel, SidebarHeader,
  SidebarMenu, SidebarMenuButton, SidebarMenuItem, SidebarRail,
} from "@/components/ui/sidebar"
import { NAV, PERSONAS, type NavItem } from "@/lib/domain"
import { useApp } from "@/components/shell/providers"
import { NavIcon } from "@/components/shell/nav-icons"

function isActive(pathname: string, href: string) {
  return href === "/" ? pathname === "/" : pathname === href || pathname.startsWith(`${href}/`)
}

export function AppSidebar() {
  const pathname = usePathname()
  const { persona } = useApp()
  const me = PERSONAS.find((p) => p.id === persona)!
  const flat = NAV.flatMap((g) => g.items)
  const forYou: NavItem[] = me.emphasis
    .map((href) => flat.find((i) => i.href === href) ?? (href.startsWith("/workspace") ? { title: `${me.role} home`, href, icon: "layout-dashboard" } : null))
    .filter((x): x is NavItem => !!x)

  const group = (label: string, items: NavItem[]) => (
    <SidebarGroup key={label}>
      <SidebarGroupLabel>{label}</SidebarGroupLabel>
      <SidebarGroupContent>
        <SidebarMenu>
          {items.map((item) => (
            <SidebarMenuItem key={`${label}-${item.href}`}>
              <SidebarMenuButton asChild isActive={isActive(pathname, item.href)} tooltip={item.title}>
                <Link href={item.href}>
                  <NavIcon name={item.icon} />
                  <span>{item.title}</span>
                </Link>
              </SidebarMenuButton>
            </SidebarMenuItem>
          ))}
        </SidebarMenu>
      </SidebarGroupContent>
    </SidebarGroup>
  )

  return (
    <Sidebar collapsible="icon">
      <SidebarHeader>
        <SidebarMenu>
          <SidebarMenuItem>
            <SidebarMenuButton size="lg" asChild>
              <Link href="/">
                <div className="flex aspect-square size-8 items-center justify-center rounded-lg bg-primary text-primary-foreground">
                  <BoxesIcon className="size-4" />
                </div>
                <div className="grid flex-1 text-left text-sm leading-tight">
                  <span className="truncate font-semibold">Torq</span>
                  <span className="truncate text-xs text-muted-foreground">Ostrander Specialty Chemicals</span>
                </div>
              </Link>
            </SidebarMenuButton>
          </SidebarMenuItem>
        </SidebarMenu>
      </SidebarHeader>
      <SidebarContent>
        {group(`For ${me.name.split(" ")[0]}`, forYou)}
        {NAV.map((g) => group(g.label, g.items))}
      </SidebarContent>
      <SidebarFooter>
        <div className="px-2 py-1 text-xs text-muted-foreground group-data-[collapsible=icon]:hidden">
          Approval-gated. Every write is audited.
        </div>
      </SidebarFooter>
      <SidebarRail />
    </Sidebar>
  )
}
