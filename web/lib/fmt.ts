const usd0 = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", maximumFractionDigits: 0 })
const usd2 = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", minimumFractionDigits: 2, maximumFractionDigits: 2 })
const compact = new Intl.NumberFormat("en-US", { style: "currency", currency: "USD", notation: "compact", maximumFractionDigits: 1 })

export const fmtUsd = (n: number | null | undefined, cents = false) =>
  n === null || n === undefined || Number.isNaN(n) ? "n/a" : (cents ? usd2 : usd0).format(n)
export const fmtUsdCompact = (n: number) => compact.format(n)
export const fmtInt = (n: number | null | undefined) => (n === null || n === undefined ? "n/a" : n.toLocaleString("en-US"))
export const fmtPct = (n: number | null | undefined, digits = 0) =>
  n === null || n === undefined ? "n/a" : `${n.toFixed(digits)}%`

export function fmtDate(iso: string | null | undefined) {
  if (!iso) return "n/a"
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleDateString("en-US", { month: "short", day: "numeric", year: "numeric" })
}

export function fmtDateTime(iso: string | null | undefined) {
  if (!iso) return "n/a"
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleString("en-US", { month: "short", day: "numeric", hour: "numeric", minute: "2-digit" })
}

export function fmtTime(iso: string | null | undefined) {
  if (!iso) return "n/a"
  const d = new Date(iso)
  if (Number.isNaN(d.getTime())) return iso
  return d.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit", second: "2-digit" })
}

export function fmtDuration(ms: number | null | undefined) {
  if (ms === null || ms === undefined) return "n/a"
  if (ms < 1000) return `${Math.round(ms)} ms`
  if (ms < 60000) return `${(ms / 1000).toFixed(1)} s`
  return `${Math.floor(ms / 60000)} m ${Math.round((ms % 60000) / 1000)} s`
}

export function fmtHours(h: number | null | undefined) {
  if (h === null || h === undefined) return "n/a"
  if (h < 1) return `${Math.round(h * 60)} min`
  if (h < 48) return `${h.toFixed(1)} h`
  return `${(h / 24).toFixed(1)} d`
}

export function relTime(iso: string | null | undefined) {
  if (!iso) return ""
  const t = new Date(iso).getTime()
  if (Number.isNaN(t)) return ""
  const s = Math.round((Date.now() - t) / 1000)
  if (s < 60) return "just now"
  if (s < 3600) return `${Math.floor(s / 60)} min ago`
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`
  return `${Math.floor(s / 86400)} d ago`
}

export const titleCase = (s: string) => s.replace(/[_-]+/g, " ").replace(/\b\w/g, (c) => c.toUpperCase())
