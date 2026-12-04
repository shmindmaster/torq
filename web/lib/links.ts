/** Map hash routes and legacy console paths found in API payloads to Next.js routes. */
export function toAppHref(href: string | null | undefined): string {
  if (!href) return "/"
  let h = href.trim()
  if (/^https?:\/\//i.test(h)) return h
  if (h.startsWith("//") || /^[a-z][a-z0-9+.-]*:/i.test(h)) return "/"
  h = h.replace(/^\/?#/, "")
  const rules: [RegExp, (m: RegExpMatchArray) => string][] = [
    [/^\/?proposals?\/([\w-]+)/, (m) => `/proposals/${m[1]}`],
    [/^\/?audit\/([\w-]+)/, (m) => `/audit?proposal=${m[1]}`],
    [/^\/?(?:executions|live)\/([\w-]+)/, (m) => `/live/${m[1]}`],
    [/^\/?eam\/workorder\/([\w-]+)/, (m) => `/records/work-orders/${m[1]}`],
    [/^\/?eam\/inventory\/([\w-]+)/, (m) => `/records/inventory/${m[1]}`],
    [/^\/?eam\/invuse\/([\w-]+)/, (m) => `/records/inventory-usage/${m[1]}`],
    [/^\/?eam\/asset\/([\w-]+)/, (m) => `/records/assets/${m[1]}`],
    [/^\/?episodes\/([\w-]+)/, () => "/proposals"],
    [/^\/?harmonize/, () => "/harmonize"],
    [/^\/?value/, () => "/value"],
  ]
  for (const [re, f] of rules) {
    const m = h.match(re)
    if (m) return f(m)
  }
  h = h.replace(/^\/+/, "")
  return `/${h}`
}

/** Allow only same-site paths and http(s) URLs for links that come from API payloads. */
export function safeHref(href: string | null | undefined): string {
  const h = (href ?? "").trim()
  if (/^https?:\/\//i.test(h)) return h
  if (h.startsWith("/") && !h.startsWith("//")) return h
  return "#"
}

export const proposalHref = (id: string) => `/proposals/${id}`
export const liveHref = (id: string) => `/live/${id}`
export const auditHref = (id: string) => `/audit?proposal=${id}`
