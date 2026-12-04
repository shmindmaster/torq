"use client"

import * as React from "react"
import { usePathname, useRouter, useSearchParams } from "next/navigation"
import {
  columnVisibilityFeature,
  createColumnHelper,
  createPaginatedRowModel,
  createSortedRowModel,
  FlexRender,
  rowPaginationFeature,
  rowSelectionFeature,
  rowSortingFeature,
  tableFeatures,
  useTable,
  type ColumnDef,
  type ColumnVisibilityState,
  type RowSelectionState,
  type SortingState,
} from "@tanstack/react-table"
import {
  ArrowDownIcon,
  ArrowUpDownIcon,
  ArrowUpIcon,
  ChevronLeftIcon,
  ChevronRightIcon,
  ChevronsLeftIcon,
  ChevronsRightIcon,
  Columns3Icon,
  FilterIcon,
  SearchIcon,
  XIcon,
} from "lucide-react"

import { Button } from "@/components/ui/button"
import { Checkbox } from "@/components/ui/checkbox"
import {
  DropdownMenu,
  DropdownMenuCheckboxItem,
  DropdownMenuContent,
  DropdownMenuLabel,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { Input } from "@/components/ui/input"
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from "@/components/ui/select"
import { Table, TableBody, TableCell, TableHead, TableHeader, TableRow } from "@/components/ui/table"
import { cn } from "@/lib/utils"

/** TanStack Table v9 features this product uses everywhere. Anything not listed is tree-shaken. */
export const gridFeatures = tableFeatures({
  columnVisibilityFeature,
  rowPaginationFeature,
  rowSelectionFeature,
  rowSortingFeature,
  paginatedRowModel: createPaginatedRowModel(),
  sortedRowModel: createSortedRowModel(),
})

/** `const h = gridColumns<Row>(); const columns = h.columns([h.accessor("id", { header: "ID" }), ...])` */
export function gridColumns<T extends object>() {
  return createColumnHelper<typeof gridFeatures, T>()
}

export type GridColumn<T extends object> = ColumnDef<typeof gridFeatures, T, never>

export type Facet<T> = {
  id: string
  label: string
  /** The facet value of a row. Rows returning "" or undefined are counted under "None". */
  value: (row: T) => string | undefined | null
  /** Optional display label for a facet value. */
  display?: (value: string) => string
}

type Props<T extends object> = {
  data: T[]
  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  columns: any[]
  getRowId?: (row: T) => string
  onRowClick?: (row: T) => void
  /** Free-text search runs against this string per row. Defaults to the JSON of the row. */
  searchText?: (row: T) => string
  searchPlaceholder?: string
  facets?: Facet<T>[]
  /** Persist search and facet filters in the URL under this prefix, so views are linkable and survive reload. */
  urlKey?: string
  pageSize?: number
  initialSort?: SortingState
  selectable?: boolean
  bulkActions?: (rows: T[], clear: () => void) => React.ReactNode
  toolbarExtra?: React.ReactNode
  emptyMessage?: React.ReactNode
  className?: string
  dense?: boolean
}

/**
 * The one data grid. Search, faceted filters with counts, column visibility, sorting, pagination and optional
 * selection with a bulk bar. Filters live in the URL when `urlKey` is set.
 */
export function DataGrid<T extends object>({
  data,
  columns,
  getRowId,
  onRowClick,
  searchText,
  searchPlaceholder = "Search",
  facets = [],
  urlKey,
  pageSize = 15,
  initialSort = [],
  selectable,
  bulkActions,
  toolbarExtra,
  emptyMessage = "No rows match these filters.",
  className,
  dense,
}: Props<T>) {
  const router = useRouter()
  const pathname = usePathname()
  const params = useSearchParams()
  const key = (s: string) => (urlKey ? `${urlKey}.${s}` : s)

  const [localQ, setLocalQ] = React.useState("")
  const [localFacets, setLocalFacets] = React.useState<Record<string, string[]>>({})
  const q = urlKey ? (params.get(key("q")) ?? "") : localQ
  const active: Record<string, string[]> = React.useMemo(() => {
    if (!urlKey) return localFacets
    const out: Record<string, string[]> = {}
    for (const f of facets) {
      const v = params.get(key(f.id))
      if (v) out[f.id] = v.split(",")
    }
    return out
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [urlKey, params, localFacets])

  const writeUrl = React.useCallback(
    (mutate: (p: URLSearchParams) => void) => {
      const p = new URLSearchParams(params.toString())
      mutate(p)
      const s = p.toString()
      router.replace(s ? `${pathname}?${s}` : pathname, { scroll: false })
    },
    [params, pathname, router]
  )

  function setQ(v: string) {
    if (!urlKey) return setLocalQ(v)
    writeUrl((p) => (v ? p.set(key("q"), v) : p.delete(key("q"))))
  }
  function setFacet(id: string, values: string[]) {
    if (!urlKey) return setLocalFacets((s) => ({ ...s, [id]: values }))
    writeUrl((p) => (values.length ? p.set(key(id), values.join(",")) : p.delete(key(id))))
  }
  function reset() {
    if (!urlKey) {
      setLocalQ("")
      setLocalFacets({})
      return
    }
    writeUrl((p) => {
      p.delete(key("q"))
      for (const f of facets) p.delete(key(f.id))
    })
  }

  const filtered = React.useMemo(() => {
    const needle = q.trim().toLowerCase()
    return data.filter((row) => {
      if (needle) {
        const hay = (searchText ? searchText(row) : JSON.stringify(row)).toLowerCase()
        if (!hay.includes(needle)) return false
      }
      for (const f of facets) {
        const sel = active[f.id]
        if (sel?.length && !sel.includes(f.value(row) || "")) return false
      }
      return true
    })
  }, [data, q, active, facets, searchText])

  const [sorting, setSorting] = React.useState<SortingState>(initialSort)
  const [columnVisibility, setColumnVisibility] = React.useState<ColumnVisibilityState>({})
  const [rowSelection, setRowSelection] = React.useState<RowSelectionState>({})
  const [pagination, setPagination] = React.useState({ pageIndex: 0, pageSize })

  const allColumns = React.useMemo(() => {
    if (!selectable) return columns
    const h = gridColumns<T>()
    return [
      h.display({
        id: "select",
        header: ({ table }) => (
          <Checkbox
            checked={table.getIsAllPageRowsSelected() || (table.getIsSomePageRowsSelected() && "indeterminate")}
            onCheckedChange={(v) => table.toggleAllPageRowsSelected(!!v)}
            aria-label="Select all rows"
          />
        ),
        cell: ({ row }) => (
          <div onClick={(e) => e.stopPropagation()}>
            <Checkbox checked={row.getIsSelected()} onCheckedChange={(v) => row.toggleSelected(!!v)} aria-label="Select row" />
          </div>
        ),
        enableSorting: false,
        enableHiding: false,
      }),
      ...columns,
    ]
  }, [columns, selectable])

  const table = useTable({
    features: gridFeatures,
    data: filtered,
    columns: allColumns,
    state: { sorting, columnVisibility, rowSelection, pagination },
    getRowId: getRowId ? (r: T) => getRowId(r) : undefined,
    enableRowSelection: !!selectable,
    onSortingChange: setSorting,
    onColumnVisibilityChange: setColumnVisibility,
    onRowSelectionChange: setRowSelection,
    onPaginationChange: setPagination,
    autoResetPageIndex: true,
  })

  const hasFilters = !!q || Object.values(active).some((v) => v.length)
  const selectedRows = table.getSelectedRowModel().rows.map((r) => r.original as T)
  const pageCount = table.getPageCount()
  const rows = table.getRowModel().rows

  return (
    <div className={cn("flex flex-col gap-3", className)}>
      <div className="flex flex-wrap items-center gap-2">
        <div className="relative w-full max-w-xs">
          <SearchIcon className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted-foreground" />
          <Input value={q} onChange={(e) => setQ(e.target.value)} placeholder={searchPlaceholder} className="pl-8" aria-label={searchPlaceholder} />
        </div>
        {facets.map((f) => (
          <FacetMenu key={f.id} facet={f} data={data} selected={active[f.id] ?? []} onChange={(v) => setFacet(f.id, v)} />
        ))}
        {hasFilters ? (
          <Button variant="ghost" size="sm" onClick={reset}>
            Reset
            <XIcon data-icon="inline-end" />
          </Button>
        ) : null}
        <div className="ml-auto flex items-center gap-2">
          {toolbarExtra}
          <DropdownMenu>
            <DropdownMenuTrigger asChild>
              <Button variant="outline" size="sm">
                <Columns3Icon data-icon="inline-start" />
                Columns
              </Button>
            </DropdownMenuTrigger>
            <DropdownMenuContent align="end" className="w-48">
              <DropdownMenuLabel>Toggle columns</DropdownMenuLabel>
              <DropdownMenuSeparator />
              {table
                .getAllColumns()
                .filter((c) => c.getCanHide())
                .map((c) => (
                  <DropdownMenuCheckboxItem key={c.id} checked={c.getIsVisible()} onCheckedChange={(v) => c.toggleVisibility(!!v)} className="capitalize">
                    {typeof c.columnDef.header === "string" ? c.columnDef.header : c.id}
                  </DropdownMenuCheckboxItem>
                ))}
            </DropdownMenuContent>
          </DropdownMenu>
        </div>
      </div>

      {selectable && selectedRows.length > 0 && bulkActions ? (
        <div className="flex items-center gap-3 rounded-lg border bg-muted/50 px-3 py-2 text-sm">
          <span className="font-medium">{selectedRows.length} selected</span>
          {bulkActions(selectedRows, () => table.resetRowSelection())}
        </div>
      ) : null}

      <div className="overflow-hidden rounded-lg border">
        <Table>
          <TableHeader className="bg-muted/50">
            {table.getHeaderGroups().map((hg) => (
              <TableRow key={hg.id}>
                {hg.headers.map((header) => {
                  const canSort = header.column.getCanSort()
                  const dir = header.column.getIsSorted()
                  return (
                    <TableHead key={header.id} colSpan={header.colSpan} className="whitespace-nowrap text-xs font-medium uppercase tracking-wide text-muted-foreground">
                      {header.isPlaceholder ? null : canSort ? (
                        <button
                          type="button"
                          className="-ml-1 inline-flex items-center gap-1 rounded px-1 py-0.5 uppercase hover:bg-muted focus-visible:ring-2 focus-visible:ring-ring"
                          onClick={header.column.getToggleSortingHandler()}
                        >
                          <FlexRender header={header} />
                          {dir === "asc" ? <ArrowUpIcon className="size-3" /> : dir === "desc" ? <ArrowDownIcon className="size-3" /> : <ArrowUpDownIcon className="size-3 opacity-40" />}
                        </button>
                      ) : (
                        <FlexRender header={header} />
                      )}
                    </TableHead>
                  )
                })}
              </TableRow>
            ))}
          </TableHeader>
          <TableBody>
            {rows.length ? (
              rows.map((row) => (
                <TableRow
                  key={row.id}
                  data-state={row.getIsSelected() ? "selected" : undefined}
                  tabIndex={onRowClick ? 0 : undefined}
                  onClick={onRowClick ? () => onRowClick(row.original as T) : undefined}
                  onKeyDown={onRowClick ? (e) => (e.key === "Enter" ? onRowClick(row.original as T) : undefined) : undefined}
                  className={cn(onRowClick && "cursor-pointer focus-visible:bg-muted focus-visible:outline-none", dense && "[&>td]:py-1.5")}
                >
                  {row.getVisibleCells().map((cell) => (
                    <TableCell key={cell.id}>
                      <FlexRender cell={cell} />
                    </TableCell>
                  ))}
                </TableRow>
              ))
            ) : (
              <TableRow>
                <TableCell colSpan={allColumns.length} className="h-28 text-center text-muted-foreground">
                  {emptyMessage}
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-3 text-sm text-muted-foreground">
        <div>
          {filtered.length === data.length ? `${data.length} rows` : `${filtered.length} of ${data.length} rows`}
        </div>
        <div className="flex items-center gap-4">
          <div className="flex items-center gap-2">
            <span>Rows per page</span>
            <Select value={String(pagination.pageSize)} onValueChange={(v) => table.setPageSize(Number(v))}>
              <SelectTrigger size="sm" className="w-[72px]">
                <SelectValue />
              </SelectTrigger>
              <SelectContent>
                {[10, 15, 25, 50, 100].map((n) => (
                  <SelectItem key={n} value={String(n)}>
                    {n}
                  </SelectItem>
                ))}
              </SelectContent>
            </Select>
          </div>
          <span>
            Page {pagination.pageIndex + 1} of {Math.max(pageCount, 1)}
          </span>
          <div className="flex items-center gap-1">
            <Button variant="outline" size="icon" className="size-8" onClick={() => table.setPageIndex(0)} disabled={!table.getCanPreviousPage()} aria-label="First page">
              <ChevronsLeftIcon />
            </Button>
            <Button variant="outline" size="icon" className="size-8" onClick={() => table.previousPage()} disabled={!table.getCanPreviousPage()} aria-label="Previous page">
              <ChevronLeftIcon />
            </Button>
            <Button variant="outline" size="icon" className="size-8" onClick={() => table.nextPage()} disabled={!table.getCanNextPage()} aria-label="Next page">
              <ChevronRightIcon />
            </Button>
            <Button variant="outline" size="icon" className="size-8" onClick={() => table.setPageIndex(pageCount - 1)} disabled={!table.getCanNextPage()} aria-label="Last page">
              <ChevronsRightIcon />
            </Button>
          </div>
        </div>
      </div>
    </div>
  )
}

function FacetMenu<T>({ facet, data, selected, onChange }: { facet: Facet<T>; data: T[]; selected: string[]; onChange: (v: string[]) => void }) {
  const counts = React.useMemo(() => {
    const m = new Map<string, number>()
    for (const r of data) {
      const v = facet.value(r) || ""
      m.set(v, (m.get(v) ?? 0) + 1)
    }
    return [...m.entries()].sort((a, b) => b[1] - a[1])
  }, [data, facet])
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button variant="outline" size="sm" className={cn(selected.length && "border-primary/40 bg-primary/5")}>
          <FilterIcon data-icon="inline-start" />
          {facet.label}
          {selected.length ? <span className="rounded bg-primary/10 px-1.5 text-xs font-semibold text-primary">{selected.length}</span> : null}
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="start" className="min-w-52">
        <DropdownMenuLabel>{facet.label}</DropdownMenuLabel>
        <DropdownMenuSeparator />
        {counts.map(([value, n]) => (
          <DropdownMenuCheckboxItem
            key={value || "none"}
            checked={selected.includes(value)}
            onSelect={(e) => e.preventDefault()}
            onCheckedChange={(on) => onChange(on ? [...selected, value] : selected.filter((s) => s !== value))}
          >
            <span className="flex-1">{value ? (facet.display?.(value) ?? value) : "None"}</span>
            <span className="ml-3 text-xs text-muted-foreground tabular-nums">{n}</span>
          </DropdownMenuCheckboxItem>
        ))}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
