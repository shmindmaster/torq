/**
 * Render an explainer to PNG stills or a 30 fps MP4. Windowless, no audio, no captions.
 *
 * Playwright is required from PLAYWRIGHT_MODULE (or the default Media Studio tools folder).
 * ffmpeg must be on PATH for --format mp4. Run it in a sandbox, not on a workstation:
 * media/motion/e2b-render.sh does the install and the whole pack.
 *
 *   node media/motion/render.mjs --list
 *   node media/motion/render.mjs sto-chain --aspect both --format png --times 2,9,16,24 --out <dir>
 *   node media/motion/render.mjs --all --aspect both --format mp4 --fps 30 --jobs 3 --out <dir>
 *
 * Pages expose window.__seek(t), so a frame is a pure function of time: the renderer steps t by 1/fps and
 * takes a screenshot per step. Aspect 16x9 is 1920x1080 (?v=16x9); 9x16 is 1080x1920 (?v=9x16).
 * Each page also reports layout problems through window.__audit(), printed as AUDIT lines.
 */
import { createRequire } from "node:module";
import { pathToFileURL, fileURLToPath } from "node:url";
import path from "node:path";
import fs from "node:fs";
import { spawn, spawnSync } from "node:child_process";

const require = createRequire(import.meta.url);
const HERE = path.dirname(fileURLToPath(import.meta.url));
const PLAYWRIGHT = process.env.PLAYWRIGHT_MODULE
  || "D:/Media-Studio/2026-11-30_portfolio-workflow-films/tools/node_modules/playwright";

const ASPECTS = {
  "16x9": { width: 1920, height: 1080, v: "16x9" },
  "9x16": { width: 1080, height: 1920, v: "9x16" },
};

function die(msg) {
  console.error(msg);
  process.exit(1);
}

function explainers() {
  const out = [];
  for (const name of fs.readdirSync(HERE)) {
    if (!name.endsWith(".html") || name === "index.html") continue;
    const html = fs.readFileSync(path.join(HERE, name), "utf8");
    const id = /name="explainer-id" content="([^"]+)"/.exec(html);
    const dur = /name="explainer-duration" content="([^"]+)"/.exec(html);
    if (!id || !dur) continue;
    out.push({ file: name, id: id[1], duration: Number(dur[1]) });
  }
  out.sort((a, b) => a.id.localeCompare(b.id));
  return out;
}

function parseArgs(argv) {
  const opts = {
    ids: [], all: false, list: false, aspect: "16x9", format: "png", fps: 30, jobs: 2,
    times: null, out: process.env.EXPLAINER_OUT || path.join(process.cwd(), "explainer-renders"),
    crf: 17, query: "",
  };
  const rest = [];
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    const next = () => {
      if (i + 1 >= argv.length) die("Missing value after " + a);
      return argv[++i];
    };
    if (a === "--all") opts.all = true;
    else if (a === "--list") opts.list = true;
    else if (a === "--aspect") opts.aspect = next();
    else if (a === "--format") opts.format = next();
    else if (a === "--fps") opts.fps = Number(next());
    else if (a === "--jobs") opts.jobs = Number(next());
    else if (a === "--crf") opts.crf = Number(next());
    else if (a === "--times") opts.times = next();
    else if (a === "--query") opts.query = next();
    else if (a === "--out") opts.out = next();
    else if (a.startsWith("-")) die("Unknown option " + a);
    else rest.push(a);
  }
  opts.ids = rest;
  return opts;
}

function aspectsOf(flag) {
  if (flag === "both") return ["16x9", "9x16"];
  if (!ASPECTS[flag]) die("Aspect must be 16x9, 9x16, or both");
  return [flag];
}

function stillTimes(spec, opts) {
  const raw = (opts.times || "0,mid,end").split(",").map((s) => s.trim()).filter(Boolean);
  return raw.map((token) => {
    if (token === "mid") return spec.duration / 2;
    if (token === "end") return spec.duration;
    const n = Number(token);
    if (!Number.isFinite(n)) die("Bad time " + token);
    return Math.max(0, Math.min(spec.duration, n));
  });
}

async function open(browser, spec, aspect, opts) {
  const box = ASPECTS[aspect];
  const context = await browser.newContext({
    viewport: { width: box.width, height: box.height },
    deviceScaleFactor: 1,
    colorScheme: "light",
  });
  const page = await context.newPage();
  const url = pathToFileURL(path.join(HERE, spec.file)).href + "?t=0&v=" + box.v + "&loop=0" + opts.query;
  await page.goto(url, { waitUntil: "load" });
  await page.waitForSelector("html[data-ready='1']", { timeout: 15000 });
  await page.evaluate(async () => { await document.fonts.ready; });
  return { context, page };
}

