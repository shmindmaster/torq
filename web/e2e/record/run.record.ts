import fs from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import { test } from "@playwright/test"

import { watchConsole } from "../helpers"
import { installCursor, paceFromEnv } from "./cursor"
import { FLOWS, Rec, writeScenes } from "./episodes"

/**
 * Records the selected episodes, one test each: EPISODES=E1,E4 (default: all eleven).
 * Output per episode in RECORD_OUT (default <repo>/out): raw.webm, scenes.json, final.png (fail.png when a flow throws).
 * scripts/record_episodes.sh resets the lab before each episode and converts raw.webm to screen.mp4.
 */
const HERE = path.dirname(fileURLToPath(import.meta.url))
const OUT = path.resolve(process.env.RECORD_OUT ?? path.join(HERE, "..", "..", "..", "out"))
const wanted = (process.env.EPISODES ?? "all")
  .split(/[\s,]+/)
  .map((s) => s.trim().toUpperCase())
  .filter(Boolean)
const selected = wanted.includes("ALL") ? FLOWS : FLOWS.filter((f) => wanted.includes(f.id))
const pace = paceFromEnv()

test.describe("episode recordings", () => {
  for (const flow of selected) {
    test(`record ${flow.id}`, async ({ page, request }) => {
      const dir = path.join(OUT, flow.id)
      fs.mkdirSync(dir, { recursive: true })
      await installCursor(page)
      const watch = watchConsole(page)
      const R = new Rec(page, request, pace)
      let failure: unknown
      console.log(`recording ${flow.id} ${flow.title}`)
      try {
        await flow.run(R)
        await R.h.dwell(2200) // hold the last frame
        await page.screenshot({ path: path.join(dir, "final.png") })
      } catch (e) {
        failure = e
        await page.screenshot({ path: path.join(dir, "fail.png") }).catch(() => undefined)
      }
      writeScenes(dir, flow, R, {
        passed: !failure,
        error: failure ? String((failure as Error)?.stack ?? failure).slice(0, 4000) : undefined,
        console_problems: watch.problems(),
      })
      await page.close()
      await page.video()?.saveAs(path.join(dir, "raw.webm"))
      if (failure) throw failure
    })
  }
})
