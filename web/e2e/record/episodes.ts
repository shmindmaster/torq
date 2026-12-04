import fs from "node:fs"
import path from "node:path"
import { expect, type APIRequestContext, type Page } from "@playwright/test"

import { PERSONAS, POLICY_AUTO_APPROVER } from "../../lib/domain"
import { Human, type Pace } from "./cursor"

/**
 * Screen-recording flows, one per episode E1..E11 (agent/episodes.py, docs/SCENARIOS_LIVE.md).
 *
 * Each flow drives the web app the way a person would: open the right screen, find the proposal, show the evidence,
 * approve as the persona the policy names, watch Live mission control post step by step, and land on the documents and
 * the stock before and after. Proposals are found by item and type through the API at run time, never by id: an id is a
 * hash of quantity and date and changes whenever the data does.
 *
 * Most episodes share one shape (`proposalFlow`); E1, E8, E9 and E10 add their own beats around the same building blocks.
 */

export type Scene = { n: number; label: string; start: number; settled: number; end: number }

type PlantSide = { plant?: string }

export type Prop = {
  id: string
  type: string
  status: string
  item?: string
  actionable?: boolean
  approval?: { approver?: { name?: string } | null; auto_approvable?: boolean } | null
  decisions?: { who: string; decision: string }[]
  from?: PlantSide | null
  to?: PlantSide | null
  valuation?: {
    from?: PlantSide
    to?: PlantSide
    price_difference?: number
    source?: string
  } | null
}

const PERSONA_NAMES = new Set(PERSONAS.map((persona) => persona.name))
/** Statuses a proposal can still be acted on in. `info` cards are included for the episodes that show them. */
const OPEN = ["proposed", "auto_approvable", "approved", "dry_run_done", "failed", "compensated", "info"]
const RUN_DONE = new Set(["completed", "failed", "compensated", "dry_run"])

/** Everything a flow needs: the page, the humanised input, the beat log and a few helpers. */
export class Rec {
  readonly scenes: Scene[] = []
  readonly warnings: string[] = []
  readonly proposals: { id: string; item?: string; type: string; role: string }[] = []
  readonly h: Human
  private t0 = Date.now()
  private n = 0

  constructor(
    readonly page: Page,
    readonly request: APIRequestContext,
    readonly pace: Pace
  ) {
    this.h = new Human(page, pace)
  }

  /** Seconds since the recording started (the video starts a few hundred ms before this clock does). */
  now(): number {
    return (Date.now() - this.t0) / 1000
  }

  warn(msg: string) {
    this.warnings.push(`[${this.now().toFixed(1)}s] ${msg}`)
    console.warn(`  warn: ${msg}`)
  }

  /** One timed beat: the label, the action, then a rest so the viewer can read the screen. */
  async beat(label: string, fn?: () => Promise<void>, opts: { dwell?: number } = {}): Promise<void> {
    const start = this.now()
    console.log(`  [${start.toFixed(1)}s] ${label}`)
    if (fn) await fn()
    const settled = this.now()
    await this.h.dwell(opts.dwell ?? this.pace.dwellMs)
    this.scenes.push({ n: ++this.n, label, start: round(start), settled: round(settled), end: round(this.now()) })
  }

  async api<T = unknown>(url: string): Promise<T> {
    const r = await this.request.get(url)
    if (!r.ok()) throw new Error(`GET ${url} -> ${r.status()} ${(await r.text()).slice(0, 200)}`)
    return (await r.json()) as T
  }

  /** Find the proposal for an item and type among the open ones. Polls briefly: a scan may still be finishing. */
  async find(item: string, type: string, statuses: string[] = OPEN): Promise<Prop> {
    for (let i = 0; i < 20; i++) {
      const all = (await this.api<{ proposals: Prop[] }>("/api/proposals")).proposals
      const hit = all.filter((p) => p.item === item && p.type === type && statuses.includes(p.status))
      if (hit.length) return hit[0]
      await new Promise((r) => setTimeout(r, 500))
    }
    throw new Error(`no ${type} proposal for ${item} in status ${statuses.join("/")}`)
  }

  /** The proposal as the API reports it now. */
  async get(id: string): Promise<Prop> {
    return this.api<Prop>(`/api/proposals/${encodeURIComponent(id)}`)
  }

  remember(p: Prop, role: string) {
    if (!this.proposals.some((x) => x.id === p.id)) this.proposals.push({ id: p.id, item: p.item, type: p.type, role })
  }

