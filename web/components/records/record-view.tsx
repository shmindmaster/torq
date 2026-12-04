"use client"

import * as React from "react"
import Link from "next/link"
import { AlertTriangleIcon, InfoIcon } from "lucide-react"
import type { UseQueryResult } from "@tanstack/react-query"

import { Alert, AlertDescription, AlertTitle } from "@/components/ui/alert"
import {
  Breadcrumb,
  BreadcrumbItem,
  BreadcrumbLink,
  BreadcrumbList,
  BreadcrumbPage,
  BreadcrumbSeparator,
} from "@/components/ui/breadcrumb"
import { Skeleton } from "@/components/ui/skeleton"
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { EmptyPanel, ErrorPanel } from "@/components/shared/states"
import { describeRecordError, type RecordKind } from "@/lib/api/records"
import { cn } from "@/lib/utils"

/* ------------------------------------------------------------------ spec types */

export type Crumb = { label: string; href?: string }

/** One label and value pair of the header grid or a fields section. */
export type RecordField = { label: React.ReactNode; value: React.ReactNode; wide?: boolean }

export type TableColumn = {
  id: string
  header: React.ReactNode
  className?: string
  align?: "left" | "right"
  cell: (row: unknown, index: number) => React.ReactNode
}

/** A type-erased table. Build one with `defineTable<Row>()` so the cell functions stay typed. */
export type TableSpec = {
  columns: TableColumn[]
  rows: unknown[]
  empty: string
  rowKey: (row: unknown, index: number) => string
}

export function defineTable<R>(spec: {
  columns: {
    id: string
    header: React.ReactNode
    className?: string
    align?: "left" | "right"
    cell: (row: R, index: number) => React.ReactNode
  }[]
  rows: R[]
  empty: string
  rowKey: (row: R, index: number) => string
}): TableSpec {
  return spec as unknown as TableSpec
}

export type RecordNotice = { tone?: "info" | "warning"; title: string; body: React.ReactNode }

export type RecordSection =
  | { type: "fields"; title?: React.ReactNode; fields: RecordField[] }
  | { type: "table"; title?: React.ReactNode; note?: React.ReactNode; table: TableSpec }
  | { type: "notice"; notice: RecordNotice }

export type RecordTab = { id: string; label: string; count?: number; sections: RecordSection[] }

export type RecordSpec = {
  /** Small label above the title, for example "Work order". */
  kind: string
  title: React.ReactNode
  subtitle?: React.ReactNode
  /** Status chip next to the title. */
  status?: React.ReactNode
  crumbs: Crumb[]
  header: RecordField[]
  notices?: RecordNotice[]
  tabs: RecordTab[]
}

/* ------------------------------------------------------------------ small helpers */

/** A link to another record or page: plain text with a primary colour and an underline on hover. */
export function RecLink({ href, children, className }: { href: string; children: React.ReactNode; className?: string }) {
  return (
    <Link href={href} className={cn("font-mono text-[0.8125rem] tabular-nums text-primary underline-offset-4 hover:underline focus-visible:underline", className)}>
      {children}
    </Link>
  )
}

/** "n/a" for a missing value, so a blank is never mistaken for zero. */
export function orNa(v: React.ReactNode) {
  return v === null || v === undefined || v === "" ? <span className="text-muted-foreground">n/a</span> : v
}

export function fmtQty(n: number | null | undefined) {
  return n === null || n === undefined ? "n/a" : n.toLocaleString("en-US", { maximumFractionDigits: 3 })
}

function NoticeBox({ notice }: { notice: RecordNotice }) {
  const warn = notice.tone === "warning"
  return (
    <Alert className={cn(warn && "border-amber-500/40")}>
      {warn ? <AlertTriangleIcon className="text-amber-600 dark:text-amber-400" /> : <InfoIcon />}
      <AlertTitle>{notice.title}</AlertTitle>
      <AlertDescription>{notice.body}</AlertDescription>
    </Alert>
  )
}

function FieldGrid({ fields, className }: { fields: RecordField[]; className?: string }) {
  return (
    <dl className={cn("grid grid-cols-2 gap-x-6 gap-y-4 md:grid-cols-3 xl:grid-cols-4", className)}>
      {fields.map((f, i) => (
        <div key={i} className={cn("min-w-0", f.wide && "col-span-2")}>
          <dt className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{f.label}</dt>
          <dd className="mt-1 min-w-0 break-words text-sm">{orNa(f.value)}</dd>
        </div>
      ))}
    </dl>
  )
}

function SpecTable({ table }: { table: TableSpec }) {
  if (!table.rows.length) return <EmptyPanel title={table.empty} className="py-8" />
  return (
    <div className="overflow-hidden rounded-lg border">
      <Table>
        <TableHeader className="bg-muted/50">
          <TableRow>
            {table.columns.map((c) => (
              <TableHead key={c.id} className={cn("whitespace-nowrap text-xs font-medium uppercase tracking-wide text-muted-foreground", c.align === "right" && "text-right", c.className)}>
                {c.header}
              </TableHead>
            ))}
          </TableRow>
        </TableHeader>
        <TableBody>
          {table.rows.map((row, i) => (
            <TableRow key={table.rowKey(row, i)}>
              {table.columns.map((c) => (
                <TableCell key={c.id} className={cn(c.align === "right" && "text-right tabular-nums", c.className)}>
                  {c.cell(row, i)}
                </TableCell>
              ))}
            </TableRow>
          ))}
        </TableBody>
      </Table>
    </div>
  )
}

