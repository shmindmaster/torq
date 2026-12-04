import fs from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { test, type Locator, type Page } from "@playwright/test"

import { installCursor, paceFromEnv } from "./cursor"
import { FLOWS, Rec, writeScenes } from "./episodes"

/**
 * UNTESTED AGAINST A REAL SAP SYSTEM. Written from SAP WebGUI behaviour and never run against the appliance: selectors are
 * tried in several forms and every step is soft, so a screen that differs leaves a warning in sap.scenes.json and a clip
 * that still ends on whatever SAP showed, rather than a failed run. Verify once on the lab appliance before relying on it.
 *
 * Optional step behind CAPTURE_SAP=1 (scripts/record_episodes.sh), real mode only. For each selected episode it logs in to
 *   ${SAP_BASE_URL}/sap/bc/gui/sap/its/webgui?sap-client=${SAP_CLIENT:-100}
 * with SAP_USER and SAP_PASSWORD, then shows the episode's evidence screens for its real materials: MMBE (stock overview)
 * and, for episodes that post stock movements, MB51 (material documents). ME23N, VL03N and ME53N are not driven: they need
 * document numbers that only exist after a live run; the product films show those numbers in Live mission control instead.
 *
 * Input: SAP_TARGETS, a JSON object written by the shell script: { "E4": { "materials": ["SP005"], "transactions": ["MB51","MMBE"], "plants": ["1710","1720"] } }.
 * Output per episode in RECORD_OUT: sap.webm (converted to sap.mp4 by the script) and sap.scenes.json.
 * The password is typed into the logon field like any user would; it is read from the environment and never printed.
 */
const HERE = path.dirname(fileURLToPath(import.meta.url))
const OUT = path.resolve(process.env.RECORD_OUT ?? path.join(HERE, "..", "..", "..", "out"))
const BASE = (process.env.SAP_BASE_URL ?? "").replace(/\/+$/, "")
const CLIENT = process.env.SAP_CLIENT ?? "100"
const wanted = (process.env.EPISODES ?? "all").split(/[\s,]+/).map((s) => s.trim().toUpperCase()).filter(Boolean)
const selected = wanted.includes("ALL") ? FLOWS : FLOWS.filter((f) => wanted.includes(f.id))
const pace = paceFromEnv()

type Target = { materials: string[]; transactions: string[]; plants: string[] }
const targets: Record<string, Target> = (() => {
  try {
    return JSON.parse(process.env.SAP_TARGETS ?? "{}")
  } catch {
    return {}
  }
})()

// SAP_TLS_VERIFY=0 is the emergency override the console honours too; the appliance normally has a trusted certificate.
test.use({ ignoreHTTPSErrors: ["0", "false", "no"].includes(String(process.env.SAP_TLS_VERIFY ?? "true").toLowerCase()) })

/** The first of several selector spellings that exists on the page. */
async function firstOf(page: Page, candidates: Locator[], waitMs = 8000): Promise<Locator | null> {
  const end = Date.now() + waitMs
  while (Date.now() < end) {
    for (const c of candidates) if ((await c.count().catch(() => 0)) > 0 && (await c.first().isVisible().catch(() => false))) return c.first()
    await page.waitForTimeout(250)
  }
  return null
}

const field = (page: Page, label: string) => [
  page.getByRole("textbox", { name: new RegExp(`^${label}`, "i") }),
  page.getByLabel(new RegExp(`^${label}`, "i")),
  page.locator(`input[title^="${label}"]`),
  page.locator(`input[aria-label^="${label}"]`),
]

async function commandField(page: Page) {
  return firstOf(page, [
    page.locator("#ToolbarOkCode"),
    page.locator('input[title="Command Field"]'),
    page.getByRole("combobox", { name: /command/i }),
    page.getByRole("textbox", { name: /command/i }),
  ])
}