  async expectStatus(id: string, want: string) {
    const p = await this.get(id)
    if (p.status !== want) throw new Error(`proposal ${id} (${p.item}) is ${p.status}, expected ${want}`)
  }

  /** A heading on the page, or null (with a warning) when this build does not show it. */
  async heading(name: string | RegExp) {
    const loc = this.page.getByRole("heading", { name, exact: typeof name === "string" }).first()
    if ((await loc.count()) === 0) {
      this.warn(`heading not found: ${name}`)
      return null
    }
    return loc
  }

  /** Wait for the new screen to stop loading: no skeleton or busy marker. Unlike helpers.settle it does not wait for network idle, which polling screens never reach and which would freeze the video. */
  async settle() {
    await this.page.waitForLoadState("domcontentloaded").catch(() => undefined)
    await this.page
      .waitForFunction(() => !document.querySelector('[aria-busy="true"], [data-slot="skeleton"]'), undefined, { timeout: 15_000 })
      .catch(() => undefined)
    await this.page.waitForTimeout(250)
  }
}

const round = (n: number) => Math.round(n * 100) / 100

/* --------------------------------------------------------------- building blocks */

/** Switch the acting person through the topbar menu, as a user would. */
export async function actAs(R: Rec, name: string) {
  const btn = R.page.getByRole("button", { name: "Switch persona" })
  if (((await btn.textContent()) ?? "").includes(name)) return
  await R.h.click(btn)
  await R.h.click(R.page.getByRole("menuitem", { name: new RegExp(name) }).first())
  await R.settle()
}

/** Click a sidebar entry. */
export async function goNav(R: Rec, title: string) {
  const link = R.page.locator('[data-sidebar="sidebar"]').getByRole("link", { name: title, exact: true }).first()
  await R.h.click(link)
  await R.settle()
}

/** Proposals screen: enter the item as one edit because each search change updates the URL. */
export async function searchProposals(R: Rec, text: string) {
  if (new URL(R.page.url()).pathname !== "/proposals") await goNav(R, "Proposals")
  const search = R.page.getByPlaceholder("Search item, proposal, approver")
  await R.h.click(search)
  await R.page.keyboard.press("ControlOrMeta+A")
  await R.page.keyboard.insertText(text)
  await expect(search).toHaveValue(text)
  await R.page.locator("tbody tr").first().waitFor({ timeout: 15_000 }).catch(() => undefined)
  await R.page.waitForTimeout(500)
}

/** Open a proposal from the filtered list by clicking its row. */
export async function openRow(R: Rec, p: Prop) {
  const row = R.page.locator("tbody tr").filter({ hasText: p.id }).first()
  await R.h.click(row.getByText(p.item ?? p.id, { exact: true }).first())
  await R.page.waitForURL(/\/proposals\/[^/]+$/, { timeout: 20_000 })
  await R.settle()
}

/** Hover a panel heading, rest, then scroll a little so the viewer reads its contents. */
export async function readPanel(R: Rec, title: string, scrollBy = 0) {
  const h = await R.heading(title)
  if (!h) return
  await R.h.hover(h, { ms: 500 })
  if (scrollBy) {
    await R.h.dwell(900)
    await R.h.wheel(scrollBy)
  }
}

/** Approve in the dialog, typing a comment. Leaves "Execute right after approval" off: running is a separate, visible step. */
export async function approve(R: Rec, comment: string) {
  await R.h.click(R.page.getByRole("button", { name: "Approve", exact: true }).first())
  const dlg = R.page.getByRole("dialog")
  await dlg.waitFor()
  await R.h.dwell(500)
  await R.h.type(dlg.locator("#decision-reason"), comment)
  await R.h.click(dlg.getByRole("button", { name: "Approve", exact: true }))
  await dlg.waitFor({ state: "hidden", timeout: 30_000 })
}

export async function reject(R: Rec, reason: string) {
  await R.h.click(R.page.getByRole("button", { name: /Reject with reason/ }).first())
  const dlg = R.page.getByRole("dialog")
  await dlg.waitFor()
  await R.h.dwell(500)
  await R.h.type(dlg.locator("#decision-reason"), reason)
  await R.h.click(dlg.getByRole("button", { name: "Reject", exact: true }))
  await dlg.waitFor({ state: "hidden", timeout: 30_000 })
}