async function audit(page, spec, aspect) {
  const issues = new Set();
  for (const t of [spec.duration, spec.duration * 0.5]) {
    await page.evaluate((x) => window.__seek(x), t);
    for (const i of await page.evaluate(() => window.__audit())) issues.add(i);
  }
  for (const i of issues) console.log("AUDIT " + spec.id + " " + aspect + " " + i);
}

async function renderStills(browser, spec, aspect, opts, written) {
  const { context, page } = await open(browser, spec, aspect, opts);
  for (const t of stillTimes(spec, opts)) {
    await page.evaluate((x) => window.__seek(x), t);
    const dest = path.join(opts.out, spec.id + "-" + aspect + "-t" + t.toFixed(2).replace(".", "p") + ".png");
    await page.screenshot({ path: dest, type: "png" });
    written.push(dest);
  }
  await audit(page, spec, aspect);
  await context.close();
}

async function renderVideo(browser, spec, aspect, opts, written) {
  const { context, page } = await open(browser, spec, aspect, opts);
  const mp4 = path.join(opts.out, spec.id + "-" + aspect + ".mp4");
  const frames = Math.round(spec.duration * opts.fps);
  const ff = spawn("ffmpeg", [
    "-y", "-loglevel", "error",
    "-f", "image2pipe", "-framerate", String(opts.fps), "-c:v", "mjpeg", "-i", "-",
    "-c:v", "libx264", "-preset", "medium", "-crf", String(opts.crf),
    "-pix_fmt", "yuv420p", "-r", String(opts.fps), "-movflags", "+faststart", "-an", mp4,
  ], { stdio: ["pipe", "inherit", "inherit"] });
  const done = new Promise((resolve, reject) => {
    ff.on("exit", (code) => (code === 0 ? resolve() : reject(new Error("ffmpeg exit " + code))));
    ff.on("error", reject);
  });
  ff.stdin.on("error", () => {});
  for (let i = 0; i < frames; i++) {
    await page.evaluate((x) => window.__seek(x), i / opts.fps);
    const buf = await page.screenshot({ type: "jpeg", quality: 95 });
    if (!ff.stdin.write(buf)) await new Promise((r) => ff.stdin.once("drain", r));
  }
  ff.stdin.end();
  await done;
  await audit(page, spec, aspect);
  await context.close();
  written.push(mp4);
  console.log("wrote " + mp4 + " (" + frames + " frames)");
}

async function main() {
  const opts = parseArgs(process.argv.slice(2));
  const catalog = explainers();
  if (opts.list || (opts.ids.length === 0 && !opts.all)) {
    for (const e of catalog) console.log(e.id + "\t" + e.duration + "s\t" + e.file);
    return;
  }
  const chosen = opts.all ? catalog : catalog.filter((e) => opts.ids.includes(e.id) || opts.ids.includes(e.file));
  if (chosen.length === 0) die("No explainer matched. Use --list.");
  if (!["png", "mp4"].includes(opts.format)) die("--format must be png or mp4");
  if (!(opts.fps > 0)) die("--fps must be a positive number");
  if (opts.format === "mp4" && spawnSync("ffmpeg", ["-version"]).status !== 0) die("ffmpeg is not on PATH.");

  const { chromium } = require(PLAYWRIGHT);
  fs.mkdirSync(opts.out, { recursive: true });
  const browser = await chromium.launch({ headless: true });
  const written = [];
  const queue = [];
  for (const aspect of aspectsOf(opts.aspect)) for (const spec of chosen) queue.push({ spec, aspect });
  const worker = async () => {
    for (let job = queue.shift(); job; job = queue.shift()) {
      if (opts.format === "png") await renderStills(browser, job.spec, job.aspect, opts, written);
      else await renderVideo(browser, job.spec, job.aspect, opts, written);
    }
  };
  try {
    await Promise.all(Array.from({ length: Math.max(1, opts.jobs) }, worker));
  } finally {
    await browser.close();
  }
  console.log("wrote " + written.length + " file(s) to " + opts.out);
}

main().catch((err) => {
  console.error(err && err.stack ? err.stack : String(err));
  process.exit(1);
});