test.describe("SAP evidence recordings (untested against real SAP)", () => {
  test.skip(!BASE || !process.env.SAP_USER || !process.env.SAP_PASSWORD, "SAP_BASE_URL, SAP_USER and SAP_PASSWORD are required")

  for (const flow of selected) {
    const t = targets[flow.id]
    if (!t) continue
    test(`sap ${flow.id}`, async ({ page, request }) => {
      const dir = path.join(OUT, flow.id)
      fs.mkdirSync(dir, { recursive: true })
      await installCursor(page)
      const R = new Rec(page, request, pace)
      let failure: unknown
      try {
        await R.beat("Open SAP WebGUI", async () => {
          await page.goto(`${BASE}/sap/bc/gui/sap/its/webgui?sap-client=${encodeURIComponent(CLIENT)}`)
          await R.h.park()
        }, { dwell: 1500 })

        await R.beat("Log on", async () => {
          const user = await firstOf(page, [page.locator("#sap-user"), page.getByLabel(/user/i)], 6000)
          if (!user) {
            R.warn("no logon form found: already signed in, or the logon page differs")
            return
          }
          await R.h.type(user, process.env.SAP_USER ?? "")
          const pw = await firstOf(page, [page.locator("#sap-password"), page.locator('input[type="password"]')], 3000)
          if (pw) await R.h.type(pw, process.env.SAP_PASSWORD ?? "")
          const go = await firstOf(page, [page.locator("#LOGON_BUTTON"), page.getByRole("button", { name: /log on/i })], 3000)
          if (go) await R.h.click(go)
          else await R.h.press("Enter")
          await page.waitForLoadState("domcontentloaded")
          await page.waitForTimeout(4000)
        }, { dwell: 1800 })

        const run = async (tcode: string, material: string) => {
          await R.beat(`${tcode}: open the transaction`, async () => {
            const cmd = await commandField(page)
            if (!cmd) return R.warn(`${tcode}: command field not found`)
            await R.h.type(cmd, `/n${tcode}`, { clear: true })
            await R.h.press("Enter")
            await page.waitForTimeout(2500)
          })
          await R.beat(`${tcode}: material ${material}`, async () => {
            const mat = await firstOf(page, [...field(page, "Material"), ...field(page, "Material number")], 6000)
            if (!mat) return R.warn(`${tcode}: Material field not found`)
            await R.h.type(mat, material, { clear: true })
            if (tcode === "MB51") {
              const plant = await firstOf(page, field(page, "Plant"), 3000)
              if (plant && t.plants[0]) await R.h.type(plant, t.plants[0], { clear: true })
              const date = await firstOf(page, field(page, "Posting Date"), 3000)
              if (date) await R.h.type(date, "01.01.2026", { clear: true })
            }
          })
          await R.beat(`${tcode}: execute`, async () => {
            await R.h.press("F8")
            await page.waitForTimeout(4000)
            if (tcode === "MMBE") {
              // The stock overview opens collapsed; expand the tree so every plant and storage location shows.
              await R.h.press("Shift+F4").catch(() => undefined)
              await page.waitForTimeout(1500)
            }
          }, { dwell: 3200 })
        }

        for (const tcode of t.transactions.filter((x) => x === "MMBE" || x === "MB51")) {
          for (const material of t.materials) {
            try {
              await run(tcode, material)
            } catch (e) {
              R.warn(`${tcode} ${material}: ${(e as Error).message.split("\n")[0]}`)
            }
          }
        }
        await R.h.dwell(1500)
        await page.screenshot({ path: path.join(dir, "sap-final.png") })
      } catch (e) {
        failure = e
        await page.screenshot({ path: path.join(dir, "sap-fail.png") }).catch(() => undefined)
      }
      writeScenes(dir, flow, R, { sap: true, untested: true, passed: !failure, error: failure ? String((failure as Error)?.message ?? failure).slice(0, 1500) : undefined }, "sap.scenes.json")
      await page.close()
      await page.video()?.saveAs(path.join(dir, "sap.webm"))
      // A clip that ends on a SAP screen is still useful; a missing logon page is a skip-worthy warning, not a failed run.
      if (failure) console.warn(`SAP capture for ${flow.id} stopped early: ${String(failure)}`)
    })
  }
})