/** From an approved proposal, open mission control. */
export async function openLive(R: Rec) {
  await R.h.click(R.page.getByRole("link", { name: "Open live execution" }).first())
  await R.page.waitForURL(/\/live\/[^/]+$/, { timeout: 20_000 })
  await R.settle()
}

/** Live mission control: arm the demo fault (mock Maximo), so the next real run fails and compensates. */
export async function armFault(R: Rec) {
  const toggle = R.page.locator("#lv-inject")
  if ((await toggle.getAttribute("aria-checked")) !== "true") await R.h.click(toggle)
  await R.h.dwell(500)
  await R.h.click(R.page.getByRole("button", { name: /Arm for the next run/ }))
  await R.page.getByText(/DEMO FAULT: the next/).first().waitFor({ timeout: 15_000 })
}

/** Turn Dry run off, press "Post for real", confirm, and watch the steps post until the run finishes. */
export async function postAndWatch(R: Rec, id: string, label: string) {
  const snapOf = () => R.api<{ run: { state: string; started_at?: string | null } }>(`/api/live/${encodeURIComponent(id)}`)
  const previous = (await snapOf()).run.started_at ?? null
  const dry = R.page.locator("#lv-dry")
  if ((await dry.getAttribute("aria-checked")) === "true") await R.h.click(dry)
  await R.h.dwell(500)
  await R.beat(`${label}: press Post for real`, async () => {
    await R.h.click(R.page.getByRole("button", { name: /Post for real/ }).first())
    const dlg = R.page.getByRole("alertdialog")
    await dlg.waitFor()
    await R.h.dwell(900)
    await R.h.click(dlg.getByRole("button", { name: "Post documents" }))
    await dlg.waitFor({ state: "hidden" })
  })
  await R.beat(`${label}: steps post one by one`, async () => {
    const started = Date.now()
    let state = ""
    let sawNew = false
    while (Date.now() - started < 240_000) {
      const snap = await snapOf()
      state = snap.run.state
      if (state === "running" || (snap.run.started_at ?? null) !== previous) sawNew = true
      if (RUN_DONE.has(state) && (sawNew || Date.now() - started > 8_000)) break
      await R.h.idleDrift({ x: 330, y: 520, width: 760, height: 420 })
    }
    if (!RUN_DONE.has(state)) throw new Error(`run of ${id} did not finish (state ${state})`)
    await R.page.waitForTimeout(900) // the UI polls on its own clock; let the last step and the badge land
  })
}

