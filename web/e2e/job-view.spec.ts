import { expect, test, type APIRequestContext, type Page } from "@playwright/test"

import { settle, shot, watchConsole } from "./helpers"

type Prop = { id: string; type: string; status: string; actionable?: boolean; item: string }

async function getProposals(request: APIRequestContext): Promise<Prop[]> {
  const r = await request.get("/api/proposals")
  expect(r.ok()).toBeTruthy()
  return (await r.json()).proposals as Prop[]
}

async function assertNoHorizontalOverflow(page: Page) {
  const overflow = await page.evaluate(() => document.documentElement.scrollWidth - document.documentElement.clientWidth)
  expect(overflow, "horizontal overflow").toBeLessThanOrEqual(0)
}

test.describe("job view ownership and turns", () => {
  test.afterAll(async ({ request }) => {
    await request.post("/api/reset", { data: {} })
    await request.post("/api/demo/week", { data: {} })
  })

  test("pending, executed, compensated and rejected at 1440px and 390px with keyboard filters", async ({ page, request }) => {
    // Start from a clean reset + scan so every proposal state is deterministic.
    const reset = await request.post("/api/reset", { data: {} })
    expect(reset.ok()).toBeTruthy()
    const scan = await request.post("/api/scan", { data: { approver: "Marcus Bell" } })
    expect(scan.ok()).toBeTruthy()

    const all = await getProposals(request)
    const seal = all.find((p) => p.item === "SEAL-3300" && p.type === "transfer")
    const brg = all.find((p) => p.item === "BRG-6204" && p.type === "transfer")
    const other = all.find((p) => p.actionable && p.status === "proposed" && p.id !== seal?.id && p.id !== brg?.id)
    expect(seal, "SEAL-3300 proposal").toBeTruthy()
    expect(brg, "BRG-6204 proposal").toBeTruthy()
    expect(other, "third open proposal").toBeTruthy()

    const watch = watchConsole(page)

    // 1. Pending approval at 1440px
    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto(`/proposals/${seal!.id}`)
    await settle(page)
    await assertNoHorizontalOverflow(page)
    const banner = page.getByTestId("job-turn-banner")
    await expect(banner).toContainText("Planner")
    await expect(banner).toContainText("Marcus Bell")
    await expect(page.locator('[data-step-id="approval"]')).toHaveAttribute("data-step-state", "now")
    await expect(page.locator('[data-step-id="approval"]')).toHaveAttribute("aria-current", "step")
    await expect(page.locator('[data-step-id="physical_issue"]')).toContainText(/waiting on technician, not recorded in torq/i)
    await shot(page, "job-pending-1440", { fullPage: true })

    // Keyboard interaction: focus and activate Technician owner filter via Enter, then return to All.
    const techFilter = page.getByRole("button", { name: /^Technician/ })
    await techFilter.focus()
    await page.keyboard.press("Enter")
    await expect(techFilter).toHaveAttribute("aria-pressed", "true")
    await expect(page.locator('[data-step-id="physical_issue"]')).toBeVisible()
    await expect(page.locator('[data-step-id="scan"]')).toHaveCount(0)
    const allFilter = page.getByRole("button", { name: /^All/ })
    await allFilter.focus()
    await page.keyboard.press("Space")
    await expect(allFilter).toHaveAttribute("aria-pressed", "true")
    await expect(page.locator('[data-step-id="scan"]')).toBeVisible()

    // 2. Pending approval at 390px phone width
    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto(`/proposals/${seal!.id}`)
    await settle(page)
    await assertNoHorizontalOverflow(page)
    await expect(page.getByTestId("job-turn-banner")).toContainText("Marcus Bell")
    await shot(page, "job-pending-390", { fullPage: true })

    // 3. Executed transfer -> waiting on technician, not recorded in Torq (1440px and 390px)
    const execRes = await request.post(`/api/proposals/${seal!.id}/approve`, {
      data: { approver: "Marcus Bell", reason: "pump outage", execute: true, dry_run: false },
    })
    expect(execRes.ok()).toBeTruthy()

    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto(`/proposals/${seal!.id}`)
    await settle(page)
    await assertNoHorizontalOverflow(page)
    await expect(page.getByTestId("job-turn-banner")).toContainText(/waiting on technician, not recorded in torq/i)
    await expect(page.locator('[data-step-id="SAP_PO_CREATE"]')).toHaveAttribute("data-step-state", "done")
    await expect(page.locator('[data-step-id="RECONCILE"]')).toHaveAttribute("data-step-state", "done")
    await expect(page.locator('[data-step-id="physical_issue"]')).toHaveAttribute("data-step-state", "waiting")
    await shot(page, "job-executed-1440", { fullPage: true })

    await page.setViewportSize({ width: 390, height: 844 })
    await page.goto(`/proposals/${seal!.id}`)
    await settle(page)
    await assertNoHorizontalOverflow(page)
    await shot(page, "job-executed-390", { fullPage: true })

    // 4. Failed and compensated (fault on Maximo complete) at 1440px
    const arm = await request.post("/api/demo/fault", { data: { op: "complete" } })
    expect(arm.ok()).toBeTruthy()
    const compRes = await request.post(`/api/proposals/${brg!.id}/approve`, {
      data: { approver: "Luis Ortega", reason: "fault test", execute: true, dry_run: false },
    })
    expect(compRes.ok()).toBeTruthy()

    await page.setViewportSize({ width: 1440, height: 900 })
    await page.goto(`/proposals/${brg!.id}`)
    await settle(page)
    await assertNoHorizontalOverflow(page)
    await expect(page.locator('[data-step-id="SAP_311"]')).toHaveAttribute("data-step-state", "undone")
    await expect(page.locator('[data-step-id="MX_INVUSE_COMPLETE"]')).toHaveAttribute("data-step-state", "failed")
    await shot(page, "job-compensated-1440", { fullPage: true })

    // 5. Rejected at 1440px
    const rejRes = await request.post(`/api/proposals/${other!.id}/reject`, {
      data: { approver: "Marcus Bell", reason: "hold for next outage" },
    })
    expect(rejRes.ok()).toBeTruthy()

    await page.goto(`/proposals/${other!.id}`)
    await settle(page)
    await assertNoHorizontalOverflow(page)
    await expect(page.locator('[data-step-id="approval"]')).toHaveAttribute("data-step-state", "failed")
    await expect(page.getByTestId("job-turn-banner")).toContainText(/rejected/i)
    await shot(page, "job-rejected-1440", { fullPage: true })

    expect(watch.problems(), "console or API problems").toEqual([])
  })
})
