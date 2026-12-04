"use client"

import { useParams } from "next/navigation"

import { Badge } from "@/components/ui/badge"
import { StatusBadge } from "@/components/shared/status-badge"
import { PROPOSAL_TYPES } from "@/lib/domain"
import { titleCase } from "@/lib/fmt"

/** The record id from the route, decoded. */
export function useRouteId() {
  const params = useParams<{ id: string }>()
  const raw = params.id ?? ""
  try {
    return decodeURIComponent(raw)
  } catch {
    return raw
  }
}

/** A Maximo status code with its label. Maximo codes are not in the product status vocabulary, so this stays neutral. */
export function MxStatus({ code, label }: { code: string | null | undefined; label?: string | null }) {
  if (!code) return <span className="text-muted-foreground">n/a</span>
  return (
    <Badge variant="outline" className="h-6 gap-1.5 rounded-md px-2">
      <span className="font-mono">{code}</span>
      {label && label !== code ? <span className="font-normal text-muted-foreground">{label}</span> : null}
    </Badge>
  )
}

const COVERAGE: Record<string, { status: string; label: string }> = {
  covered: { status: "ok", label: "Covered" },
  short: { status: "failed", label: "Short" },
  direct: { status: "approved", label: "Direct request" },
  no_record: { status: "skipped", label: "No inventory record" },
}

export function CoverageBadge({ value }: { value: string | null | undefined }) {
  const def = COVERAGE[value ?? ""]
  return <StatusBadge status={def?.status ?? "skipped"} label={def?.label ?? titleCase(value ?? "unknown")} />
}

export function proposalTypeLabel(type: string | null | undefined) {
  return type ? (PROPOSAL_TYPES[type]?.label ?? titleCase(type)) : "n/a"
}

const STOCK: Record<string, { status: string; label: string }> = {
  short: { status: "failed", label: "Short" },
  low: { status: "pending", label: "Low" },
  eo: { status: "skipped", label: "E&O" },
  excess: { status: "approved", label: "Excess" },
  ok: { status: "ok", label: "OK" },
}

/** Stock level classification from the overview heat map. */
export function StockBadge({ value }: { value: string | null | undefined }) {
  const def = STOCK[value ?? "ok"] ?? STOCK.ok
  return <StatusBadge status={def.status} label={def.label} />
}
