"use client"

import * as React from "react"
import { QueryClient, QueryClientProvider } from "@tanstack/react-query"

import { PERSONAS, type PersonaId } from "@/lib/domain"

const AppContext = React.createContext<{
  persona: PersonaId
  setPersona: (p: PersonaId) => void
  /** "all" or a plant number such as "1710". */
  site: string
  setSite: (s: string) => void
  /** The acting person's name, sent as `approver` on every write. */
  actor: string
} | null>(null)

export function useApp() {
  const ctx = React.useContext(AppContext)
  if (!ctx) throw new Error("useApp must be used inside <Providers>")
  return ctx
}

function readStore(key: string): string | null {
  try {
    return window.localStorage.getItem(key)
  } catch {
    return null
  }
}
function writeStore(key: string, value: string) {
  try {
    window.localStorage.setItem(key, value)
  } catch {
    /* storage unavailable: the choice lasts for this tab only */
  }
}

export function Providers({ children }: { children: React.ReactNode }) {
  const [client] = React.useState(
    () =>
      new QueryClient({
        defaultOptions: { queries: { staleTime: 5_000, retry: 1, refetchOnWindowFocus: false } },
      })
  )
  const [persona, setPersonaState] = React.useState<PersonaId>("approver")
  const [site, setSiteState] = React.useState("all")
  // Hold the UI back until the stored persona is read, so no write can be recorded for the wrong approver.
  const [ready, setReady] = React.useState(false)

  React.useEffect(() => {
    const p = readStore("mro.persona") as PersonaId | null
    if (p && PERSONAS.some((x) => x.id === p)) setPersonaState(p)
    const s = readStore("mro.site")
    if (s) setSiteState(s)
    setReady(true)
  }, [])

  const value = React.useMemo(
    () => ({
      persona,
      setPersona: (p: PersonaId) => {
        setPersonaState(p)
        writeStore("mro.persona", p)
      },
      site,
      setSite: (s: string) => {
        setSiteState(s)
        writeStore("mro.site", s)
      },
      actor: PERSONAS.find((p) => p.id === persona)?.name ?? "console-user",
    }),
    [persona, site]
  )

  return (
    <QueryClientProvider client={client}>
      <AppContext.Provider value={value}>{ready ? children : null}</AppContext.Provider>
    </QueryClientProvider>
  )
}
