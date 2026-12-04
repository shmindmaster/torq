/** Product-wide constants: glossary, status vocabulary, personas, sites, navigation. No data lives here. */

export const GLOSSARY: Record<string, string> = {
  MATNR: "Material number: the SAP key of a stocked part.",
  WERKS: "Plant: the SAP site that owns stock, for example 1710 Pasadena Works.",
  LGORT: "Storage location: a stockroom inside a plant, for example 171A.",
  XBLNR: "Reference document number: the idempotency key the agent writes on every SAP posting, so a retry never double-posts.",
  MPN: "Manufacturer part number.",
  UNSPSC: "United Nations Standard Products and Services Code, used to classify parts.",
  UB: "Stock transport order document type (plant to plant) in SAP.",
  STO: "Stock transport order: moves stock between plants, with delivery, goods issue and goods receipt.",
  "309": "SAP movement type 309: material-to-material transfer posting, used to merge duplicate materials.",
  "311": "SAP movement type 311: transfer posting between storage locations in one plant.",
  "641": "SAP movement type 641: goods issue for a stock transport order (stock leaves the supplying plant).",
  "101": "SAP movement type 101: goods receipt (stock arrives at the receiving plant).",
  "312": "SAP movement type 312: reversal of a 311 transfer posting.",
  PO: "Purchase order. Stock transport orders are purchase orders of type UB.",
  PR: "Purchase requisition: a request to buy when the network has no surplus.",
  EAM: "Enterprise asset management system, here IBM Maximo.",
  INVUSE: "Maximo inventory usage record: the Maximo side of a transfer.",
  BAPI: "Business Application Programming Interface: SAP's callable business functions.",
  WO: "Work order.",
  SLA: "Service-level agreement: how long an approval may wait.",
  XBLNR_NOTE: "Reference number used to make SAP postings idempotent.",
  "E&O": "Excess and obsolete stock.",
  GR: "Goods receipt.",
  GI: "Goods issue.",
}

export type StatusTone = "neutral" | "info" | "success" | "warning" | "danger" | "violet"

/** One status vocabulary for proposals, execution steps and runs, so colours never drift between screens. */
export const STATUS: Record<string, { label: string; tone: StatusTone }> = {
  proposed: { label: "Pending", tone: "warning" },
  pending: { label: "Pending", tone: "warning" },
  waiting: { label: "Pending", tone: "warning" },
  auto_approvable: { label: "Auto-approvable", tone: "info" },
  approved: { label: "Approved", tone: "info" },
  executing: { label: "Executing", tone: "violet" },
  running: { label: "Executing", tone: "violet" },
  calling: { label: "Executing", tone: "violet" },
  dry_run_done: { label: "Dry run done", tone: "neutral" },
  dry_run: { label: "Dry run", tone: "neutral" },
  simulated: { label: "Simulated", tone: "neutral" },
  executed: { label: "Posted", tone: "success" },
  posted: { label: "Posted", tone: "success" },
  completed: { label: "Posted", tone: "success" },
  ok: { label: "Posted", tone: "success" },
  reconciled: { label: "Reconciled", tone: "success" },
  rejected: { label: "Rejected", tone: "danger" },
  failed: { label: "Failed", tone: "danger" },
  error: { label: "Failed", tone: "danger" },
  blocked: { label: "Blocked", tone: "danger" },
  compensated: { label: "Compensated", tone: "danger" },
  reversed: { label: "Reversed", tone: "danger" },
  left_open: { label: "Left open", tone: "danger" },
  unwind_failed: { label: "Unwind failed", tone: "danger" },
  skipped: { label: "Skipped", tone: "neutral" },
  info: { label: "Info", tone: "neutral" },
}

