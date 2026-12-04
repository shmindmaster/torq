import type { Locator, Page } from "@playwright/test"

/**
 * Human-looking input for screen recordings.
 *
 * Playwright drives the page with synthetic events and headless Chromium draws no mouse pointer, so a recording of a bare
 * Playwright run shows UI that changes by itself. This file adds two things:
 *   1. A DOM cursor overlay (an arrow plus a click ripple) injected into every document of the page. It follows the real
 *      mouse events, so the page also sees hover and pointer states exactly as it would for a person.
 *   2. Helpers that move the mouse the way a hand does: eased curved paths, a short hover before the press, a press that
 *      lasts a moment, wheel scrolling in small eased steps, and typing with uneven key timing. Nothing jumps.
 *
 * Pace is configurable through the environment (all optional):
 *   REC_PACE      multiplier on every wait and every motion time, default 1 (2 = twice as slow, 0.5 = twice as fast)
 *   REC_DWELL_MS  rest after each beat so a viewer can read, default 1200
 *   REC_TYPE_MS   average gap between typed characters, default 85
 */

export type Pace = {
  /** Multiplier applied to every wait and motion time. */
  scale: number
  /** Rest after each beat, before the multiplier. */
  dwellMs: number
  /** Average gap between typed characters, before the multiplier. */
  typeMs: number
}

export function paceFromEnv(env: NodeJS.ProcessEnv = process.env): Pace {
  const num = (v: string | undefined, d: number) => {
    const n = Number(v)
    return Number.isFinite(n) && n > 0 ? n : d
  }
  return { scale: num(env.REC_PACE, 1), dwellMs: num(env.REC_DWELL_MS, 1200), typeMs: num(env.REC_TYPE_MS, 85) }
}

export type Point = { x: number; y: number }

const sleep = (ms: number) => new Promise<void>((r) => setTimeout(r, ms))
const clamp = (v: number, lo: number, hi: number) => Math.min(hi, Math.max(lo, v))
const easeInOutCubic = (t: number) => (t < 0.5 ? 4 * t * t * t : 1 - Math.pow(-2 * t + 2, 3) / 2)

/** Small seeded generator so a rerun moves the same way and two episodes never look copy-pasted from a fixed script. */
function mulberry32(seed: number) {
  let a = seed >>> 0
  return () => {
    a = (a + 0x6d2b79f5) >>> 0
    let t = a
    t = Math.imul(t ^ (t >>> 15), t | 1)
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61)
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296
  }
}

/** Runs in every document before its own scripts. The overlay lives on <html>, so React never touches it. */
const OVERLAY_SCRIPT = `(() => {
  if (window.top !== window) return;
  if (window.__recCursor) return;
  window.__recCursor = true;
  var KEY = "__rec_cursor_pos";
  var pos = { x: 960, y: 640 };
  try { var saved = JSON.parse(sessionStorage.getItem(KEY) || "null"); if (saved && isFinite(saved.x) && isFinite(saved.y)) pos = saved; } catch (e) {}
  var el = document.createElement("div");
  el.id = "__rec_cursor";
  el.setAttribute("aria-hidden", "true");
  el.style.cssText = "position:fixed;left:0;top:0;width:0;height:0;z-index:2147483647;pointer-events:none;will-change:transform;";
  el.innerHTML =
    '<svg width="34" height="34" viewBox="0 0 24 24" style="position:absolute;left:-3px;top:-2px;filter:drop-shadow(0 2px 3px rgba(0,0,0,.45));overflow:visible">' +
    '<path d="M4 2.5 L4 19.2 L8.3 15.3 L11.1 21.6 L14.1 20.3 L11.3 14.1 L17.2 14.1 Z" fill="#111" stroke="#fff" stroke-width="1.6" stroke-linejoin="round"/></svg>';
  var ring = document.createElement("div");
  ring.style.cssText = "position:absolute;left:-22px;top:-22px;width:44px;height:44px;border-radius:50%;border:3px solid rgba(37,99,235,.9);background:rgba(37,99,235,.18);opacity:0;transform:scale(.3);";
  el.appendChild(ring);
  function place() {
    el.style.transform = "translate3d(" + pos.x + "px," + pos.y + "px,0)";
    try { sessionStorage.setItem(KEY, JSON.stringify(pos)); } catch (e) {}
  }
  function mount() { var root = document.documentElement; if (root && !el.isConnected) root.appendChild(el); place(); }
  mount();
  document.addEventListener("readystatechange", mount);
  document.addEventListener("DOMContentLoaded", mount);
  window.addEventListener("load", mount);
  setInterval(function () { if (!el.isConnected) mount(); }, 400);
  function move(e) { pos = { x: e.clientX, y: e.clientY }; place(); }
  window.addEventListener("mousemove", move, true);
  window.addEventListener("mousedown", function (e) {
    move(e);
    ring.getAnimations().forEach(function (a) { a.cancel(); });
    ring.animate([{ opacity: 0.95, transform: "scale(.3)" }, { opacity: 0, transform: "scale(1.25)" }], { duration: 520, easing: "ease-out" });
    el.firstChild.style.transform = "scale(.88)";
  }, true);
  window.addEventListener("mouseup", function () { el.firstChild.style.transform = "scale(1)"; }, true);
  window.__recCursorSet = function (x, y) { pos = { x: x, y: y }; place(); };
})();`

