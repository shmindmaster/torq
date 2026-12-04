"use client"

import * as React from "react"

import { SidebarInset, SidebarProvider } from "@/components/ui/sidebar"
import { AppSidebar } from "@/components/shell/app-sidebar"
import { Topbar } from "@/components/shell/topbar"
import { CommandPalette } from "@/components/shell/command-palette"
import { AssistantSheet } from "@/components/assistant/assistant-sheet"
import { SkeletonRows } from "@/components/shared/states"

export function AppShell({ children }: { children: React.ReactNode }) {
  const [palette, setPalette] = React.useState(false)
  const [assistant, setAssistant] = React.useState(false)

  React.useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === "k") {
        e.preventDefault()
        setPalette((o) => !o)
      }
    }
    window.addEventListener("keydown", onKey)
    return () => window.removeEventListener("keydown", onKey)
  }, [])

  return (
    <SidebarProvider>
      <AppSidebar />
      <SidebarInset className="min-w-0">
        <Topbar onOpenPalette={() => setPalette(true)} onOpenAssistant={() => setAssistant(true)} />
        <main id="main" className="min-w-0 flex-1">
          <React.Suspense fallback={<div className="p-6"><SkeletonRows rows={8} /></div>}>{children}</React.Suspense>
        </main>
      </SidebarInset>
      <CommandPalette open={palette} onOpenChange={setPalette} onOpenAssistant={() => setAssistant(true)} />
      <AssistantSheet open={assistant} onOpenChange={setAssistant} />
    </SidebarProvider>
  )
}