function Section({ section }: { section: RecordSection }) {
  if (section.type === "notice") return <NoticeBox notice={section.notice} />
  if (section.type === "fields") {
    return (
      <div className="flex flex-col gap-3">
        {section.title ? <h3 className="text-sm font-semibold">{section.title}</h3> : null}
        <div className="rounded-lg border p-4">
          <FieldGrid fields={section.fields} />
        </div>
      </div>
    )
  }
  return (
    <div className="flex flex-col gap-3">
      {section.title ? <h3 className="text-sm font-semibold">{section.title}</h3> : null}
      {section.note ? <p className="text-sm text-muted-foreground">{section.note}</p> : null}
      <SpecTable table={section.table} />
    </div>
  )
}

/* ------------------------------------------------------------------ RecordView */

/** One generic record screen: breadcrumb, title and status, header fields, notices, then tabs of fields and tables. */
export function RecordView({ spec }: { spec: RecordSpec }) {
  const [tab, setTab] = React.useState(spec.tabs[0]?.id ?? "")
  return (
    <div className="mx-auto flex w-full max-w-[1600px] flex-col gap-5 px-6 py-6">
      <Breadcrumb>
        <BreadcrumbList>
          {spec.crumbs.map((c, i) => {
            const last = i === spec.crumbs.length - 1
            return (
              <React.Fragment key={`${c.label}-${i}`}>
                {i > 0 ? <BreadcrumbSeparator /> : null}
                <BreadcrumbItem>
                  {last || !c.href ? (
                    <BreadcrumbPage>{c.label}</BreadcrumbPage>
                  ) : (
                    <BreadcrumbLink asChild>
                      <Link href={c.href}>{c.label}</Link>
                    </BreadcrumbLink>
                  )}
                </BreadcrumbItem>
              </React.Fragment>
            )
          })}
        </BreadcrumbList>
      </Breadcrumb>

      <header className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <div className="text-xs font-medium uppercase tracking-wide text-muted-foreground">{spec.kind}</div>
          <div className="mt-1 flex flex-wrap items-center gap-3">
            <h1 className="font-mono text-2xl font-semibold tracking-tight">{spec.title}</h1>
            {spec.status}
          </div>
          {spec.subtitle ? <p className="mt-1 max-w-3xl text-sm text-muted-foreground">{spec.subtitle}</p> : null}
        </div>
      </header>

      <div className="rounded-lg border bg-card p-4">
        <FieldGrid fields={spec.header} />
      </div>

      {spec.notices?.map((n, i) => <NoticeBox key={i} notice={n} />)}

      {spec.tabs.length ? (
        <Tabs value={tab} onValueChange={setTab} className="gap-4">
          <TabsList variant="line" className="h-9 w-full justify-start border-b">
            {spec.tabs.map((t) => (
              <TabsTrigger key={t.id} value={t.id} className="flex-none px-3">
                {t.label}
                {t.count !== undefined ? <span className="rounded bg-muted px-1.5 text-xs tabular-nums text-muted-foreground">{t.count}</span> : null}
              </TabsTrigger>
            ))}
          </TabsList>
          {spec.tabs.map((t) => (
            <TabsContent key={t.id} value={t.id} className="flex flex-col gap-5">
              {t.sections.map((s, i) => (
                <Section key={i} section={s} />
              ))}
            </TabsContent>
          ))}
        </Tabs>
      ) : null}
    </div>
  )
}

/* ------------------------------------------------------------------ RecordPage: query states around a RecordView */

function RecordSkeleton() {
  return (
    <div className="mx-auto flex w-full max-w-[1600px] flex-col gap-5 px-6 py-6" aria-busy="true" aria-label="Loading">
      <Skeleton className="h-4 w-64" />
      <Skeleton className="h-9 w-80" />
      <Skeleton className="h-24 w-full" />
      <Skeleton className="h-64 w-full" />
    </div>
  )
}

/**
 * Loads a record and renders it. An unknown record shows an empty state; a console without the records routes
 * shows an empty state that names the route that is missing.
 */
export function RecordPage<T>({
  q,
  kind,
  id,
  listHref,
  listLabel,
  build,
}: {
  q: UseQueryResult<T, Error>
  kind: RecordKind
  id: string
  listHref: string
  listLabel: string
  build: (data: T) => RecordSpec
}) {
  if (q.isPending) return <RecordSkeleton />
  if (q.isError) {
    const info = describeRecordError(q.error, kind, id)
    return (
      <div className="mx-auto flex w-full max-w-[1600px] flex-col gap-5 px-6 py-6">
        <Breadcrumb>
          <BreadcrumbList>
            <BreadcrumbItem>
              <BreadcrumbLink asChild>
                <Link href={listHref}>{listLabel}</Link>
              </BreadcrumbLink>
            </BreadcrumbItem>
            <BreadcrumbSeparator />
            <BreadcrumbItem>
              <BreadcrumbPage>{id}</BreadcrumbPage>
            </BreadcrumbItem>
          </BreadcrumbList>
        </Breadcrumb>
        {info?.type === "missing-record" ? (
          <EmptyPanel
            title={`No record ${id}`}
            hint={
              <>
                The systems returned no {listLabel.toLowerCase()} record with this number. {info.message}.{" "}
                <Link href={listHref} className="text-primary underline-offset-4 hover:underline">
                  Back to {listLabel.toLowerCase()}
                </Link>
              </>
            }
          />
        ) : info?.type === "missing-route" ? (
          <EmptyPanel
            title="The records API is not available"
            hint={
              <>
                This console does not serve <span className="font-mono text-foreground">{info.route}</span>. Start a console build that includes the EAM record routes
                (<span className="font-mono">/api/eam/*</span>) and reload.
              </>
            }
          />
        ) : (
          <ErrorPanel error={q.error} onRetry={() => q.refetch()} />
        )}
      </div>
    )
  }
  return <RecordView spec={build(q.data)} />
}