export async function installCursor(page: Page): Promise<void> {
  await page.addInitScript(OVERLAY_SCRIPT)
}

type Box = { x: number; y: number; width: number; height: number }

/**
 * Moves, clicks, types, scrolls and waits like a person. One instance per page.
 * Every method resolves only when the motion has finished, so beats are as long in the video as they are in the code.
 */
export class Human {
  private pos: Point = { x: 960, y: 640 }
  private rand: () => number

  constructor(
    readonly page: Page,
    readonly pace: Pace,
    seed = 20261202
  ) {
    this.rand = mulberry32(seed)
  }

  /** Wait `ms` (scaled by REC_PACE). */
  async dwell(ms: number = this.pace.dwellMs): Promise<void> {
    await sleep(ms * this.pace.scale)
  }

  /** A shorter, slightly uneven wait, used inside an action. */
  private async beatOf(ms: number): Promise<void> {
    await sleep(ms * (0.8 + this.rand() * 0.5) * this.pace.scale)
  }

  get position(): Point {
    return { ...this.pos }
  }

  /** Put the pointer and the overlay at the first point without any visible travel, once, at the start of a recording. */
  async park(p: Point = { x: 960, y: 640 }): Promise<void> {
    this.pos = p
    await this.page.mouse.move(p.x, p.y)
    await this.page.evaluate(([x, y]) => (window as unknown as { __recCursorSet?: (x: number, y: number) => void }).__recCursorSet?.(x, y), [p.x, p.y]).catch(() => undefined)
  }

  /** Glide the pointer to a viewport point along a gently curved, eased path. */
  async glideTo(target: Point, opts: { ms?: number } = {}): Promise<void> {
    const from = this.pos
    const dx = target.x - from.x
    const dy = target.y - from.y
    const dist = Math.hypot(dx, dy)
    if (dist < 2) return
    const ms = (opts.ms ?? clamp(260 + dist * 0.62, 320, 1250)) * this.pace.scale
    // A control point off the straight line gives the arc a hand makes; the bend grows with distance but stays small.
    const bend = (this.rand() - 0.5) * 0.28 * dist
    const cx = from.x + dx / 2 - (dy / dist) * bend
    const cy = from.y + dy / 2 + (dx / dist) * bend
    const start = Date.now()
    for (;;) {
      const t = clamp((Date.now() - start) / ms, 0, 1)
      const e = easeInOutCubic(t)
      const x = (1 - e) * (1 - e) * from.x + 2 * (1 - e) * e * cx + e * e * target.x
      const y = (1 - e) * (1 - e) * from.y + 2 * (1 - e) * e * cy + e * e * target.y
      await this.page.mouse.move(x, y)
      if (t >= 1) break
      await sleep(9)
    }
    this.pos = target
  }

  private async boxOf(loc: Locator, timeout = 30_000): Promise<Box> {
    await loc.waitFor({ state: "visible", timeout })
    const box = await loc.boundingBox()
    if (!box) throw new Error(`element has no box: ${loc}`)
    return box
  }

  /** A point inside a box, near the middle, never on the very edge. */
  private aim(box: Box): Point {
    const jx = (this.rand() - 0.5) * 0.34 * box.width
    const jy = (this.rand() - 0.5) * 0.3 * box.height
    return { x: box.x + box.width / 2 + clamp(jx, -90, 90), y: box.y + box.height / 2 + clamp(jy, -10, 10) }
  }

