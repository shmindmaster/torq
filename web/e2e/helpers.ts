import fs from "node:fs"
import path from "node:path"
import { fileURLToPath } from "node:url"
import type { Page } from "@playwright/test"

const SHOT_DIR = fileURLToPath(new URL("./screenshots", import.meta.url))

/** /api routes that live on branches not merged here yet: a 404 or 400 from them is expected, not a failure. */
export const UNMERGED_ROUTES: RegExp[] = [/^\/api\/(assistant|onboarding|eam|live)(\/|$)/]

/** Console error text that is dev-server noise, not an application fault. */
const IGNORED_CONSOLE = [
  /\[HMR\]/i,
  /webpack-hmr/i,
  /hot-update/i,
  /Fast Refresh/i,
  /favicon/i,
  /Download the React DevTools/i,
  // The browser reports every failed fetch as this console error; failed responses are judged separately below.
  /^Failed to load resource/i,
]

export type ConsoleWatch = {
  /** Console errors and uncaught page exceptions. */
  errors: string[]
  /** /api responses with status >= 500, /api request failures, and other 4xx not on the allowlist; also failed same-origin assets. */
  failures: string[]
  /** 4xx responses on allowlisted routes, kept for the report. */
  tolerated: string[]
  /** Every problem found so far, errors first. */
  problems: () => string[]
  clear: () => void
}

type Pattern = string | RegExp

function matches(p: Pattern, text: string) {
  return typeof p === "string" ? text.includes(p) : p.test(text)
}

/**
 * Collect console errors and failed API calls for a page.
 * `tolerate` lists /api path patterns (matched against the URL path, e.g. "/api/assistant/suggestions") whose 4xx
 * responses are expected; it defaults to the routes that are not merged into this branch. 5xx and network failures are never tolerated.
 */
export function watchConsole(page: Page, opts: { tolerate?: Pattern[] } = {}): ConsoleWatch {
  const tolerate = opts.tolerate ?? UNMERGED_ROUTES
  const errors: string[] = []
  const failures: string[] = []
  const tolerated: string[] = []

  page.on("console", (msg) => {
    if (msg.type() !== "error") return
    const text = msg.text()
    if (IGNORED_CONSOLE.some((re) => re.test(text))) return
    errors.push(`console.error: ${text}`)
  })
  page.on("pageerror", (err) => {
    errors.push(`pageerror: ${err.message}`)
  })
  page.on("response", (res) => {
    const status = res.status()
    if (status < 400) return
    let pathname = ""
    try {
      pathname = new URL(res.url()).pathname
    } catch {
      return
    }
    const label = `${status} ${res.request().method()} ${pathname}`
    if (pathname.startsWith("/api/")) {
      if (status < 500 && tolerate.some((p) => matches(p, pathname))) {
        tolerated.push(label)
        return
      }
      failures.push(label)
      return
    }
    // Same-origin pages and assets: favicon and dev HMR requests are noise, anything else that fails is a real fault.
    if (/favicon|hot-update|webpack-hmr/i.test(pathname)) return
    let pageOrigin = ""
    try {
      pageOrigin = new URL(page.url()).origin
    } catch {
      pageOrigin = ""
    }
    if (new URL(res.url()).origin === pageOrigin) failures.push(label)
  })
  page.on("requestfailed", (req) => {
    let pathname = ""
    try {
      pathname = new URL(req.url()).pathname
    } catch {
      return
    }
    if (!pathname.startsWith("/api/")) return
    const reason = req.failure()?.errorText ?? "unknown"
    // A navigation or a poll that is cancelled mid-flight is not a server fault.
    if (/ERR_ABORTED|NS_BINDING_ABORTED|aborted/i.test(reason)) return
    failures.push(`request failed ${req.method()} ${pathname}: ${reason}`)
  })

  return {
    errors,
    failures,
    tolerated,
    problems: () => [...errors, ...failures],
    clear: () => {
      errors.length = 0
      failures.length = 0
      tolerated.length = 0
    },
  }
}

/** Save a viewport screenshot to e2e/screenshots/<name>.png and return its path. */
export async function shot(page: Page, name: string, opts: { fullPage?: boolean } = {}): Promise<string> {
  fs.mkdirSync(SHOT_DIR, { recursive: true })
  const file = path.join(SHOT_DIR, `${name.replace(/[^\w.-]+/g, "-")}.png`)
  await page.screenshot({ path: file, fullPage: opts.fullPage ?? false })
  return file
}

/**
 * Wait until a screen has finished loading: network idle (best effort, polling screens never go fully idle)
 * and no skeleton or aria-busy element left on the page.
 */
export async function settle(page: Page, opts: { timeout?: number } = {}): Promise<void> {
  const timeout = opts.timeout ?? 20_000
  await page.waitForLoadState("domcontentloaded")
  await page.waitForLoadState("networkidle", { timeout: Math.min(timeout, 8_000) }).catch(() => undefined)
  await page.waitForFunction(() => !document.querySelector('[aria-busy="true"], [data-slot="skeleton"]'), undefined, { timeout })
  // One frame for transitions and number animations to finish before a screenshot.
  await page.waitForTimeout(250)
}