/** After a run: scroll the step list, then the right pane tabs. Stock goes last, so the clip ends on before and after. */
export async function showResult(R: Rec, opts: { docs?: boolean; mail?: boolean } = {}) {
  const steps = await R.heading(/^Steps \(/)
  await R.beat("Every step posted, with its document number", async () => {
    if (steps) await R.h.hover(steps, { ms: 500 })
    await R.h.wheel(380)
    await R.h.dwell(1300)
    await R.h.wheel(-380)
  })
  if (opts.docs) {
    await R.beat("Documents: delivery note and shipping label", async () => {
      await R.h.click(R.page.getByRole("tab", { name: "Documents" }))
      await R.page.waitForTimeout(1200)
      const note = R.page.getByRole("heading", { name: "Shipping label" })
      if (await note.count()) {
        await R.h.dwell(1500)
        await R.h.hover(note.first(), { ms: 400 })
      }
    }, { dwell: 2200 })
  }
  if (opts.mail) {
    await R.beat("Notifications drafted, never sent", async () => {
      await R.h.click(R.page.getByRole("tab", { name: "Notifications" }))
      await R.page.waitForTimeout(600)
    }, { dwell: 2200 })
  }
  await R.beat("Stock before and now, and the document chain", async () => {
    await R.h.click(R.page.getByRole("tab", { name: "Stock" }))
    await R.page.waitForTimeout(500)
    const table = R.page.locator("table").last()
    if (await table.count()) await R.h.hover(table, { ms: 700 })
  }, { dwell: 2600 })
}

/* --------------------------------------------------------------- the shared episode shape */

export type ProposalRun = {
  item: string
  type: string
  /** Who acts when the policy does not name a person the app knows. */
  persona: string
  comment?: string
  approval?: "policy" | "named"
  /** Panels to read on the detail page, in order. */
  panels?: string[]
  docs?: boolean
  mail?: boolean
  /** Press Arm on the failure injection panel first; the run then fails after the SAP posting and compensates. */
  fault?: boolean
  /** Final proposal status that proves the run. */
  expect?: string
  /** Beat label prefix, to tell two proposals of one episode apart. */
  tag?: string
  /** What the search result shows, for the beat label. */
  searchNote?: string
  transferPlants?: [string, string]
}

const DEFAULT_PANELS = ["Recommendation", "Evidence", "What approval will post", "Policy rule hit"]

/**
 * Persona -> Proposals -> find by item and type -> read the evidence -> approve with a typed comment ->
 * mission control -> Post for real -> watch -> documents and stock.
 * Returns the proposal.
 */
export async function proposalFlow(R: Rec, r: ProposalRun): Promise<Prop> {
  const tag = r.tag ?? r.item
  const prop = await R.find(r.item, r.type)
  if (r.transferPlants && (prop.from?.plant !== r.transferPlants[0] || prop.to?.plant !== r.transferPlants[1])) {
    throw new Error(`${prop.id} transfers ${prop.from?.plant} to ${prop.to?.plant}, expected ${r.transferPlants.join(" to ")}`)
  }
  const named = prop.approval?.approver?.name
  const policy = r.approval === "policy"
  if (policy && (prop.status !== "auto_approvable" || !prop.approval?.auto_approvable)) {
    throw new Error(`${prop.id} is not eligible for policy approval`)
  }
  if (r.approval === "named" && (named !== r.persona || prop.approval?.auto_approvable)) {
    throw new Error(`${prop.id} must require approval by ${r.persona}`)
  }
  const who = named && PERSONA_NAMES.has(named) ? named : r.persona
  if (named && who !== named) R.warn(`policy names ${named}, who is not a persona in the app; acting as ${who}`)
  if (named && PERSONA_NAMES.has(named) && named !== r.persona) R.warn(`episode lists ${r.persona}; the policy names ${named}, who approves here`)
  R.remember(prop, policy ? "policy approved" : "approved")

  if (!((await R.page.getByRole("button", { name: "Switch persona" }).textContent()) ?? "").includes(who)) {
    await R.beat(`${tag}: switch to ${who}`, () => actAs(R, who))
  }
  await R.beat(`${tag}: open Proposals and search ${r.item}${r.searchNote ? `, ${r.searchNote}` : ""}`, () => searchProposals(R, r.item), { dwell: 2200 })
  await R.beat(`${tag}: open the ${r.type.replace(/_/g, " ")} proposal`, () => openRow(R, prop))
  for (const title of r.panels ?? DEFAULT_PANELS) {
    await R.beat(`${tag}: ${title}`, () => readPanel(R, title, title === "Evidence" ? 360 : 0), { dwell: title === "Evidence" ? 2200 : 1500 })
  }
  const autoApprove = R.page.getByRole("button", { name: "Run auto-approve", exact: true })
  if (r.approval === "named") await expect(autoApprove).toHaveCount(0)
  if (policy) {
    await R.beat(`${tag}: run auto-approve and show the policy decision`, async () => {
      await R.h.click(autoApprove)
      await expect(R.page.getByText("by policy", { exact: true })).toBeVisible()
    }, { dwell: 2200 })
  } else {
    await R.beat(`${tag}: approve as ${who}`, () => approve(R, r.comment ?? ""))
  }
  if (r.approval) {
    const decision = (await R.get(prop.id)).decisions?.at(-1)
    if (decision?.decision !== "approve" || decision.who !== (policy ? POLICY_AUTO_APPROVER : who)) {
      throw new Error(`${prop.id} has no approval from ${policy ? POLICY_AUTO_APPROVER : who}`)
    }
  }
  await R.beat(`${tag}: open live execution`, () => openLive(R))
  if (r.fault) await R.beat(`${tag}: arm the demo fault (Maximo fails after the SAP posting)`, () => armFault(R))
  await postAndWatch(R, prop.id, tag)
  await showResult(R, { docs: r.docs, mail: r.mail })
  await R.expectStatus(prop.id, r.expect ?? "executed")
  return prop
}

/* --------------------------------------------------------------- episode flows */

export type Flow = { id: string; title: string; run: (R: Rec) => Promise<void> }

async function overview(R: Rec, label: string) {
  await R.beat(label, async () => {
    await R.page.goto("/")
    await R.settle()
    await R.h.park()
  }, { dwell: 1600 })
}

type Cluster = { id: string; kind?: string | null; survivor?: string | null; members: string[] }
type ClusterRow = Omit<Cluster, "members"> & { members: (string | { itemnum: string })[] }

async function openCluster(R: Rec, item: string): Promise<Cluster> {
  const h = await R.api<{ clusters: ClusterRow[] }>("/api/harmonize")
  const rows: Cluster[] = h.clusters.map((x) => ({ ...x, members: x.members.map((m) => (typeof m === "string" ? m : m.itemnum)) }))
  const c = rows.find((x) => (x.kind ?? "confirmed") === "confirmed" && x.members.includes(item))
  if (!c) throw new Error(`no confirmed cluster holds ${item}`)
  await goNav(R, "Harmonize")
  const row = R.page.locator("tbody tr").filter({ has: R.page.getByText(c.survivor ?? item, { exact: true }) }).first()
  await R.h.click(row.getByText(c.survivor ?? item, { exact: true }).first())
  await R.page.waitForURL(/\/harmonize\/[^/]+$/, { timeout: 20_000 })
  await R.settle()
  return c
}

/** Cluster page: compare the members, propose the merge with a typed note, follow the link to the new proposal. */
async function proposeMerge(R: Rec, c: Cluster, survivor: string, note: string) {
  await R.beat(`${survivor}: the cluster, members side by side`, async () => {
    await R.h.hover(R.page.getByRole("heading", { name: /Stock by place/ }).first(), { ms: 500 }).catch(() => undefined)
    for (const m of c.members.filter((x) => x !== survivor).slice(0, 2)) {
      await R.h.click(R.page.getByRole("tab", { name: m, exact: true }).first())
      await R.h.dwell(900)
    }
  }, { dwell: 1800 })
  await R.beat(`${survivor}: propose the merge`, async () => {
    await R.h.click(R.page.getByRole("button", { name: "Propose merge" }).first())
    const dlg = R.page.getByRole("dialog")
    await dlg.waitFor()
    await R.h.dwell(500)
    await R.h.type(dlg.locator("#mg-note"), note)
    await R.h.click(dlg.getByRole("button", { name: "Propose merge" }))
    await dlg.waitFor({ state: "hidden", timeout: 30_000 })
    await R.page.getByText("Merge proposed").first().waitFor({ timeout: 15_000 })
  }, { dwell: 1800 })
}

const E1: Flow = {
  id: "E1",
  title: "Harmonize",
  run: async (R) => {
    await overview(R, "Overview of the plant network")
    await R.beat("Act as the data steward", () => actAs(R, "Tom Brennan"))
    await R.beat("Harmonize: duplicate clusters with the value they hold", () => goNav(R, "Harmonize"), { dwell: 2200 })

    // First cluster: the five-number 6205 family, merged with 309 across both plants.
    let c: Cluster | undefined
    await R.beat("Open the 6205 cluster", async () => {
      c = await openCluster(R, "BRG-6205")
    }, { dwell: 2000 })
    await proposeMerge(R, c!, "BRG-6205", "Same sealed 6205, five numbers, merge into BRG-6205")
    const first = await R.find("BRG-6205", "duplicate_item")
    R.remember(first, "approved")
    const who = first.approval?.approver?.name && PERSONA_NAMES.has(first.approval.approver.name) ? first.approval.approver.name : "Tom Brennan"
    if (who === "Tom Brennan") {
      await R.beat("Open the merge proposal from the cluster", async () => {
        await R.h.click(R.page.getByRole("link", { name: first.id }).first())
        await R.page.waitForURL(/\/proposals\//, { timeout: 20_000 })
        await R.settle()
      })
    } else {
      await R.beat(`Switch to ${who}, the approver the policy names`, () => actAs(R, who))
      await R.beat("Find the merge proposal", () => searchProposals(R, "BRG-6205"), { dwell: 1800 })
      await R.beat("Open the merge proposal", () => openRow(R, first))
    }
    for (const title of ["Recommendation", "Evidence", "What approval will post"]) {
      await R.beat(`6205 merge: ${title}`, () => readPanel(R, title, title === "Evidence" ? 360 : 0), { dwell: 1800 })
    }
    await R.beat("6205 merge: approve", () => approve(R, "Same sealed 6205, five numbers, merge into BRG-6205"))
    await R.beat("6205 merge: open live execution", () => openLive(R))
    await postAndWatch(R, first.id, "6205 merge")
    await showResult(R, {})
    await R.expectStatus(first.id, "executed")

    // Second cluster: the 6310 pair, same path, shorter.
    let c2: Cluster | undefined
    await R.beat("Back to Harmonize, open the 6310 cluster", async () => {
      c2 = await openCluster(R, "BRG-6310-SKF")
    }, { dwell: 1600 })
    await proposeMerge(R, c2!, "BRG-6310-SKF", "Same SKF 6310-2RS1, merge into BRG-6310-SKF")
    const second = await R.find("BRG-6310-SKF", "duplicate_item")
    R.remember(second, "approved")
    await R.beat("Open the 6310 merge proposal", async () => {
      await R.h.click(R.page.getByRole("link", { name: second.id }).first())
      await R.page.waitForURL(/\/proposals\//, { timeout: 20_000 })
      await R.settle()
    })
    await R.beat("6310 merge: approve", () => approve(R, "Same SKF 6310-2RS1, merge into BRG-6310-SKF"))
    await R.beat("6310 merge: open live execution", () => openLive(R))
    await postAndWatch(R, second.id, "6310 merge")
    await showResult(R, {})
    await R.expectStatus(second.id, "executed")

    // The create gate: a new request for the same bearing is blocked.
    await R.beat("Back to Harmonize: new material request", async () => {
      await goNav(R, "Harmonize")
      await R.h.click(R.page.getByRole("button", { name: "New material" }))
      await R.page.getByRole("dialog").waitFor()
    }, { dwell: 900 })
    await R.beat("Type a new request for a bearing that already exists", async () => {
      await R.h.type(R.page.locator("#nm-description"), "BEARING 25X52X15 2RS")
      await R.page.getByRole("link", { name: "Use instead" }).first().waitFor({ timeout: 20_000 })
    }, { dwell: 3200 })
    await R.beat("The gate blocks it and names the material to use instead", async () => {
      const use = R.page.getByRole("link", { name: "Use instead" }).first()
      if (await use.count()) await R.h.hover(use, { ms: 600 })
    }, { dwell: 2800 })
  },
}

/** A flow made of one proposal run. */
function single(id: string, title: string, r: ProposalRun, lead?: (R: Rec) => Promise<void>): Flow {
  return {
    id,
    title,
    run: async (R) => {
      await overview(R, "Overview of the plant network")
      if (lead) await lead(R)
      await proposalFlow(R, r)
    },
  }
}

const E2 = single("E2", "Intra-plant transfer with reservations", {
  item: "BRG-6205",
  type: "transfer",
  persona: "Luis Ortega",
  comment: "Approved, D-110 job is due in three days",
})

const E3 = single("E3", "Reservation trap", {
  item: "BLT-B68",
  type: "transfer",
  persona: "Luis Ortega",
  comment: "Approved, CV-14 and CV-15 belt jobs overlap",
})

const E4 = single("E4", "Critical-A cross-plant two-step STO", {
  item: "SEAL-3300",
  type: "transfer",
  persona: "Marcus Bell",
  comment: "Approved, outage window Thu 06:00",
  panels: ["Transfer chain", "Recommendation", "Evidence", "What approval will post", "Policy rule hit"],
  docs: true,
  mail: true,
})

const E5 = single("E5", "E&O redeploy", {
  item: "IMP-PMP-4X3",
  type: "transfer",
  persona: "Luis Ortega",
  comment: "Approved, redeploy the idle impeller to P-121",
})

const E6 = single("E6", "Buy, do not move", {
  item: "PLC-1756-IB16",
  type: "requisition",
  persona: "Kevin Doyle",
  approval: "named",
  comment: "PR released, expedite with the distributor",
  panels: ["Recommendation", "Evidence", "Policy rule hit"],
})

const E7: Flow = {
  id: "E7",
  title: "Approval threshold",
  run: async (R) => {
    await overview(R, "Overview of the plant network")
    await proposalFlow(R, {
      item: "VFD-ACS580-15",
      type: "transfer",
      persona: "Marcus Bell",
      approval: "named",
      comment: "Approved, CT-4 turnaround",
      panels: ["Recommendation", "Policy rule hit", "Evidence"],
      tag: "VFD",
    })
    await proposalFlow(R, {
      item: "GSK-SPW-150",
      type: "transfer",
      persona: "Luis Ortega",
      approval: "policy",
      panels: ["Recommendation", "Policy rule hit"],
      tag: "Gasket",
    })
  },
}

const E8: Flow = {
  id: "E8",
  title: "In-transit coverage",
  run: async (R) => {
    await overview(R, "Overview of the plant network")
    const info = await R.find("FLT-HYD-10M", "covered_by_in_transit")
    R.remember(info, "information only")
    const open = (await R.api<{ proposals: Prop[] }>("/api/proposals")).proposals.filter((p) => p.item === "FLT-HYD-10M" && p.type === "transfer" && ["proposed", "auto_approvable", "approved"].includes(p.status))
    if (open.length) throw new Error("a transfer is proposed for the covered position")
    await R.beat("Act as the storeroom lead", () => actAs(R, "Luis Ortega"))
    await R.beat("Proposals: search FLT-HYD-10M, one information card and no transfer", () => searchProposals(R, "FLT-HYD-10M"), { dwell: 3200 })
    await R.beat("Open the covered-in-transit card", () => openRow(R, info))
    for (const title of ["Recommendation", "Evidence"]) {
      await R.beat(`In transit: ${title}`, () => readPanel(R, title, title === "Evidence" ? 300 : 0), { dwell: 2400 })
    }
    await R.beat("Nothing to approve: no write is proposed", async () => {
      const h = await R.heading("Approval")
      if (h) await R.h.hover(h, { ms: 600 })
    }, { dwell: 3000 })
  },
}

const E9: Flow = {
  id: "E9",
  title: "Drift blocks execution, then reconcile",
  run: async (R) => {
    await overview(R, "Overview of the plant network")
    const item = "VLV-BALL-2"
    const open = (await R.api<{ proposals: Prop[] }>("/api/proposals")).proposals.filter((p) => p.item === item && p.type === "transfer" && ["proposed", "auto_approvable", "approved"].includes(p.status))
    if (open.length) throw new Error("a movement is proposed while the systems disagree")
    await R.beat("Act as the plant controller", () => actAs(R, "Elaine Cho"))
    await proposalFlow(R, {
      item,
      type: "reconciliation_drift",
      persona: "Elaine Cho",
      comment: "Cycle count confirms the Maximo balance",
      tag: "Drift",
      searchNote: "only a drift card, no movement while Maximo and SAP disagree",
    })
    await R.beat("Rescan both systems", async () => {
      await goNav(R, "Proposals")
      await R.h.click(R.page.getByRole("button", { name: "Rescan" }))
      await R.page.getByText(/Scan finished/).first().waitFor({ timeout: 60_000 })
    }, { dwell: 1500 })
    await R.beat(`Search ${item} again: only the posted reconcile remains, no new drift card`, async () => {
      await R.h.type(R.page.getByPlaceholder("Search item, proposal, approver"), item)
      await R.page.waitForTimeout(800)
    }, { dwell: 3200 })
  },
}

const E10: Flow = {
  id: "E10",
  title: "Safety: reject, compensate, replay",
  run: async (R) => {
    await overview(R, "Overview of the plant network")
    // 1. A rejection with a reason.
    const coup = await R.find("COUP-GRID-1060", "transfer")
    R.remember(coup, "rejected")
    await R.beat("Act as the storeroom lead", () => actAs(R, "Luis Ortega"))
    await R.beat("Search COUP-GRID-1060", () => searchProposals(R, "COUP-GRID-1060"), { dwell: 1600 })
    await R.beat("Open the transfer proposal", () => openRow(R, coup))
    await R.beat("Read the recommendation and evidence", async () => {
      await readPanel(R, "Recommendation")
      await R.h.dwell(1000)
      await readPanel(R, "Evidence", 300)
    }, { dwell: 2000 })
    await R.beat("Reject with a reason", () => reject(R, "Rejected: hold for MOC-4471 review"), { dwell: 2200 })
    await R.expectStatus(coup.id, "rejected")

    // 2. A Maximo failure after the SAP posting: 311 then 312.
    await proposalFlow(R, {
      item: "BRG-6204",
      type: "transfer",
      persona: "Luis Ortega",
      comment: "Approved",
      panels: ["Recommendation", "Evidence"],
      fault: true,
      expect: "compensated",
      tag: "311 then fault",
    })

    // 3. The STO case: 641/101, fault, then 102/642, then a clean retry on the same page.
    const sto = await R.find("SEAL-3300", "transfer")
    R.remember(sto, "executed after a retry")
    await R.beat("Act as the approver", () => actAs(R, "Marcus Bell"))
    await R.beat("Search SEAL-3300", () => searchProposals(R, "SEAL-3300"), { dwell: 1600 })
    await R.beat("Open the transfer proposal", () => openRow(R, sto))
    await R.beat("Read the evidence", () => readPanel(R, "Evidence", 300), { dwell: 1800 })
    await R.beat("Approve as Marcus Bell", () => approve(R, "Approved, outage window Thu 06:00"))
    await R.beat("Open live execution", () => openLive(R))
    await R.beat("Arm the demo fault", () => armFault(R))
    await postAndWatch(R, sto.id, "STO then fault")
    await showResult(R, { docs: false })
    await R.expectStatus(sto.id, "compensated")
    await R.beat("Back to the top of mission control", async () => {
      await R.h.wheel(-600)
    }, { dwell: 1200 })
    await postAndWatch(R, sto.id, "Retry")
    await showResult(R, { docs: true })
    await R.expectStatus(sto.id, "executed")
    await R.beat("Replay is not offered: the proposal is executed and closed", async () => {
      await R.h.click(R.page.getByRole("link", { name: "Proposal", exact: true }).first())
      await R.page.waitForURL(/\/proposals\//, { timeout: 20_000 })
      await R.settle()
      const h = await R.heading("Approval")
      if (h) await R.h.hover(h, { ms: 600 })
    }, { dwell: 2600 })
    await R.beat("The audit trail holds every attempt", async () => {
      await R.h.click(R.page.getByRole("tab", { name: /^Audit/ }))
      await R.page.waitForTimeout(800)
    }, { dwell: 2800 })
  },
}

const E11: Flow = {
  id: "E11",
  title: "Valuation price difference",
  run: async (R) => {
    await overview(R, "Overview of the plant network")
    const { mode } = await R.api<{ mode: { sap: string } }>("/api/episodes")
    const live = mode.sap === "real"
    const proposal = await proposalFlow(R, {
      item: "IMP-PMP-4X3",
      type: "transfer",
      persona: "Luis Ortega",
      comment: "Approved, price difference noted for the controller",
      panels: ["Recommendation", "Evidence", "What approval will post", "Policy rule hit"],
      docs: true,
      mail: true,
      transferPlants: ["1710", "1720"],
      searchNote: "Pasadena to Geismar",
    })
    const { valuation } = await R.get(proposal.id)
    const source = live ? "SAP (MBEW)" : "Maximo unit cost x mapping valuation_factor"
    if (valuation?.source !== source || !valuation.price_difference || valuation.from?.plant !== "1710" || valuation.to?.plant !== "1720") {
      throw new Error(`${proposal.id} lacks a distinct 1710-to-1720 valuation from ${source}`)
    }
    const label = live ? "Valuation impact: live SAP material prices" : "Valuation impact: synthetic lab prices"
    await R.beat(label, async () => {
      await R.h.click(R.page.getByRole("link", { name: "Proposal", exact: true }).first())
      await R.page.waitForURL(/\/proposals\//, { timeout: 20_000 })
      const valuationHeading = R.page.getByRole("heading", { name: "Valuation impact" })
      await valuationHeading.scrollIntoViewIfNeeded()
      await R.h.hover(valuationHeading, { ms: 600 })
      await expect(R.page.getByText(`Source: ${source}`, { exact: true })).toBeInViewport()
    }, { dwell: 3500 })
  },
}

export const FLOWS: Flow[] = [E1, E2, E3, E4, E5, E6, E7, E8, E9, E10, E11]
export const EPISODE_IDS = FLOWS.map((f) => f.id)

/** Write scenes.json next to the video. The shell script adds the encoded video's duration and size afterwards. */
export function writeScenes(dir: string, flow: Flow, R: Rec, extra: Record<string, unknown> = {}, name = "scenes.json") {
  fs.mkdirSync(dir, { recursive: true })
  const file = path.join(dir, name)
  fs.writeFileSync(
    file,
    JSON.stringify(
      {
        episode: flow.id,
        title: flow.title,
        video: { file: "screen.mp4", width: 1920, height: 1080, fps: 30 },
        timing:
          "Seconds from the start of the recording clock. The browser video starts a few hundred milliseconds before this clock does; the shell script reports the measured offset in video.offset_s when it can.",
        pace: R.pace,
        scenes: R.scenes,
        proposals: R.proposals,
        warnings: R.warnings,
        ...extra,
      },
      null,
      2
    )
  )
  return file
}