  /** Wheel-scroll in small eased steps until the element sits comfortably inside the viewport. */
  async reveal(loc: Locator, opts: { bandTop?: number; bandBottom?: number } = {}): Promise<void> {
    const vp = this.page.viewportSize() ?? { width: 1920, height: 1080 }
    const top = opts.bandTop ?? 170
    const bottom = opts.bandBottom ?? vp.height - 150
    for (let attempt = 0; attempt < 8; attempt++) {
      const box = await this.boxOf(loc)
      const mid = box.y + box.height / 2
      if (box.y >= top && box.y + Math.min(box.height, 120) <= bottom && mid > top && mid < bottom) return
      const wanted = mid - (top + bottom) / 2
      // Scroll with the wheel parked in the padding just left of the element: that scrolls the pane that holds it
      // and never an iframe or a table that happens to sit under the pointer.
      const wheelAt: Point = { x: clamp(box.x - 6, 280, vp.width - 20), y: clamp(mid, 220, vp.height - 200) }
      if (Math.hypot(wheelAt.x - this.pos.x, wheelAt.y - this.pos.y) > 6) await this.glideTo(wheelAt)
      await this.wheel(wanted)
      await sleep(220 * this.pace.scale)
    }
  }

  /** Wheel by `dy` pixels with an eased profile, like a thumb on a trackpad. */
  async wheel(dy: number): Promise<void> {
    const ms = clamp(380 + Math.abs(dy) * 0.55, 450, 1500) * this.pace.scale
    const start = Date.now()
    let sent = 0
    for (;;) {
      const t = clamp((Date.now() - start) / ms, 0, 1)
      const want = Math.round(dy * easeInOutCubic(t))
      if (want !== sent) {
        await this.page.mouse.wheel(0, want - sent)
        sent = want
      }
      if (t >= 1) break
      await sleep(14)
    }
  }

  /** Move to an element and click it. Waits for it to be visible and enabled first. */
  async click(loc: Locator, opts: { timeout?: number } = {}): Promise<void> {
    const timeout = opts.timeout ?? 30_000
    await this.reveal(loc)
    const deadline = Date.now() + timeout
    while (!(await loc.isEnabled().catch(() => false))) {
      if (Date.now() > deadline) throw new Error(`not enabled in time: ${loc}`)
      await sleep(150)
    }
    let box = await this.boxOf(loc, timeout)
    await this.glideTo(this.aim(box))
    // Layout may have shifted while the pointer travelled (a list that loaded, a panel that animated in).
    const again = await loc.boundingBox()
    if (again && (Math.abs(again.x - box.x) > 6 || Math.abs(again.y - box.y) > 6)) {
      box = again
      await this.glideTo(this.aim(box), { ms: 260 })
    }
    await this.beatOf(170)
    await this.page.mouse.down()
    await this.beatOf(85)
    await this.page.mouse.up()
    await this.beatOf(260)
  }

  /** Move over an element without clicking, so the viewer's eye follows to it. */
  async hover(loc: Locator, opts: { ms?: number } = {}): Promise<void> {
    await this.reveal(loc)
    const box = await this.boxOf(loc)
    await this.glideTo(this.aim(box))
    await this.beatOf(opts.ms ?? 450)
  }

  /** Slow drift over an area, used while the app is busy so the cursor does not freeze on a static frame. */
  async idleDrift(area: Box): Promise<void> {
    const p = {
      x: area.x + area.width * (0.2 + this.rand() * 0.6),
      y: area.y + area.height * (0.2 + this.rand() * 0.6),
    }
    await this.glideTo(p, { ms: 900 + this.rand() * 700 })
  }

  /** Click into a field and type at a human speed: uneven gaps, longer after spaces and punctuation, the odd hesitation. */
  async type(loc: Locator, text: string, opts: { clear?: boolean } = {}): Promise<void> {
    await this.click(loc)
    if (opts.clear) {
      await this.page.keyboard.press("Control+A")
      await this.beatOf(120)
      await this.page.keyboard.press("Backspace")
      await this.beatOf(160)
    }
    for (const ch of text) {
      await this.page.keyboard.type(ch)
      let gap = this.pace.typeMs * (0.55 + this.rand() * 0.95)
      if (ch === " ") gap += 55
      else if (/[,.;:]/.test(ch)) gap += 140
      if (this.rand() < 0.045) gap += 220
      await sleep(gap * this.pace.scale)
    }
    await this.beatOf(260)
  }

  /** Press a key the way a person does, with a pause after. */
  async press(key: string): Promise<void> {
    await this.page.keyboard.press(key)
    await this.beatOf(220)
  }
}
