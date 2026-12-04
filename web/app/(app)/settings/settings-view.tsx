"use client"

import * as React from "react"
import Link from "next/link"
import { MonitorIcon, MoonIcon, SunIcon } from "lucide-react"
import { useTheme } from "next-themes"

import { Page } from "@/components/shared/page-header"
import { EmptyPanel, Query } from "@/components/shared/states"
import { StatusDot } from "@/components/shared/status-badge"
import { Mono } from "@/components/shared/system-badge"
import { useApp } from "@/components/shell/providers"
import { Badge } from "@/components/ui/badge"
import { Button } from "@/components/ui/button"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Skeleton } from "@/components/ui/skeleton"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { ApiError } from "@/lib/api/core"
import { useApiQuery } from "@/lib/api/hooks"
import { assistantStatusSchema, connectionsSchema, profileSchema, type Profile } from "@/lib/api/settings"
import { GLOSSARY, PERSONAS, SITES } from "@/lib/domain"
import { titleCase } from "@/lib/fmt"
import { cn } from "@/lib/utils"

/** True once the page runs in the browser, without a state update inside an effect. */
function useMounted() {
  return React.useSyncExternalStore(
    () => () => undefined,
    () => true,
    () => false
  )
}

function Section({ title, description, children }: { title: string; description?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="flex flex-col gap-3">
      <div>
        <h2 className="text-base font-semibold">{title}</h2>
        {description ? <p className="text-sm text-muted-foreground">{description}</p> : null}
      </div>
      {children}
    </section>
  )
}

function SettingRow({ label, hint, children }: { label: string; hint?: React.ReactNode; children: React.ReactNode }) {
  return (
    <div className="flex flex-wrap items-center justify-between gap-3 border-b px-4 py-3 last:border-b-0">
      <div className="min-w-0">
        <div className="text-sm font-medium">{label}</div>
        {hint ? <div className="max-w-xl text-sm text-muted-foreground">{hint}</div> : null}
      </div>
      <div className="shrink-0">{children}</div>
    </div>
  )
}