export const PROPOSAL_TYPES: Record<string, { label: string; movement: string }> = {
  transfer: { label: "Transfer", movement: "311 / STO" },
  requisition: { label: "Purchase requisition", movement: "PR" },
  duplicate_item: { label: "Merge duplicates", movement: "309" },
  reconciliation_drift: { label: "Reconcile drift", movement: "Rebook" },
  eo_review: { label: "E&O review", movement: "Review" },
  covered_by_in_transit: { label: "Covered in transit", movement: "Info" },
  rebook: { label: "Rebook", movement: "311" },
}

export const SITES = [
  { plant: "1710", name: "Pasadena Works", city: "Houston" },
  { plant: "1720", name: "Geismar Works", city: "Baton Rouge" },
] as const

export type PersonaId = "planner" | "approver" | "storeroom" | "steward" | "controller" | "buyer"

export const POLICY_AUTO_APPROVER = "policy:auto-approve"

export const PERSONAS: {
  id: PersonaId
  name: string
  person: string
  role: string
  home: string
  /** Nav hrefs that this persona sees emphasised under "For you". */
  emphasis: string[]
}[] = [
  { id: "planner", name: "Dana Whitfield", person: "Dana Whitfield", role: "Maintenance planner", home: "/workspace/planner", emphasis: ["/workspace/planner", "/records/work-orders", "/proposals"] },
  { id: "approver", name: "Marcus Bell", person: "Marcus Bell", role: "Approver", home: "/workspace/approver", emphasis: ["/workspace/approver", "/proposals", "/live"] },
  { id: "storeroom", name: "Luis Ortega", person: "Luis Ortega", role: "Storeroom lead", home: "/workspace/storeroom", emphasis: ["/workspace/storeroom", "/live", "/records/inventory"] },
  { id: "steward", name: "Tom Brennan", person: "Tom Brennan", role: "Data steward", home: "/workspace/steward", emphasis: ["/workspace/steward", "/harmonize"] },
  { id: "controller", name: "Elaine Cho", person: "Elaine", role: "Controller", home: "/workspace/controller", emphasis: ["/workspace/controller", "/value", "/audit"] },
  { id: "buyer", name: "Kevin Doyle", person: "Kevin Doyle", role: "Buyer", home: "/proposals", emphasis: ["/proposals"] },
]

export type NavItem = { title: string; href: string; icon: string; hint?: string }
export type NavGroup = { label: string; items: NavItem[] }

export const NAV: NavGroup[] = [
  {
    label: "Operate",
    items: [
      { title: "Overview", href: "/", icon: "layout-dashboard" },
      { title: "Proposals", href: "/proposals", icon: "inbox" },
      { title: "Live execution", href: "/live", icon: "activity" },
      { title: "Harmonize", href: "/harmonize", icon: "git-merge" },
      { title: "Drift", href: "/drift", icon: "scale" },
      { title: "Value", href: "/value", icon: "trending-up" },
    ],
  },
  {
    label: "Automate",
    items: [
      { title: "Workflows", href: "/workflows", icon: "workflow" },
      { title: "Performance", href: "/analyze/performance", icon: "gauge" },
      { title: "Breakdown", href: "/analyze/breakdown", icon: "table-2" },
      { title: "Runs", href: "/analyze/runs", icon: "list-checks" },
      { title: "Alerts", href: "/analyze/alerts", icon: "bell" },
    ],
  },
  {
    label: "Systems",
    items: [
      { title: "Connections", href: "/connections", icon: "plug" },
      { title: "Onboarding", href: "/onboarding", icon: "rocket" },
      { title: "Work orders", href: "/records/work-orders", icon: "clipboard-list" },
      { title: "Inventory", href: "/records/inventory", icon: "boxes" },
      { title: "Inventory usage", href: "/records/inventory-usage", icon: "arrow-left-right" },
      { title: "Assets", href: "/records/assets", icon: "factory" },
    ],
  },
  {
    label: "Govern",
    items: [
      { title: "Audit", href: "/audit", icon: "scroll-text" },
      { title: "Policy", href: "/policy", icon: "shield-check" },
      { title: "Settings", href: "/settings", icon: "settings" },
    ],
  },
]
