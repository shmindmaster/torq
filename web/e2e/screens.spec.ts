import { expect, test, type APIRequestContext, type Page } from "@playwright/test"

import { settle, shot, watchConsole } from "./helpers"

type Prop = { id: string; type: string; status: string; actionable?: boolean; scope?: string; item: string }

async function proposals(request: APIRequestContext): Promise<Prop[]> {
  const r = await request.get("/api/proposals")
  expect(r.ok()).toBeTruthy()
  return (await r.json()).proposals as Prop[]
}

async function candidates(request: APIRequestContext) {
  const all = await proposals(request)
  return all.filter((p) => p.type === "transfer" && p.actionable && ["proposed", "approved"].includes(p.status))
}

async function visit(page: Page, path: string, name: string) {
  const watch = watchConsole(page)
  await page.goto(path)
  await settle(page)
  await expect(page.locator("main").first()).toBeVisible()
  await shot(page, name)
  expect(watch.problems(), `console or API problems on ${path}`).toEqual([])
}

const SCREENS: [string, string][] = [
  ["/", "overview"],
  ["/proposals", "proposals"],
  ["/harmonize", "harmonize"],
  ["/live", "live-list"],
  ["/value", "value"],
  ["/workflows", "workflows"],
  ["/analyze/performance", "analyze-performance"],
  ["/analyze/breakdown", "analyze-breakdown"],
  ["/analyze/runs", "analyze-runs"],
  ["/analyze/alerts", "analyze-alerts"],
  ["/connections", "connections"],
  ["/onboarding", "onboarding"],
  ["/records/work-orders", "records-work-orders"],
  ["/records/inventory", "records-inventory"],
  ["/records/inventory-usage", "records-inventory-usage"],
  ["/records/assets", "records-assets"],
  ["/audit", "audit"],
  ["/policy", "policy"],
  ["/settings", "settings"],
  ["/workspace/planner", "workspace-planner"],
  ["/workspace/approver", "workspace-approver"],
  ["/workspace/storeroom", "workspace-storeroom"],
  ["/workspace/steward", "workspace-steward"],
  ["/workspace/controller", "workspace-controller"],
]

test.describe("screens at 1920x1080", () => {
  test.use({ viewport: { width: 1920, height: 1080 } })

  for (const [path, name] of SCREENS) {
    test(`screen ${path}`, async ({ page }) => {
      await visit(page, path, name)
    })
  }

  test("proposal detail, workflow canvas, cluster and live pages", async ({ page, request }) => {
    const c = await candidates(request)
    expect(c.length).toBeGreaterThan(2)
    await visit(page, `/proposals/${c[0].id}`, "proposal-detail")
    await visit(page, `/live/${c[0].id}`, "live-detail-waiting")
    const wf = await (await request.get("/api/workflows")).json()
    await visit(page, `/workflows/${wf.workflows[0].id}`, "workflow-detail")
    const h = await (await request.get("/api/harmonize")).json()
    if (h.clusters.length) await visit(page, `/harmonize/${h.clusters[0].id}`, "harmonize-cluster")
    const runs = await (await request.get("/api/analyze/runs")).json()
    if (runs.runs.length) await visit(page, `/analyze/runs/${runs.runs[0].id}`, "analyze-run-detail")
  })

  test("command palette and assistant open", async ({ page }) => {
    const watch = watchConsole(page)
    await page.goto("/")
    await settle(page)
    await page.keyboard.press("Control+k")
    await expect(page.getByRole("dialog")).toBeVisible()
    await page.getByPlaceholder(/search|type/i).first().fill("proposals")
    await shot(page, "command-palette")
    await page.keyboard.press("Escape")
    await page.getByRole("button", { name: "Open assistant" }).click()
    await expect(page.getByRole("dialog")).toBeVisible()
    await settle(page)
    await shot(page, "assistant")
    expect(watch.problems()).toEqual([])
  })

  test("create gate blocks a duplicate material", async ({ page }) => {
    const watch = watchConsole(page)
    await page.goto("/harmonize")
    await settle(page)
    await page.getByRole("button", { name: /new material/i }).click()
    await page.getByLabel("Description").fill("BEARING 25X52X15 2RS")
    await expect(page.getByRole("dialog").getByText(/block/i).first()).toBeVisible({ timeout: 15_000 })
    await shot(page, "create-gate-block")
    expect(watch.problems()).toEqual([])
  })

  test("approve a proposal from the detail page", async ({ page, request }) => {
    const watch = watchConsole(page)
    const c = (await candidates(request)).filter((p) => p.status === "proposed")
    expect(c.length).toBeGreaterThan(0)
    const id = c[0].id
    await page.goto(`/proposals/${id}`)
    await settle(page)
    await page.getByRole("button", { name: "Approve", exact: true }).click()
    await page.getByRole("dialog").getByRole("button", { name: "Approve", exact: true }).click()
    await expect.poll(async () => (await (await request.get(`/api/proposals/${id}`)).json()).status, { timeout: 15_000 }).toBe("approved")
    await settle(page)
    await shot(page, "proposal-approved")
    expect(watch.problems()).toEqual([])
  })

  test("live execution reaches completed, then a fault compensates", async ({ page, request }) => {
    const c = (await candidates(request)).filter((p) => p.status === "proposed")
    expect(c.length).toBeGreaterThan(1)

    async function run(id: string, name: string, expected: string) {
      const watch = watchConsole(page)
      await page.goto(`/live/${id}`)
      await settle(page)
      await page.getByLabel("Dry run").click()
      await page.getByRole("button", { name: "Post for real" }).click()
      await page.getByRole("button", { name: "Post documents" }).click()
      await expect
        .poll(async () => (await (await request.get(`/api/live/${id}`)).json()).run.state, { timeout: 45_000 })
        .toBe(expected)
      await settle(page)
      await shot(page, name)
      expect(watch.problems()).toEqual([])
    }

    await run(c[0].id, "live-completed", "completed")
    const arm = await request.post("/api/demo/fault", { data: { op: "complete" } })
    expect(arm.ok()).toBeTruthy()
    await run(c[1].id, "live-compensated", "compensated")
  })
})

test.describe("phone approvals at 390x844", () => {
  test.use({ viewport: { width: 390, height: 844 }, hasTouch: true, isMobile: true })

  test("/m/approvals", async ({ page }) => {
    const watch = watchConsole(page)
    await page.goto("/m/approvals")
    await settle(page)
    const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
    expect(overflow).toBeLessThanOrEqual(0)
    await shot(page, "phone-approvals")
    expect(watch.problems()).toEqual([])
  })
})