function DataTable({ head, children, className }: { head: string[]; children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("overflow-hidden rounded-lg border", className)}>
      <Table>
        <TableHeader className="bg-muted/50">
          <TableRow>
            {head.map((c) => (
              <TableHead key={c} className="whitespace-nowrap text-xs font-medium uppercase tracking-wide text-muted-foreground">
                {c}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>{children}</TableBody>
      </Table>
    </div>
  )
}

/* ------------------------------------------------------------------ General */

const THEMES = [
  { value: "light", label: "Light", icon: SunIcon },
  { value: "dark", label: "Dark", icon: MoonIcon },
  { value: "system", label: "System", icon: MonitorIcon },
] as const

function Appearance() {
  const { theme, setTheme } = useTheme()
  const mounted = useMounted()
  return (
    <Section title="Appearance">
      <div className="rounded-lg border bg-card">
        <SettingRow label="Theme" hint="Light, dark or follow the system. The shortcut D toggles light and dark.">
          <div className="inline-flex rounded-lg border p-0.5" role="group" aria-label="Theme">
            {THEMES.map((t) => {
              const active = mounted && theme === t.value
              return (
                <Button key={t.value} size="sm" variant={active ? "secondary" : "ghost"} aria-pressed={active} onClick={() => setTheme(t.value)}>
                  <t.icon data-icon="inline-start" />
                  {t.label}
                </Button>
              )
            })}
          </div>
        </SettingRow>
      </div>
    </Section>
  )
}

function ActingAs() {
  const { persona, setPersona, site, setSite, actor } = useApp()
  const current = PERSONAS.find((p) => p.id === persona)
  return (
    <Section title="Session" description="Who you act as and which plant the screens focus on. Both are remembered in this browser.">
      <div className="rounded-lg border bg-card">
        <SettingRow label="Acting persona" hint={`Writes are recorded as ${actor}${current ? `, ${current.role}` : ""}.`}>
          <Select
            value={persona}
            onValueChange={(v) => {
              const p = PERSONAS.find((x) => x.id === v)
              if (p) setPersona(p.id)
            }}
          >
            <SelectTrigger className="w-64" aria-label="Acting persona">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              {PERSONAS.map((p) => (
                <SelectItem key={p.id} value={p.id}>
                  {p.name}, {p.role}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </SettingRow>
        <SettingRow label="Default site" hint="Limits proposals, the overview and the value screens to one plant, or shows both.">
          <Select value={site} onValueChange={setSite}>
            <SelectTrigger className="w-64" aria-label="Default site">
              <SelectValue />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All plants</SelectItem>
              {SITES.map((s) => (
                <SelectItem key={s.plant} value={s.plant}>
                  {s.plant} {s.name}
                </SelectItem>
              ))}
            </SelectContent>
          </Select>
        </SettingRow>
        {current ? (
          <SettingRow label="Your home screen" hint={`The workspace for the ${current.role.toLowerCase()} role.`}>
            <Button asChild variant="outline" size="sm">
              <Link href={current.home}>Open {current.name}&apos;s workspace</Link>
            </Button>
          </SettingRow>
        ) : null}
      </div>
    </Section>
  )
}

/* ------------------------------------------------------------------ Systems */

function AssistantStatus() {
  const q = useApiQuery("/assistant/status", assistantStatusSchema, { retry: false })
  return (
    <Section title="Operator assistant" description="The assistant answers questions about proposals, parts and executions. It never writes: it drafts, and a named person submits.">
      {q.isPending ? (
        <Skeleton className="h-24 w-full" />
      ) : q.isError ? (
        q.error instanceof ApiError && q.error.status === 404 ? (
          <EmptyPanel title="The assistant is not available" hint={<>This console does not serve <span className="font-mono text-foreground">GET /api/assistant/status</span>.</>} className="py-8" />
        ) : (
          <EmptyPanel title="The assistant status could not be read" hint={q.error.message} className="py-8" />
        )
      ) : (
        <div className="rounded-lg border bg-card">
          <SettingRow label="Mode" hint={q.data.mode === "llm" ? "Answers are composed by a language model from tool results." : "Answers come from deterministic rules over the console data."}>
            <Badge variant={q.data.mode === "llm" ? "default" : "secondary"}>{q.data.mode === "llm" ? "Language model" : "Rules"}</Badge>
          </SettingRow>
          <SettingRow label="Language model requested">
            <span className="text-sm">{q.data.llm_requested ? "Yes" : "No"}</span>
          </SettingRow>
          <SettingRow label="Language model configured">
            <span className="text-sm">{q.data.llm_configured ? "Yes" : "No"}</span>
          </SettingRow>
          {q.data.writes ? (
            <SettingRow label="Writes">
              <span className="max-w-md text-sm text-muted-foreground">{q.data.writes}</span>
            </SettingRow>
          ) : null}
        </div>
      )}
    </Section>
  )
}

function Connections() {
  const q = useApiQuery("/connections", connectionsSchema, { refetchInterval: 20_000 })
  return (
    <Section title="Connection modes" description="Whether each system is a mock or a real connection, and whether it answers now.">
      <Query q={q} skeleton={<Skeleton className="h-32 w-full" />}>
        {(d) => (
          <>
            <DataTable head={["System", "Mode", "Base URL", "Health", "Latency", "Detail"]}>
              {d.systems.map((s) => (
                <TableRow key={s.name}>
                  <TableCell className="font-medium">{s.name}</TableCell>
                  <TableCell>
                    <Badge variant={s.mode === "real" ? "default" : "secondary"}>{titleCase(s.mode)}</Badge>
                  </TableCell>
                  <TableCell>{s.base_url ? <Mono>{s.base_url}</Mono> : "n/a"}</TableCell>
                  <TableCell>
                    <span className="inline-flex items-center gap-2">
                      <StatusDot tone={s.healthy === null || s.healthy === undefined ? "neutral" : s.healthy ? "success" : "danger"} />
                      {s.healthy === null || s.healthy === undefined ? "Unknown" : s.healthy ? "Healthy" : "Unreachable"}
                    </span>
                  </TableCell>
                  <TableCell className="tabular-nums">{s.latency_ms === null || s.latency_ms === undefined ? "n/a" : `${s.latency_ms} ms`}</TableCell>
                  <TableCell className="max-w-md whitespace-normal text-muted-foreground">{s.detail ?? ""}</TableCell>
                </TableRow>
              ))}
            </DataTable>
            <p className="text-sm text-muted-foreground">
              Real execution against a live SAP or Maximo is {d.execute_allowed_real ? "allowed" : "not allowed"} by this console.{" "}
              <Link href="/connections" className="text-primary underline-offset-4 hover:underline">
                Open connections
              </Link>
            </p>
          </>
        )}
      </Query>
    </Section>
  )
}

/* ------------------------------------------------------------------ Customer profile */

function ProfileTables({ p }: { p: Profile }) {
  const plants = Object.entries(p.plants ?? {})
  const people = p.people ?? []
  const approvers = Object.entries(p.approvers ?? {})
  const roleTitle = new Map(people.map((x): [string, string] => [x.role ?? "", x.title ?? titleCase(x.role ?? "")]))
  return (
    <div className="flex flex-col gap-8">
      <div className="grid grid-cols-2 gap-x-6 gap-y-3 rounded-lg border bg-card p-4 md:grid-cols-4">
        {[
          ["Customer", p.customer?.name],
          ["Business", p.customer?.business],
          ["Headquarters", p.customer?.hq],
          ["Email domain", p.customer?.email_domain],
        ].map(([k, v]) => (
          <div key={k} className="min-w-0">
            <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{k}</div>
            <div className="mt-1 break-words text-sm">{v || "n/a"}</div>
          </div>
        ))}
      </div>

      <Section title="Plants and storage locations" description="SAP plants with their storage locations, and the Maximo site each one maps to.">
        <DataTable head={["Plant", "Name", "Maximo site", "Location", "Storage locations"]}>
          {plants.map(([id, pl]) => (
            <TableRow key={id}>
              <TableCell>
                <Mono>{id}</Mono>
              </TableCell>
              <TableCell className="font-medium">{pl.name}</TableCell>
              <TableCell>{pl.site ? <Mono>{pl.site}</Mono> : "n/a"}</TableCell>
              <TableCell>{[pl.city, pl.state].filter(Boolean).join(", ") || "n/a"}</TableCell>
              <TableCell className="whitespace-normal">
                <span className="flex flex-wrap gap-x-4 gap-y-1">
                  {Object.entries(pl.slocs ?? {}).map(([code, name]) => (
                    <span key={code}>
                      <Mono>{code}</Mono> <span className="text-muted-foreground">{name}</span>
                    </span>
                  ))}
                </span>
              </TableCell>
            </TableRow>
          ))}
        </DataTable>
      </Section>

      <Section title="People and roles">
        <DataTable head={["Name", "Title", "Role", "Plant", "Maximo site", "Email"]}>
          {people.map((x) => (
            <TableRow key={x.id ?? x.name}>
              <TableCell className="font-medium">{x.name}</TableCell>
              <TableCell>{x.title ?? "n/a"}</TableCell>
              <TableCell>
                <Mono>{x.role ?? "n/a"}</Mono>
              </TableCell>
              <TableCell>{x.plant ?? "n/a"}</TableCell>
              <TableCell>{x.site ?? "n/a"}</TableCell>
              <TableCell className="text-muted-foreground">{x.email ?? "n/a"}</TableCell>
            </TableRow>
          ))}
        </DataTable>
      </Section>

      <Section title="Who approves what" description="The role the policy sends each kind of proposal to.">
        <DataTable head={["Trigger", "Role", "Held by"]}>
          {approvers.map(([trigger, role]) => (
            <TableRow key={trigger}>
              <TableCell className="font-medium">{titleCase(trigger)}</TableCell>
              <TableCell>
                <Mono>{role}</Mono>
              </TableCell>
              <TableCell>
                {people
                  .filter((x) => x.role === role)
                  .map((x) => x.name)
                  .join(", ") || "n/a"}
                {roleTitle.get(role) ? <span className="ml-2 text-muted-foreground">{roleTitle.get(role)}</span> : null}
              </TableCell>
            </TableRow>
          ))}
        </DataTable>
      </Section>
    </div>
  )
}

function Glossary() {
  const terms = Object.entries(GLOSSARY).filter(([k]) => !k.endsWith("_NOTE"))
  return (
    <Section title="Glossary" description="The SAP, Maximo and process terms used on every screen. Hover an underlined term anywhere in the product to see the same text.">
      <DataTable head={["Term", "Meaning"]}>
        {terms.map(([term, meaning]) => (
          <TableRow key={term}>
            <TableCell className="w-32 align-top">
              <Mono className="font-semibold">{term}</Mono>
            </TableCell>
            <TableCell className="whitespace-normal">{meaning}</TableCell>
          </TableRow>
        ))}
      </DataTable>
    </Section>
  )
}

export function SettingsView() {
  const profile = useApiQuery("/profile", profileSchema)
  return (
    <Page title="Settings" description="Appearance, who you act as, the status of the connected systems, the customer profile and the glossary.">
      <Tabs defaultValue="general" className="gap-6">
        <TabsList variant="line" className="h-9 w-full justify-start border-b">
          {[
            ["general", "General"],
            ["systems", "Systems"],
            ["profile", "Customer profile"],
            ["glossary", "Glossary"],
          ].map(([v, label]) => (
            <TabsTrigger key={v} value={v} className="flex-none px-3">
              {label}
            </TabsTrigger>
          ))}
        </TabsList>
        <TabsContent value="general" className="flex max-w-3xl flex-col gap-8">
          <Appearance />
          <ActingAs />
        </TabsContent>
        <TabsContent value="systems" className="flex max-w-5xl flex-col gap-8">
          <Connections />
          <AssistantStatus />
        </TabsContent>
        <TabsContent value="profile" className="max-w-5xl">
          <Query q={profile} skeleton={<Skeleton className="h-64 w-full" />}>
            {(p) => <ProfileTables p={p} />}
          </Query>
        </TabsContent>
        <TabsContent value="glossary" className="max-w-4xl">
          <Glossary />
        </TabsContent>
      </Tabs>
    </Page>
  )
}
