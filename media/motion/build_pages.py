"""Write the self-contained explainer pages. Run from anywhere: python media/motion/build_pages.py

Design tokens come from web/app/globals.css (shadcn Nova, Zinc base, Blue theme, small radius) and the
Geist / Geist Mono variable fonts in media/motion/fonts/. Every page is built for 1920x1080 and re-laid out
(not cropped) for 1080x1920. Animation is a pure function of time: window.__seek(t) paints one frame, so the
renderer can step 30 fps without any wall-clock dependence. No captions are drawn into the picture.
"""
from pathlib import Path

HERE = Path(__file__).resolve().parent

CSS = r"""
@font-face{font-family:"Geist";src:url("fonts/Geist-Variable.woff2") format("woff2");font-weight:100 900;font-display:block}
@font-face{font-family:"Geist Mono";src:url("fonts/GeistMono-Variable.woff2") format("woff2");font-weight:100 900;font-display:block}
:root{
  /* web/app/globals.css, light theme, verbatim */
  --background: oklch(1 0 0);
  --foreground: oklch(0.141 0.005 285.823);
  --card: oklch(1 0 0);
  --card-foreground: oklch(0.141 0.005 285.823);
  --primary: oklch(0.488 0.243 264.376);
  --primary-foreground: oklch(0.97 0.014 254.604);
  --secondary: oklch(0.967 0.001 286.375);
  --secondary-foreground: oklch(0.21 0.006 285.885);
  --muted: oklch(0.967 0.001 286.375);
  --muted-foreground: oklch(0.552 0.016 285.938);
  --accent: oklch(0.967 0.001 286.375);
  --destructive: oklch(0.577 0.245 27.325);
  --border: oklch(0.92 0.004 286.32);
  --ring: oklch(0.705 0.015 286.067);
  --chart-1: oklch(0.809 0.105 251.813);
  --chart-2: oklch(0.623 0.214 259.815);
  --chart-3: oklch(0.546 0.245 262.881);
  --radius: 0.45rem;
  --sidebar: oklch(0.985 0 0);
  /* status and system tones as used by web/components/shared (sky, indigo, emerald, amber) */
  --sap: oklch(0.443 0.11 240.79);
  --sap-bg: oklch(0.685 0.169 237.323 / 0.11);
  --sap-bd: oklch(0.685 0.169 237.323 / 0.38);
  --mx: oklch(0.457 0.24 277.023);
  --mx-bg: oklch(0.585 0.233 277.117 / 0.10);
  --mx-bd: oklch(0.585 0.233 277.117 / 0.25);
  --ok: oklch(0.508 0.118 165.612);
  --ok-bg: oklch(0.696 0.17 162.48 / 0.12);
  --ok-bd: oklch(0.696 0.17 162.48 / 0.4);
  --warn: oklch(0.555 0.163 48.4);
  --warn-bg: oklch(0.769 0.188 70.08 / 0.14);
  --warn-bd: oklch(0.769 0.188 70.08 / 0.5);
  --bad-bg: oklch(0.577 0.245 27.325 / 0.055);
  --bad-bd: oklch(0.577 0.245 27.325 / 0.4);
  --ink: oklch(0.21 0.006 285.885);
  --ink-2: oklch(0.274 0.006 286.033);
  --ink-muted: oklch(0.705 0.015 286.067);
  --r1: calc(var(--radius) * 0.8);
  --r2: calc(var(--radius) * 1.4);
  --r3: calc(var(--radius) * 1.8);
  --shadow: 0 1px 2px oklch(0 0 0 / 0.05), 0 18px 40px -18px oklch(0.21 0.02 270 / 0.22);
}
*{box-sizing:border-box}
html,body{margin:0;width:100%;height:100%;background:var(--sidebar);color:var(--foreground);overflow:hidden}
body{font-family:"Geist",ui-sans-serif,system-ui,sans-serif;font-size:28px;line-height:1.3;font-feature-settings:"tnum" 1,"ss01" 0;-webkit-font-smoothing:antialiased}
.bg{position:absolute;inset:0;background-image:radial-gradient(circle,oklch(0.86 0.01 286 / .9) 1.5px,transparent 1.6px);background-size:48px 48px;background-position:calc(var(--t,0) * -6px) calc(var(--t,0) * -3px);opacity:.55;mask-image:linear-gradient(180deg,transparent,#000 22%,#000 78%,transparent)}
.glow{position:absolute;right:-240px;top:-300px;width:980px;height:980px;border-radius:50%;background:radial-gradient(circle,oklch(0.623 0.214 259.815 / .13),transparent 62%)}
.stage{position:absolute;inset:0;padding:60px 96px 56px;display:flex;flex-direction:column;gap:26px}
html[data-layout="portrait"] .stage{padding:64px 64px 56px;gap:26px}
.hdr{display:flex;align-items:center;gap:18px;height:46px;flex:none}
.logo{width:42px;height:42px;border-radius:var(--r2);background:var(--primary);color:var(--primary-foreground);display:grid;place-items:center;font-weight:700;font-size:22px;letter-spacing:-.02em}
.brand{font-weight:650;font-size:26px;letter-spacing:-.01em}
.brand span{color:var(--muted-foreground);font-weight:500}
html[data-layout="portrait"] .brand span{display:none}
.pill{white-space:nowrap}
.sp{flex:1}
.pill{display:inline-flex;align-items:center;gap:10px;height:42px;padding:0 20px;border-radius:var(--r1);background:oklch(0.488 0.243 264.376 / .09);border:1.5px solid oklch(0.488 0.243 264.376 / .28);color:var(--primary);font-size:22px;font-weight:650;letter-spacing:.01em}
.kicker{font-size:22px;font-weight:650;letter-spacing:.14em;text-transform:uppercase;color:var(--primary)}
.title{margin:0;font-size:68px;line-height:1.04;letter-spacing:-.035em;font-weight:650}
html[data-layout="portrait"] .title{font-size:72px;line-height:1.05}
.lead{font-size:32px;line-height:1.3;color:var(--muted-foreground);margin:0;font-weight:450}
.label{font-size:22px;font-weight:650;letter-spacing:.1em;text-transform:uppercase;color:var(--muted-foreground)}
.muted{color:var(--muted-foreground)}
.mono,code{font-family:"Geist Mono",ui-monospace,Consolas,monospace;font-weight:600;letter-spacing:-.01em}
.head{display:flex;flex-direction:column;gap:12px;flex:none}
.main{flex:1;min-height:0;position:relative;display:grid;gap:28px}

/* badges and chips */
.sys{display:inline-flex;align-items:center;height:36px;padding:0 14px;border-radius:var(--r1);font-size:20px;font-weight:700;letter-spacing:.08em;border:1.5px solid;vertical-align:middle;white-space:nowrap}
.sys.sap{background:var(--sap-bg);border-color:var(--sap-bd);color:var(--sap)}
.sys.mx{background:var(--mx-bg);border-color:var(--mx-bd);color:var(--mx)}
.sys.agent{background:var(--ink);border-color:var(--ink);color:var(--primary-foreground)}
.chip{display:inline-flex;align-items:center;gap:10px;height:46px;padding:0 18px;border-radius:var(--r1);background:var(--secondary);border:1.5px solid var(--border);font-size:24px;font-weight:550;white-space:nowrap}
.chip.mono{font-size:24px}
.chip.blue{background:oklch(0.488 0.243 264.376 / .09);border-color:oklch(0.488 0.243 264.376 / .28);color:var(--primary)}
.chip.ok{background:var(--ok-bg);border-color:var(--ok-bd);color:var(--ok)}
.chip.warn{background:var(--warn-bg);border-color:var(--warn-bd);color:var(--warn)}
.chip.bad{background:var(--bad-bg);border-color:var(--bad-bd);color:var(--destructive)}
.chip.dark{background:var(--ink);border-color:var(--ink);color:var(--primary-foreground)}
.chips{display:flex;flex-wrap:wrap;gap:12px}

/* cards. --a is the eased "active" amount, --d the eased "done" amount (set by the engine) */
.card{background:var(--card);border:2px solid color-mix(in oklab,var(--border),var(--primary) calc(var(--a,0) * 100%));border-radius:var(--r2);box-shadow:var(--shadow),0 0 0 calc(var(--a,0) * 7px) oklch(0.488 0.243 264.376 / .12);padding:30px 34px;position:relative;min-width:0}
.card.ink{background:var(--ink);border-color:var(--ink-2);color:var(--primary-foreground)}
.card.ink .muted,.card.ink .label{color:var(--ink-muted)}
.card.tone-ok{border-color:color-mix(in oklab,var(--border),oklch(0.696 0.17 162.48) calc(var(--a,0) * 100%))}
.card.tone-warn{border-color:color-mix(in oklab,var(--border),oklch(0.769 0.188 70.08) calc(var(--a,0) * 100%));box-shadow:var(--shadow),0 0 0 calc(var(--a,0) * 7px) var(--warn-bg)}
.card.bad{background:linear-gradient(0deg,var(--bad-bg),var(--bad-bg)),var(--card);border-color:var(--bad-bd)}
.card.good{border-color:var(--ok-bd)}
.card.dim{opacity:calc(1 - var(--d,0) * .0)}
h2{margin:0;font-size:40px;line-height:1.1;letter-spacing:-.025em;font-weight:650}
h3{margin:0;font-size:32px;line-height:1.15;letter-spacing:-.02em;font-weight:650}
.body{font-size:28px;line-height:1.32}
.small{font-size:24px;line-height:1.32;color:var(--muted-foreground)}
.num-xl{font-family:"Geist Mono",ui-monospace,monospace;font-weight:600;font-size:132px;line-height:1;letter-spacing:-.05em;font-variant-numeric:tabular-nums}
.num-l{font-family:"Geist Mono",ui-monospace,monospace;font-weight:600;font-size:64px;line-height:1;letter-spacing:-.04em;font-variant-numeric:tabular-nums}
.docno{font-family:"Geist Mono",ui-monospace,monospace;font-weight:600;font-size:36px;letter-spacing:-.02em;font-variant-numeric:tabular-nums}
.row2{display:flex;align-items:center;gap:14px}
.rule{height:2px;background:var(--border);margin:18px 0}
.card.ink .rule{background:var(--ink-2)}
.dotb{width:14px;height:14px;border-radius:50%;background:var(--primary);flex:none}

/* flow: a track that fills with --p (0..1) and a packet riding the front */
.flow{position:relative;flex:none;background:var(--border);border-radius:99px;overflow:visible}
.flow.h{height:8px;width:100%}
.flow.v{width:8px;height:100%}
.flow .fill{position:absolute;inset:0;border-radius:99px;background:linear-gradient(90deg,var(--chart-1),var(--primary));transform-origin:0 0}
.flow.h .fill{transform:scaleX(var(--p,0))}
.flow.v .fill{transform:scaleY(var(--p,0));background:linear-gradient(180deg,var(--chart-1),var(--primary))}
.flow .dot{position:absolute;width:26px;height:26px;border-radius:50%;background:var(--primary);box-shadow:0 0 0 7px oklch(0.488 0.243 264.376 / .18);transform:translate(-50%,-50%);opacity:calc(min(var(--p,0)*40,1) * min((1 - var(--p,0))*40,1))}
.flow.h .dot{top:50%;left:calc(var(--p,0) * 100%)}
.flow.v .dot{left:50%;top:calc(var(--p,0) * 100%)}
.land-only{display:block}
.port-only{display:none}
html[data-layout="portrait"] .land-only{display:none}
html[data-layout="portrait"] .port-only{display:block}
.layer{position:absolute;inset:0}
"""

PAGE_CSS = {}

JS = r"""
(function () {
  const D = window.EXPLAINER.duration;
  const q = new URLSearchParams(location.search);
  const seekRaw = q.get("t");
  const seek = seekRaw === null || seekRaw === "" ? null : Number(seekRaw);
  function applyLayout() {
    const v = (q.get("v") || "").toLowerCase();
    const portrait = v === "9x16" || v === "portrait" || (v !== "16x9" && v !== "landscape" && innerHeight > innerWidth);
    document.documentElement.dataset.layout = portrait ? "portrait" : "landscape";
  }
  applyLayout();
  const t0 = performance.now();
  function clock(now) {
    if (seek !== null && Number.isFinite(seek)) return Math.max(0, Math.min(D, seek));
    const elapsed = (now - t0) / 1000;
    if (q.get("loop") === "0") return Math.min(D, elapsed);
    return elapsed % D;
  }
  const clamp = (x, a, b) => Math.max(a, Math.min(b, x));
  const outQuart = (x) => 1 - Math.pow(1 - clamp(x, 0, 1), 4);
  const outExpo = (x) => { x = clamp(x, 0, 1); return x === 1 ? 1 : 1 - Math.pow(2, -10 * x); };
  const inOut = (x) => { x = clamp(x, 0, 1); return x < 0.5 ? 4 * x * x * x : 1 - Math.pow(-2 * x + 2, 3) / 2; };
  const reveals = Array.from(document.querySelectorAll("[data-in]"));
  const actives = Array.from(document.querySelectorAll("[data-on]"));
  const counts = Array.from(document.querySelectorAll("[data-count]"));
  const flows = Array.from(document.querySelectorAll("[data-flow]"));
  const fmt = {
    int: (v) => String(Math.round(v)),
    usd: (v) => "$" + Math.round(v).toLocaleString("en-US"),
    neg: (v) => (Math.round(v) === 0 ? "0" : "−" + Math.round(v)),
    pos: (v) => (Math.round(v) === 0 ? "0" : "+" + Math.round(v)),
    usd2: (v) => "$" + v.toFixed(2),
    pad: (v) => String(Math.round(v)).padStart(2, "0"),
  };
  function paint(t) {
    document.documentElement.style.setProperty("--t", t.toFixed(3));
    reveals.forEach(function (el) {
      const a = +el.dataset.in;
      const d = el.dataset.d === undefined ? 0.8 : +el.dataset.d;
      const hasOut = el.dataset.out !== undefined;
      const b = hasOut ? +el.dataset.out : Infinity;
      const p = outQuart((t - a) / d);
      const x = hasOut ? outQuart((t - b) / 0.5) : 0;
      const o = p * (1 - x);
      const k = 1 - p;
      let tx = 0, ty = 0, s = 1, sx = 1;
      const from = el.dataset.from || "y";
      if (from === "y") ty = 34 * k - 14 * x;
      else if (from === "up") ty = -30 * k;
      else if (from === "x") tx = -64 * k;
      else if (from === "xr") tx = 64 * k;
      else if (from === "scale") s = 0.9 + 0.1 * p;
      else if (from === "grow") sx = p;
      el.style.opacity = o.toFixed(4);
      el.style.transform = "translate(" + tx.toFixed(2) + "px," + ty.toFixed(2) + "px) scale(" + (s * sx).toFixed(4) + "," + s.toFixed(4) + ")";
      el.style.visibility = o < 0.004 ? "hidden" : "visible";
    });
    actives.forEach(function (el) {
      const parts = el.dataset.on.split(",").map(Number);
      const a = inOut((t - parts[0]) / 0.45) * (1 - inOut((t - parts[1]) / 0.45));
      el.style.setProperty("--a", a.toFixed(4));
      el.style.setProperty("--d", inOut((t - parts[1]) / 0.45).toFixed(4));
    });
    counts.forEach(function (el) {
      const segs = el.dataset.count.split(";").map(function (s) { return s.split(",").map(Number); });
      let v = segs[0][0];
      segs.forEach(function (s) {
        if (t >= s[2]) v = s[0] + (s[1] - s[0]) * outExpo((t - s[2]) / s[3]);
      });
      el.textContent = (fmt[el.dataset.fmt || "int"])(v);
    });
    flows.forEach(function (el) {
      const parts = el.dataset.flow.split(",").map(Number);
      el.style.setProperty("--p", inOut((t - parts[0]) / (parts[1] - parts[0])).toFixed(4));
    });
    document.documentElement.dataset.t = t.toFixed(3);
    document.documentElement.dataset.ready = "1";
  }
  window.__seek = function (t) { paint(clamp(t, 0, D)); };
  window.__duration = D;
  window.__audit = function () {
    const issues = [];
    const W = innerWidth, H = innerHeight;
    document.querySelectorAll("body *").forEach(function (el) {
      const cs = getComputedStyle(el);
      if (cs.visibility === "hidden" || cs.display === "none" || +cs.opacity === 0) return;
      const r = el.getBoundingClientRect();
      if (r.width === 0 || r.height === 0) return;
      const label = (el.className && el.className.baseVal === undefined ? el.className : el.tagName) + "|" + (el.textContent || "").trim().slice(0, 28);
      const out = function (n) { const q = n.getBoundingClientRect(); return q.right > W + 2 || q.bottom > H + 2 || q.left < -2 || q.top < -2; };
      if (out(el) && !(el.parentElement && el.parentElement !== document.body && out(el.parentElement))) {
        if (!el.closest(".glow,.bg")) issues.push("outside:" + label.replace(/\s+/g, " "));
      }
      if (el.scrollHeight > el.clientHeight + 2 && /hidden|auto|scroll/.test(cs.overflowY) && el.clientHeight > 0) issues.push("clip-y:" + label);
      let own = "";
      el.childNodes.forEach(function (n) { if (n.nodeType === 3) own += n.nodeValue; });
      if (own.trim() && parseFloat(cs.fontSize) < 20) issues.push("small:" + cs.fontSize + ":" + own.trim().slice(0, 24));
      if (own.trim() && el.scrollWidth > el.clientWidth + 2 && el.clientWidth > 0 && cs.display !== "inline") issues.push("clip-x:" + label);
    });
    return issues;
  };
  addEventListener("resize", function () { applyLayout(); paint(clock(performance.now())); });
  function frame(now) {
    paint(clock(now));
    if (seek === null) requestAnimationFrame(frame);
  }
  document.fonts.ready.then(function () { requestAnimationFrame(frame); });
})();
"""


PILL = {"title-card": "Product film", "lower-third": "Name card", "end-card": "Result"}


def page(eid, title, duration, body, extra_css="", extra_js=""):
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="explainer-id" content="{eid}">
<meta name="explainer-duration" content="{duration}">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title}</title>
<style>
{CSS}
{extra_css}
</style>
</head>
<body>
<div class="bg"></div><div class="glow"></div>
<div class="stage">
{header(PILL.get(eid, title))}
{body}
</div>
<script>
window.EXPLAINER = {{duration: {duration}, id: {eid!r}}};
{extra_js}
{JS}
</script>
</body>
</html>
"""


def header(label):
    return f"""<div class="hdr">
  <div class="logo">M</div>
  <div class="brand">Torq <span>· Ostrander Specialty Chemicals</span></div>
  <div class="sp"></div>
  <span class="pill">{label}</span>
</div>"""


def A(i, frm="y", d=0.8, out=None):
    s = f' data-in="{i}" data-from="{frm}" data-d="{d}"'
    if out is not None:
        s += f' data-out="{out}"'
    return s


def sys(name):
    cls = {"SAP": "sap", "MAXIMO": "mx", "AGENT": "agent"}[name]
    return f'<span class="sys {cls}">{name}</span>'


def doc(system, number):
    return f'{sys(system)}<code class="docno">{number}</code>'


def count(spec, fmt="int", cls="num-l", init="0"):
    return f'<span class="{cls}" data-count="{spec}" data-fmt="{fmt}">{init}</span>'


PAGES = {}

# ---------------------------------------------------------------------------------------------- title card
PAGES["title-card.html"] = page(
    "title-card", "Title card", 12, extra_css=r"""
.t-main{grid-template-columns:1fr 760px;align-items:center;gap:64px}
html[data-layout="portrait"] .t-main{grid-template-columns:1fr;grid-template-rows:auto 1fr;align-items:start;gap:44px}
.t-hero{font-size:100px;line-height:.96;letter-spacing:-.05em;font-weight:650;margin:18px 0 26px}
html[data-layout="portrait"] .t-hero{font-size:132px}
.verbs{display:grid;grid-template-columns:1fr 1fr;gap:18px;margin-top:40px}
.verb{display:flex;gap:18px;align-items:flex-start;padding:22px 24px}
.verb .n{font-family:"Geist Mono",monospace;font-weight:600;font-size:24px;color:var(--primary);padding-top:6px}
.verb h3{font-size:34px}
.verb p{margin:6px 0 0;font-size:24px;line-height:1.3;color:var(--muted-foreground)}
.route{display:flex;flex-direction:column;gap:22px}
.plant{display:flex;flex-direction:column;gap:14px}
.plant .nm{font-size:40px;font-weight:650;letter-spacing:-.025em}
.plant .qty{display:flex;align-items:baseline;gap:16px}
.mid{display:flex;align-items:center;gap:22px;padding:0 8px}
.mid .flow{flex:1}
html[data-layout="portrait"] .mid{flex-direction:column;height:150px;padding:0}
html[data-layout="portrait"] .mid .flow{width:8px;height:100%}
""", body=f"""
<div class="main t-main">
  <div>
    <div class="kicker"{A(0.3)}>Ostrander Specialty Chemicals</div>
    <h1 class="t-hero"{A(0.9, "scale", 1.1)}>Torq</h1>
    <p class="lead"{A(2.0)}>Harmonize the parts. Move the stock. Prove the value.</p>
    <div class="verbs">
      <div class="card verb"{A(3.4, d=.9)}><div class="n">01</div><div><h3>Harmonize</h3><p>Five names for one bearing become one part.</p></div></div>
      <div class="card verb"{A(4.3, d=.9)}><div class="n">02</div><div><h3>Rebalance</h3><p>Move stock between plants before anyone buys.</p></div></div>
      <div class="card verb"{A(5.2, d=.9)}><div class="n">03</div><div><h3>Execute</h3><p>Post to SAP and Maximo behind an approval gate.</p></div></div>
      <div class="card verb"{A(6.1, d=.9)}><div class="n">04</div><div><h3>Prove</h3><p>Every decision and document number in the audit.</p></div></div>
    </div>
  </div>
  <div class="route">
    <div class="card plant"{A(5.6, "xr", 1.0)} data-on="7.4,13">
      <div class="label">Supplying plant</div>
      <div class="nm">Pasadena Works</div>
      <div class="row2"><span class="chip mono">1710 / 171B</span>{sys("SAP")}{sys("MAXIMO")}</div>
      <div class="qty">{count("0,4,8.2,1.4", "neg", "num-xl", "0")}<span class="small">units of SEAL-3300</span></div>
    </div>
    <div class="mid"{A(7.0, "y", .6)}>
      <span class="chip blue">SEAL-3300 · qty 4</span>
      <div class="flow h" data-flow="7.4,10.2"><div class="fill"></div><div class="dot"></div></div>
    </div>
    <div class="card plant"{A(6.2, "xr", 1.0)} data-on="9.6,13">
      <div class="label">Receiving plant</div>
      <div class="nm">Geismar Works</div>
      <div class="row2"><span class="chip mono">1720 / 172A</span>{sys("SAP")}{sys("MAXIMO")}</div>
      <div class="qty">{count("0,4,10.2,1.4", "pos", "num-xl", "0")}<span class="small">units of SEAL-3300</span></div>
    </div>
  </div>
</div>
""")

# ---------------------------------------------------------------------------------------------- lower third
PAGES["lower-third.html"] = page(
    "lower-third", "Name card", 12, extra_css=r"""
html,body{background:oklch(0.19 0.01 270)}
.bg{background-image:radial-gradient(circle,oklch(0.4 0.02 270 / .9) 1.5px,transparent 1.6px);opacity:.4}
.glow{background:radial-gradient(circle,oklch(0.623 0.214 259.815 / .28),transparent 62%)}
.brand{color:oklch(0.985 0 0)}.brand span{color:oklch(0.705 0.015 286.067)}
.pill{color:oklch(0.85 0.08 255);background:oklch(0.488 0.243 264.376 / .25);border-color:oklch(0.623 0.214 259.815 / .5)}
.plate{position:absolute;inset:0;background:linear-gradient(165deg,oklch(0.3 0.015 270),oklch(0.17 0.008 270) 70%)}
.lt-main{display:flex;flex-direction:column;justify-content:flex-end}
.lt{display:grid;grid-template-columns:18px auto 1fr auto;align-items:center;gap:0 40px;padding:0;overflow:hidden;width:100%;min-height:250px;box-shadow:0 30px 80px -20px oklch(0 0 0 / .55)}
html[data-layout="portrait"] .lt{grid-template-columns:18px 1fr;gap:0 30px;min-height:0}
.lt .bar{align-self:stretch;background:var(--primary)}
.avatar{width:168px;height:168px;border-radius:var(--r3);background:var(--ink);color:var(--primary-foreground);display:grid;place-items:center;font-size:72px;font-weight:650;letter-spacing:-.03em;flex:none;margin:36px 0}
.lt-name{font-size:76px;line-height:1.02;letter-spacing:-.04em;font-weight:650}
.lt-role{font-size:34px;color:var(--muted-foreground);margin-top:10px}
.lt .tags{display:flex;flex-direction:column;gap:12px;padding:36px 44px 36px 0;align-items:flex-end}
html[data-layout="portrait"] .lt .tags{grid-column:2;flex-direction:row;flex-wrap:wrap;align-items:center;padding:0 30px 34px 0}
html[data-layout="portrait"] .lt .avatar{margin:34px 0 10px}
html[data-layout="portrait"] .lt .nm{grid-column:2}
.lt-above{display:flex;flex-direction:column;gap:14px;margin-bottom:34px}
.lt-above .kicker{color:oklch(0.809 0.105 251.813)}
.lt-above .lead{color:oklch(0.97 0 0);font-size:44px;font-weight:600;letter-spacing:-.03em}
.rec{display:flex;align-items:center;gap:14px;font-size:24px;font-weight:650;letter-spacing:.1em;color:oklch(0.97 0 0);text-transform:uppercase}
.rec i{width:16px;height:16px;border-radius:50%;background:oklch(0.64 0.24 27)}
""", extra_js=r"""
const q0 = new URLSearchParams(location.search);
const nm = q0.get("name") || "Dana Whitfield";
document.getElementById("lt-name").textContent = nm;
document.getElementById("lt-role").textContent = q0.get("role") || "Maintenance Planner";
document.getElementById("lt-site").textContent = q0.get("site") || "Geismar Works · 1720";
document.getElementById("lt-av").textContent = nm.split(/\s+/).map(function (w) { return w[0]; }).slice(0, 2).join("").toUpperCase();
""", body=f"""
<div class="plate" style="z-index:-1"></div>
<div class="main lt-main">
  <div class="lt-above"{A(0.6)}>
    <div class="rec"><i></i>On camera</div>
    <div class="lead">Receiving SEAL-3300 at 1720 / 172A</div>
  </div>
  <div class="card lt"{A(1.0, "x", 1.1)} data-out="11.0">
    <div class="bar"></div>
    <div class="avatar" id="lt-av">DW</div>
    <div class="nm"><div class="lt-name" id="lt-name">Dana Whitfield</div><div class="lt-role" id="lt-role">Maintenance Planner</div></div>
    <div class="tags">
      <span class="chip blue" id="lt-site">Geismar Works · 1720</span>
      <span class="chip mono">sloc 172A</span>
      <span class="row2">{sys("SAP")}{sys("MAXIMO")}</span>
    </div>
  </div>
</div>
""")

# ---------------------------------------------------------------------------------------------- end card
PAGES["end-card.html"] = page(
    "end-card", "End card", 14, extra_css=r"""
.e-main{grid-template-columns:1fr 1fr;grid-template-rows:auto 1fr auto;gap:22px 26px}
html[data-layout="portrait"] .e-main{grid-template-columns:1fr;grid-template-rows:auto repeat(5,auto) auto;gap:20px}
.e-top{grid-column:1 / -1;display:flex;flex-direction:column;gap:16px}
.e-route{display:flex;align-items:center;gap:20px;flex-wrap:wrap}
.dcard{display:flex;flex-direction:column;justify-content:space-between;gap:14px;padding:26px 32px}
.dcard .top{display:flex;justify-content:space-between;align-items:center}
.dcard .nm{font-size:32px;font-weight:650;letter-spacing:-.02em}
.dcard .docno{font-size:60px;letter-spacing:-.04em}
.e-foot{grid-column:1 / -1;display:flex;align-items:center;gap:20px;flex-wrap:wrap}
.card.mxc{grid-column:1 / -1;display:flex;align-items:center;justify-content:space-between;gap:20px;padding:22px 32px}
html[data-layout="portrait"] .card.mxc{grid-column:auto}
""", body=f"""
<div class="main e-main">
  <div class="e-top">
    <div class="kicker"{A(0.3)}>Executed · reconciled · audited</div>
    <h1 class="title"{A(0.8, "scale", 1.0)}>The move is in both systems.</h1>
    <div class="e-route"{A(1.8)}>
      <span class="chip blue">SEAL-3300</span><span class="chip mono">Pasadena 1710 / 171B</span><span class="muted">→</span><span class="chip mono">Geismar 1720 / 172A</span><span class="chip dark">qty {count("0,4,2.2,1.0", "int", "mono", "0")}</span>
    </div>
  </div>
  <div class="card dcard"{A(2.8)}><div class="top"><div class="nm">Stock transport order</div>{sys("SAP")}</div><code class="docno">4500002221</code><div class="small">Purchase order type UB</div></div>
  <div class="card dcard"{A(3.8)}><div class="top"><div class="nm">Outbound delivery</div>{sys("SAP")}</div><code class="docno">0080006776</code><div class="small">Delivery type NL, shipping point 1710</div></div>
  <div class="card dcard"{A(4.8)}><div class="top"><div class="nm">Goods issue 641</div>{sys("SAP")}</div><code class="docno">4900009208</code><div class="small">Stock leaves 1710 / 171B</div></div>
  <div class="card dcard"{A(5.8)}><div class="top"><div class="nm">Goods receipt 101</div>{sys("SAP")}</div><code class="docno">5000003063</code><div class="small">Stock lands in 1720 / 172A</div></div>
  <div class="card mxc"{A(6.9)}><div class="row2">{sys("MAXIMO")}<span class="nm" style="font-size:32px;font-weight:650">INVUSE TRANSFER, status complete</span></div><code class="docno">1084</code></div>
  <div class="e-foot"{A(8.0, "y", .8)}><span class="chip">Audit line is append-only</span><span class="chip">Sample documents from the 2 Dec 2026 lab run</span><span class="chip">Ostrander Specialty Chemicals is fictional</span></div>
</div>
""")

# ---------------------------------------------------------------------------------------------- system map
PAGES["system-map.html"] = page(
    "system-map", "System map", 24, extra_css=r"""
.cards{position:absolute;inset:0;display:grid;grid-template-columns:1fr 130px 1fr 130px 1fr;grid-template-rows:1fr}
html[data-layout="portrait"] .cards{grid-template-columns:1fr;grid-template-rows:auto 46px auto 46px auto;align-content:start}
.sc{display:flex;flex-direction:column;gap:12px;padding:30px 32px}
.sc .eyebrow{font-size:22px;font-weight:700;letter-spacing:.12em;text-transform:uppercase}
.sc ul{list-style:none;margin:6px 0 0;padding:0;display:flex;flex-direction:column;flex:1}
.sc li{padding:17px 0;border-top:1.5px solid var(--border);flex:1;display:flex;flex-direction:column;justify-content:center}
.sc.ink li{border-top-color:var(--ink-2)}
.sc li b{display:block;font-size:32px;font-weight:650;letter-spacing:-.015em}
.sc li span{display:block;font-size:26px;line-height:1.3;color:var(--muted-foreground);margin-top:4px}
.sc li span.mono{font-size:23px;letter-spacing:-.03em}
.sc.ink li span{color:var(--ink-muted)}
.sc .top{display:flex;justify-content:space-between;align-items:center;gap:12px}
.sc h2{font-size:48px}
.gate{margin-top:auto;display:flex;align-items:center;gap:12px;padding:16px 20px;border-radius:var(--r2);background:oklch(0.488 0.243 264.376 / .22);border:1.5px solid oklch(0.623 0.214 259.815 / .6);color:oklch(0.92 0.04 255);font-size:26px;font-weight:600;line-height:1.25}
.lane{display:flex;align-items:center;justify-content:center;padding:0 16px}
.lane .flow{width:100%}
html[data-layout="portrait"] .lane{padding:4px 0}
html[data-layout="portrait"] .lane .flow{width:8px;height:100%}
html[data-layout="portrait"] .sc{padding:22px 28px;gap:6px}
html[data-layout="portrait"] .sc h2{font-size:38px}
html[data-layout="portrait"] .sc li{padding:12px 0;flex:none}
html[data-layout="portrait"] .sc li b{font-size:30px}
html[data-layout="portrait"] .sc li span{font-size:26px;margin-top:0}
html[data-layout="portrait"] .gate{margin-top:10px;padding:12px 16px;font-size:24px}
.audit{position:absolute;inset:0;background:var(--ink);border-radius:var(--r2);padding:34px 40px;color:#e8ecf7;box-shadow:var(--shadow);display:flex;flex-direction:column;gap:18px}
.audit .h{display:flex;align-items:center;gap:16px;flex-wrap:wrap}
.audit .h .label{color:oklch(0.809 0.105 251.813)}
.log{flex:1;min-height:0;display:grid;grid-template-columns:210px 1fr auto;gap:30px;align-items:center;padding:0 30px;border-radius:var(--r2);background:var(--ink-2);border:1.5px solid oklch(0.35 0.01 286)}
.log .k{font-family:"Geist Mono",monospace;font-size:24px;font-weight:600;color:var(--ink-muted);text-transform:uppercase;letter-spacing:.06em}
.log .ev{font-family:"Geist Mono",monospace;font-weight:600;font-size:32px;letter-spacing:-.02em}
.log .ds{font-size:28px;color:var(--ink-muted);margin-top:4px}
.log .dc{display:flex;align-items:center;gap:14px}
.log .docno{color:#e8ecf7;font-size:40px}
.afoot{font-size:28px;color:var(--ink-muted)}
.audit .sys.sap{background:oklch(0.685 0.169 237.323 / .22);border-color:oklch(0.685 0.169 237.323 / .6);color:oklch(0.85 0.09 235)}
.audit .sys.mx{background:oklch(0.585 0.233 277.117 / .22);border-color:oklch(0.585 0.233 277.117 / .6);color:oklch(0.83 0.1 277)}
.audit .sys.agent{background:oklch(0.95 0 0);border-color:oklch(0.95 0 0);color:var(--ink)}
html[data-layout="portrait"] .audit{padding:28px 28px}
html[data-layout="portrait"] .log{grid-template-columns:1fr;gap:10px;padding:22px 26px;align-content:center}
""", body=f"""
<div class="head">
  <div class="kicker"{A(0.2)}>System map</div>
  <h1 class="title"{A(0.5)}>One agent between two systems of record.</h1>
</div>
<div class="main">
  <div class="cards" data-in="0" data-d="0.01" data-from="none" data-out="12.2">
  <article class="card sc"{A(1.4, "x", 1.0)} data-on="2.0,9">
    <div class="top"><span class="eyebrow" style="color:var(--sap)">Financial stock</span>{sys("SAP")}</div>
    <h2>SAP S/4HANA</h2>
    <ul>
      <li><b>OData</b><span>API_MATERIAL_DOCUMENT_SRV: stock, 311 and 309 on the mock</span></li>
      <li><b>SOAP RFC</b><span class="mono">/sap/bc/soap/rfc</span></li>
      <li><b>BAPIs</b><span>PO UB, delivery, 641, 101, 309, PR, inside Z_ST_* wrappers</span></li>
    </ul>
  </article>
  <div class="lane"><div class="flow h" data-flow="4.6,6.6"><div class="fill"></div><div class="dot"></div></div></div>
  <article class="card sc ink"{A(3.0, "scale", 1.0)} data-on="5.0,12">
    <div class="top"><span class="eyebrow" style="color:oklch(0.809 0.105 251.813)">In the middle</span>{sys("AGENT")}</div>
    <h2>Torq</h2>
    <ul>
      <li><b>Rules own the write</b><span>Math, scoring, policy, every posting</span></li>
      <li><b>Idempotency</b><span>XBLNR / ReferenceDocument before a retry</span></li>
      <li><b>Compensation</b><span>Reverse in opposite order if a later leg fails</span></li>
    </ul>
    <div class="gate">Approval gate. No write leaves the agent without a decision. Dry run is the default.</div>
  </article>
  <div class="lane"><div class="flow h" data-flow="6.6,8.6"><div class="fill"></div><div class="dot"></div></div></div>
  <article class="card sc"{A(4.4, "xr", 1.0)} data-on="7.0,12">
    <div class="top"><span class="eyebrow" style="color:var(--mx)">Maintenance</span>{sys("MAXIMO")}</div>
    <h2>IBM Maximo</h2>
    <ul>
      <li><b>REST</b><span class="mono">/maximo/api/os/mxapiinvuse</span></li>
      <li><b>TRANSFER</b><span>POST creates ENTERED, then status COMPLETE</span></li>
      <li><b>apikey header</b><span>Never the query string. Never the audit log.</span></li>
    </ul>
  </article>
  </div>
  <div class="audit"{A(12.8, "y", 1.0)}>
    <div class="h"><span class="label">Audit store</span><span class="mono" style="color:var(--ink-muted);font-size:26px">runtime/audit.jsonl</span><span class="sp"></span><span class="chip dark" style="border-color:oklch(0.35 0.01 286)">append-only</span></div>
    <div class="log"{A(14.0, "y", .8)}><span class="k">decision</span><div><div class="ev">approve</div><div class="ds">Marcus Bell · SEAL-3300 · criticality A</div></div><span class="dc">{sys("AGENT")}</span></div>
    <div class="log"{A(16.6, "y", .8)}><span class="k">step</span><div><div class="ev">SAP_PO_CREATE</div><div class="ds">Stock transport order</div></div><span class="dc">{sys("SAP")}<code class="docno">4500002221</code></span></div>
    <div class="log"{A(19.2, "y", .8)}><span class="k">step</span><div><div class="ev">MX_INVUSE_COMPLETE</div><div class="ds">INVUSE transfer complete</div></div><span class="dc">{sys("MAXIMO")}<code class="docno">1084</code></span></div>
    <div class="afoot"{A(21.4, "y", .8)}>Every decision and every document number lands here. Nothing is edited after the fact.</div>
  </div>
</div>
""")

# ---------------------------------------------------------------------------------------------- STO chain
PAGES["sto-chain.html"] = page(
    "sto-chain", "STO document chain", 26, extra_css=r"""
.s-main{grid-template-columns:560px 1fr;gap:44px}
html[data-layout="portrait"] .s-main{grid-template-columns:1fr;grid-template-rows:auto 1fr;gap:28px}
.plants{display:grid;grid-template-rows:1fr auto 1fr;gap:0;min-height:0}
html[data-layout="portrait"] .plants{grid-template-columns:1fr 1fr;grid-template-rows:auto auto;grid-template-areas:"p g" "m m";gap:22px 22px}
.plants>.p{grid-area:p}.plants>.g{grid-area:g}.plants>.pm{grid-area:m}
.pc{display:flex;flex-direction:column;gap:12px;padding:26px 30px;min-height:0}
.pc .nm{font-size:38px;font-weight:650;letter-spacing:-.025em}
.pc .big{display:flex;align-items:baseline;gap:14px;margin-top:auto}
.pc .big .num-xl{font-size:116px}
html[data-layout="portrait"] .pc{padding:24px 24px}
html[data-layout="portrait"] .pc .nm{font-size:34px}
html[data-layout="portrait"] .pc .big .num-xl{font-size:104px}
html[data-layout="portrait"] .pc .row2{gap:8px}
html[data-layout="portrait"] .pc .chip.mono{padding:0 12px;font-size:22px}
html[data-layout="portrait"] .pc .sys{padding:0 10px}
.pm{display:flex;flex-direction:column;align-items:center;justify-content:center;gap:10px;padding:14px 0;min-height:130px}
.pm .flow{height:56px}
html[data-layout="portrait"] .pm{flex-direction:row;padding:6px 6px;min-height:0;gap:22px}
html[data-layout="portrait"] .pm .flow.h2{flex:1}
html[data-layout="portrait"] .pm .flow.v{display:none}
html[data-layout="portrait"] .pm .flow.h2{display:block}
.pm .flow.h2{display:none;height:8px}
.transit{display:flex;gap:10px;align-items:center}
.stack{position:relative;min-height:0}
.chain{list-style:none;margin:0;padding:0;display:flex;flex-direction:column;gap:12px;height:100%}
.rw{flex:1;display:grid;grid-template-columns:70px 1fr auto;gap:26px;align-items:center;padding:0 32px 0 26px;min-height:0}
.rw .nn{width:62px;height:62px;border-radius:50%;display:grid;place-items:center;font-family:"Geist Mono",monospace;font-weight:600;font-size:28px;border:2px solid color-mix(in oklab,var(--border),var(--primary) calc((var(--a,0) + var(--d,0)) * 100%));background:color-mix(in oklab,var(--card),var(--primary) calc((var(--a,0) + var(--d,0)) * 100%));color:color-mix(in oklab,var(--muted-foreground),var(--primary-foreground) calc((var(--a,0) + var(--d,0)) * 100%))}
.rw .rt{min-width:0}
.rw .rn{font-size:32px;font-weight:650;letter-spacing:-.02em;line-height:1.1}
.rw .rs{font-size:24px;line-height:1.28;color:var(--muted-foreground);margin-top:5px}
.rw .rd{display:flex;align-items:center;gap:14px;justify-content:flex-end}
.rw .docno{font-size:36px}
html[data-layout="portrait"] .rw{grid-template-columns:62px 1fr;grid-template-rows:auto auto;row-gap:10px;padding:18px 26px}
html[data-layout="portrait"] .rw .rd{grid-column:2;justify-content:flex-start}
.unwind{position:absolute;inset:0;display:flex;flex-direction:column;gap:14px}
.uw{display:flex;flex-direction:column;justify-content:center;gap:10px;padding:26px 32px;flex:1}
.uw .row2{flex-wrap:wrap}
.uwtag{display:flex;align-items:center;gap:14px}
""", body=f"""
<div class="head">
  <div class="kicker"{A(0.2)}>Two-step stock transport · SEAL-3300 · qty 4</div>
  <h1 class="title"{A(0.5)}>Pasadena 1710/171B → Geismar 1720/172A</h1>
</div>
<div class="main s-main">
  <div class="plants">
    <div class="card pc p"{A(0.9, "x", 1.0)}>
      <div class="label">Supplying plant</div>
      <div class="nm">Pasadena Works</div>
      <div class="row2" style="flex-wrap:wrap"><span class="chip mono">1710 / 171B</span>{sys("SAP")}{sys("MAXIMO")}</div>
      <div class="big">{count("0,4,10.8,1.2;4,0,20.8,1.2", "neg", "num-xl", "0")}<span class="small">on 171B</span></div>
    </div>
    <div class="pm"{A(1.5)}>
      <div class="flow v" data-flow="2.0,22"><div class="fill"></div><div class="dot"></div></div>
      <div class="flow h h2" data-flow="2.0,22"><div class="fill"></div><div class="dot"></div></div>
      <div class="transit"><span class="chip warn">In transit</span>{count("0,4,10.8,1.2;4,0,15.8,1.2;0,4,19.8,1.0;4,0,22.4,1.0", "int", "num-l", "0")}</div>
    </div>
    <div class="card pc g"{A(1.2, "x", 1.0)}>
      <div class="label">Receiving plant</div>
      <div class="nm">Geismar Works</div>
      <div class="row2" style="flex-wrap:wrap"><span class="chip mono">1720 / 172A</span>{sys("SAP")}{sys("MAXIMO")}</div>
      <div class="big">{count("0,4,15.8,1.2;4,0,21.8,1.2", "pos", "num-xl", "0")}<span class="small">on 172A</span></div>
    </div>
  </div>
  <div class="stack">
    <ol class="chain" data-in="0" data-d="0.01" data-from="none" data-out="18.2">
      <li class="card rw"{A(1.6, "xr", .9)} data-on="2.0,5.2"><div class="nn">1</div><div class="rt"><div class="rn">Purchase order · type UB</div><div class="rs">BAPI_PO_CREATE1 through Z_ST_PO_CREATE. Supplying plant 1710, receiving plant 1720.</div></div><div class="rd">{doc("SAP", "4500002221")}</div></li>
      <li class="card rw"{A(2.2, "xr", .9)} data-on="5.2,8.8"><div class="nn">2</div><div class="rt"><div class="rn">Outbound delivery · type NL</div><div class="rs">BAPI_OUTB_DELIVERY_CREATE_STO through Z_ST_DLV_STO. Shipping point 1710.</div></div><div class="rd">{doc("SAP", "0080006776")}</div></li>
      <li class="card rw"{A(2.8, "xr", .9)} data-on="8.8,12.6"><div class="nn">3</div><div class="rt"><div class="rn">Goods issue · 641</div><div class="rs">Z_ST_DLV_PGI calls WS_DELIVERY_UPDATE_2 locally. Stock leaves 171B.</div></div><div class="rd">{doc("SAP", "4900009208")}</div></li>
      <li class="card rw"{A(3.4, "xr", .9)} data-on="12.6,15.6" data-tone="warn"><div class="nn">4</div><div class="rt"><div class="rn">In transit · at 1720</div><div class="rs">Unrestricted stock is unchanged at Geismar until the receipt. Four units sit in transit.</div></div><div class="rd">{sys("AGENT")}<code class="docno">MB5T</code></div></li>
      <li class="card rw"{A(4.0, "xr", .9)} data-on="15.6,18.2"><div class="nn">5</div><div class="rt"><div class="rn">Goods receipt · 101</div><div class="rs">BAPI_GOODSMVT_CREATE, GM_CODE 01, movement indicator B, against the STO.</div></div><div class="rd">{doc("SAP", "5000003063")}</div></li>
    </ol>
    <div class="unwind"{A(18.8, "y", .9)}>
      <div class="uwtag"><span class="chip warn">If a later leg fails</span><span class="lead" style="font-size:30px">Reversals run in the opposite order.</span></div>
      <div class="card uw tone-warn"{A(19.4, "xr", .9)} data-on="19.8,22.2"><div class="row2">{sys("SAP")}<h3>102 · cancels the 101</h3></div><div class="row2"><code class="docno">5000003061</code><span class="small">Stock leaves 172A again</span></div></div>
      <div class="card uw tone-warn"{A(20.2, "xr", .9)} data-on="22.2,26"><div class="row2">{sys("SAP")}<h3>642 · reverses the goods issue</h3></div><div class="small">WS_REVERSE_GOODS_ISSUE on the delivery, not a document cancel. Stock returns to 171B.</div></div>
    </div>
  </div>
</div>
""")

# ---------------------------------------------------------------------------------------------- funnel
PAGES["harmonize-funnel.html"] = page(
    "harmonize-funnel", "Harmonization funnel", 24, extra_css=r"""
.h-main{grid-template-columns:600px 1fr;gap:40px}
html[data-layout="portrait"] .h-main{grid-template-columns:1fr;grid-template-rows:auto 1fr;gap:26px}
.names{display:flex;flex-direction:column;gap:12px;min-height:0}
.nr{display:flex;align-items:center;justify-content:space-between;gap:14px;padding:0 26px;flex:1;min-height:0}
.nr .nm{font-size:30px;font-weight:600;letter-spacing:-.02em;font-family:"Geist Mono",monospace}
.nr .tag{font-size:22px;color:var(--muted-foreground);font-family:"Geist Mono",monospace;font-weight:600}
html[data-layout="portrait"] .nr{padding:16px 26px;flex:none}
.steps{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-bottom:20px}
.st{display:flex;align-items:center;gap:12px;padding:0 18px;height:70px;border-radius:var(--r2);border:2px solid color-mix(in oklab,var(--border),var(--primary) calc((var(--a,0) + var(--d,0)) * 100%));background:color-mix(in oklab,var(--card),var(--primary) calc(var(--a,0) * 100%));color:color-mix(in oklab,var(--muted-foreground),var(--primary-foreground) calc(var(--a,0) * 100%));font-size:26px;font-weight:650;white-space:nowrap}
.st i{font-style:normal;font-family:"Geist Mono",monospace;font-size:22px;opacity:.8}
html[data-layout="portrait"] .steps{grid-template-columns:repeat(2,1fr)}
.right{display:flex;flex-direction:column;min-height:0}
.panes{position:relative;flex:1;min-height:0}
.pane{position:absolute;inset:0;display:flex;flex-direction:column}
.pane .card{flex:1;display:flex;flex-direction:column;justify-content:center;gap:26px;padding:36px 42px}
.map{display:grid;grid-template-columns:1fr auto 1fr;gap:20px 26px;align-items:center}
.map .chip{height:76px;font-size:32px;justify-content:center;font-family:"Geist Mono",monospace;font-weight:600}
.map .arrow{color:var(--primary);font-size:44px;font-weight:600}
.eq{display:flex;flex-direction:column;gap:12px}
.eq .chip{height:92px;font-size:40px;font-family:"Geist Mono",monospace;font-weight:600;justify-content:center}
.eq .sign{text-align:center;font-size:56px;color:var(--primary);font-weight:600;line-height:1}
.attr{display:grid;grid-template-columns:1fr 1fr;gap:20px}
.attr .a{padding:30px 34px;border-radius:var(--r2);background:var(--secondary);border:1.5px solid var(--border);min-height:170px;display:flex;flex-direction:column;justify-content:center;gap:8px}
.attr .a b{font-size:44px;letter-spacing:-.03em;font-weight:650;line-height:1.1}
.counter{display:flex;align-items:center;gap:34px}
.counter .num-xl{font-size:200px}
.counter .arr{font-size:80px;color:var(--primary)}
.counter h2{font-size:56px}
html[data-layout="portrait"] .pane .card{gap:40px;padding:36px 36px}
html[data-layout="portrait"] .map .chip{height:84px;font-size:32px}
html[data-layout="portrait"] .eq .chip{height:100px;font-size:40px}
html[data-layout="portrait"] .attr .a{min-height:200px}
html[data-layout="portrait"] .counter .num-xl{font-size:210px}
html[data-layout="portrait"] .counter{gap:24px}
html[data-layout="portrait"] .counter h2{font-size:48px}
""", body=f"""
<div class="head">
  <div class="kicker"{A(0.2)}>Harmonize · five names, one part</div>
  <h1 class="title"{A(0.5)}>One bearing, five ways in the master.</h1>
</div>
<div class="main h-main">
  <div class="names">
    <div class="card nr"{A(1.0, "x", .8)} data-on="4.6,8.0"><span class="nm">SKF 6205-2RSH</span><span class="tag">#1</span></div>
    <div class="card nr"{A(1.4, "x", .8)} data-on="4.8,8.0"><span class="nm">SKF USA 6205 2RS</span><span class="tag">#2</span></div>
    <div class="card nr"{A(1.8, "x", .8)} data-on="5.0,8.0"><span class="nm">FAG 6205-2RSR</span><span class="tag">#3</span></div>
    <div class="card nr"{A(2.2, "x", .8)} data-on="5.2,8.0"><span class="nm">NSK 6205DDU</span><span class="tag">#4</span></div>
    <div class="card nr"{A(2.6, "x", .8)} data-on="5.4,8.0"><span class="nm">BEARING 25×52×15 2RS</span><span class="tag">#5</span></div>
  </div>
  <div class="right">
    <div class="steps"{A(3.0)}>
      <div class="st" data-on="4.2,8.2"><i>01</i>Normalize</div>
      <div class="st" data-on="8.2,12.2"><i>02</i>Interchange</div>
      <div class="st" data-on="12.2,16.2"><i>03</i>Fingerprint</div>
      <div class="st" data-on="16.2,24"><i>04</i>Cluster</div>
    </div>
    <div class="panes">
      <div class="pane"{A(4.2, "y", .8, 8.2)}>
        <div class="card"><div class="label">Manufacturer aliases and part-number punctuation</div>
          <div class="map"><span class="chip">SKF USA 6205 2RS</span><span class="arrow">→</span><span class="chip blue">SKF · 6205-2RS</span>
          <span class="chip">SKF 6205-2RSH</span><span class="arrow">→</span><span class="chip blue">SKF · 6205-2RS</span>
          <span class="chip">FAG 6205-2RSR</span><span class="arrow">→</span><span class="chip blue">FAG · 6205-2RSR</span>
          <span class="chip">NSK 6205DDU</span><span class="arrow">→</span><span class="chip blue">NSK · 6205DDU</span></div>
          <p class="body muted" style="margin:0">Aliases such as SKF USA fold into SKF. The fifth name has no manufacturer, so it waits for the fingerprint.</p></div>
      </div>
      <div class="pane"{A(8.4, "y", .8, 12.2)}>
        <div class="card"><div class="label">config/interchange.json · a customer table, not a model</div>
          <div class="eq"><span class="chip">SKF 6205-2RSH</span><span class="sign">=</span><span class="chip">FAG 6205-2RSR</span><span class="sign">=</span><span class="chip">NSK 6205DDU</span></div>
          <p class="body muted" style="margin:0">Fuzzy text alone never merges. A listed interchange does.</p></div>
      </div>
      <div class="pane"{A(12.4, "y", .8, 16.2)}>
        <div class="card"><div class="label">Attribute fingerprint · the rule that fired is stored</div>
          <div class="attr"><div class="a"><span class="label">Type</span><b>Bearing</b></div><div class="a"><span class="label">Style</span><b>Deep groove</b></div><div class="a"><span class="label">Size</span><b>25×52×15 mm</b></div><div class="a"><span class="label">Seals</span><b>Sealed both sides</b></div></div></div>
      </div>
      <div class="pane"{A(16.4, "y", .8)}>
        <div class="card"><div class="label">One cluster · then movement 309, same plant and storage location</div>
          <div class="counter">{count("5,1,17.2,1.6", "int", "num-xl", "5")}<span class="arr">→</span><div><h2>Survivor BRG-6205</h2><p class="body muted" style="margin:8px 0 0">Duplicate stock moves onto the survivor.</p></div></div>
          <div class="rule" style="margin:0"></div>
          <div class="row2" style="flex-wrap:wrap">{doc("SAP", "4900009310")}<span class="chip">Movement 309</span><span class="chip warn">Reversal is 310</span></div></div>
      </div>
    </div>
  </div>
</div>
""")

# ---------------------------------------------------------------------------------------------- same LUW
PAGES["same-luw.html"] = page(
    "same-luw", "Same-LUW wrappers", 22, extra_css=r"""
.l-main{grid-template-columns:1fr 1fr;grid-template-rows:1fr auto;gap:30px}
html[data-layout="portrait"] .l-main{grid-template-columns:1fr;grid-template-rows:auto auto auto;gap:20px;align-content:start}
.col{display:flex;flex-direction:column;gap:14px;padding:30px 38px}
.col h2{margin-top:2px;font-size:48px}
.call{display:flex;align-items:center;gap:16px;padding:20px 26px;border-radius:var(--r2);background:var(--secondary);border:1.5px solid var(--border);font-family:"Geist Mono",monospace;font-weight:600;font-size:30px;letter-spacing:-.02em}
.call .s{font-family:"Geist",sans-serif;font-size:22px;font-weight:650;letter-spacing:.08em;color:var(--muted-foreground);margin-left:auto;text-transform:uppercase}
.sess{display:flex;align-items:center;gap:14px;color:var(--destructive);font-size:26px;font-weight:600;padding:8px 0}
.sess::before,.sess::after{content:"";flex:1;border-top:2.5px dashed var(--bad-bd)}
.res{margin-top:auto;padding:22px 28px;border-radius:var(--r2);font-size:34px;font-weight:600;line-height:1.3}
.res.bad{background:var(--bad-bg);border:1.5px solid var(--bad-bd);color:var(--destructive)}
.res.good{background:var(--ok-bg);border:1.5px solid var(--ok-bd);color:var(--ok)}
.lu{border:2.5px solid var(--primary);border-radius:var(--r2);padding:14px;display:flex;flex-direction:column;gap:12px;background:oklch(0.488 0.243 264.376 / .04)}
.lu .tag{font-size:22px;font-weight:700;letter-spacing:.1em;color:var(--primary);text-transform:uppercase;padding:2px 6px}
.call.step{font-size:30px;padding:20px 26px}
.wr{grid-column:1 / -1;display:flex;align-items:center;gap:12px;flex-wrap:wrap;padding:18px 30px}
.wr .chip{height:46px;font-family:"Geist Mono",monospace;font-weight:600;font-size:24px}
html[data-layout="portrait"] .wr{grid-column:auto;padding:20px 26px;gap:12px}
html[data-layout="portrait"] .col{padding:26px 30px;gap:14px}
html[data-layout="portrait"] .col h2{font-size:42px}
html[data-layout="portrait"] .call,html[data-layout="portrait"] .call.step{padding:16px 22px;font-size:28px}
html[data-layout="portrait"] .res{padding:18px 24px;font-size:30px}
html[data-layout="portrait"] .wr .chip{height:46px;font-size:22px}
html[data-layout="portrait"] .lu{gap:10px;padding:12px}
""", body=f"""
<div class="head">
  <div class="kicker"{A(0.2)}>/sap/bc/soap/rfc is stateless</div>
  <h1 class="title"{A(0.5)}>A BAPI and its COMMIT share one call.</h1>
</div>
<div class="main l-main">
  <article class="card col bad"{A(1.4, "x", 1.0)} data-on="1.6,9.6">
    <div class="label">Two HTTP calls</div>
    <h2>Nothing is saved</h2>
    <div class="call"{A(2.6, "y", .7)}>POST BAPI_PO_CREATE1<span class="s">Session A</span></div>
    <div class="sess"{A(4.0, "y", .6)}>no sap-contextid</div>
    <div class="call"{A(5.0, "y", .7)}>POST BAPI_TRANSACTION_COMMIT<span class="s">Session B</span></div>
    <div class="res bad"{A(7.0, "y", .8)}>EKKO has no row. The PO number was never committed.</div>
  </article>
  <article class="card col good"{A(9.2, "xr", 1.0)} data-on="9.6,22">
    <div class="label">One SOAP call</div>
    <h2>Z_ST_PO_CREATE</h2>
    <div class="lu">
      <div class="tag">One request · one LUW</div>
      <div class="call step"{A(10.6, "y", .7)}>1 · CALL BAPI_PO_CREATE1</div>
      <div class="call step"{A(12.4, "y", .7)}>2 · error or TESTRUN → ROLLBACK</div>
      <div class="call step"{A(14.2, "y", .7)}>3 · else COMMIT with WAIT = X</div>
    </div>
    <div class="res good"{A(16.0, "y", .8)}>PO <code>4500002221</code> is in EKKO. {sys("SAP")}</div>
  </article>
  <div class="card wr"{A(17.2, "up", .9)}>
    <span class="label">Function group ZST_LAB</span>
    <span class="chip">Z_ST_GOODSMVT</span><span class="chip">Z_ST_GOODSMVT_CANCEL</span><span class="chip">Z_ST_PO_CREATE</span><span class="chip">Z_ST_DLV_STO</span><span class="chip">Z_ST_DLV_PGI</span><span class="chip">Z_ST_PR_CREATE</span>
    <span class="chip warn">Goods issue stays local: note 2295840</span>
  </div>
</div>
""")

# ---------------------------------------------------------------------------------------------- idempotency
PAGES["idempotency.html"] = page(
    "idempotency", "Idempotency and compensation", 24, extra_css=r"""
.i-main{grid-template-columns:90px 1fr;gap:0 24px}
html[data-layout="portrait"] .i-main{grid-template-columns:70px 1fr;gap:0 18px}
.rail{position:relative;display:flex;justify-content:center;padding:34px 0}
.rail .flow{height:100%}
.evs{display:flex;flex-direction:column;gap:16px;min-height:0}
.ev{flex:1;display:grid;grid-template-columns:200px 1fr auto;gap:30px;align-items:center;padding:0 34px;min-height:0}
.ev .when{font-size:22px;font-weight:700;letter-spacing:.1em;text-transform:uppercase;color:var(--muted-foreground)}
.ev .when b{display:block;font-size:34px;letter-spacing:-.02em;text-transform:none;color:var(--foreground);margin-top:4px;font-weight:650}
.ev .tx{font-size:28px;line-height:1.3}
.ev .out{display:flex;flex-direction:column;align-items:flex-end;gap:10px}
.ev .out .docno{font-size:34px}
html[data-layout="portrait"] .ev{grid-template-columns:1fr;grid-template-rows:auto auto auto;gap:10px;padding:24px 30px;align-content:center}
html[data-layout="portrait"] .ev .out{align-items:flex-start;flex-direction:row;flex-wrap:wrap;align-items:center}
.ev.reverse{background:linear-gradient(0deg,var(--warn-bg),var(--warn-bg)),var(--card)}
""", body=f"""
<div class="head">
  <div class="kicker"{A(0.2)}>Reference document · XBLNR · 16 characters</div>
  <h1 class="title"{A(0.5)}>Look before you post. Undo if a leg fails.</h1>
</div>
<div class="main i-main">
  <div class="rail"><div class="flow v" data-flow="1.6,21.5"><div class="fill"></div><div class="dot"></div></div></div>
  <div class="evs">
    <article class="card ev"{A(1.2, "xr", .9)} data-on="1.6,6.4">
      <div class="when">1 · Check<b>Look first</b></div>
      <div class="tx">Read MKPF where XBLNR = <code>P10421</code> and year = 2026. No row, so the reference is free. On the mock the same check is OData <code>ReferenceDocument</code>.</div>
      <div class="out"><span class="chip ok">Reference free</span>{sys("SAP")}</div>
    </article>
    <article class="card ev"{A(2.0, "xr", .9)} data-on="6.4,11.0">
      <div class="when">2 · Post<b>SAP first</b></div>
      <div class="tx">311 intra-plant, GoodsMovementCode 04. Header REF_DOC_NO carries the key. The document number is stored before the next leg.</div>
      <div class="out">{doc("SAP", "4900009401")}</div>
    </article>
    <article class="card ev"{A(2.8, "xr", .9)} data-on="11.0,16.0" data-tone="warn">
      <div class="when">3 · Failure<b>Maximo says no</b></div>
      <div class="tx">INVUSE create returns an error after SAP has already committed. The saga is half done.</div>
      <div class="out">{sys("MAXIMO")}<code class="docno">BMXAA0003E</code></div>
    </article>
    <article class="card ev reverse"{A(3.6, "xr", .9)} data-on="16.0,24" data-tone="warn">
      <div class="when">4 · Reverse<b>Compensate</b></div>
      <div class="tx">Compensation cancels the 311 with reversal movement 312. A retry sees XBLNR already used and will not post a second 311.</div>
      <div class="out">{doc("SAP", "4900009402")}</div>
    </article>
  </div>
</div>
""")

# ---------------------------------------------------------------------------------------------- approval policy
PAGES["approval-policy.html"] = page(
    "approval-policy", "Approval policy", 22, extra_css=r"""
.p-main{grid-template-columns:repeat(3,1fr);grid-template-rows:1fr auto;gap:26px}
html[data-layout="portrait"] .p-main{grid-template-columns:1fr;grid-template-rows:auto auto auto auto;gap:18px;align-content:start}
.rt{display:flex;flex-direction:column;gap:14px;padding:30px 32px}
.rt .item{font-family:"Geist Mono",monospace;font-weight:600;font-size:40px;letter-spacing:-.03em}
.iv{display:flex;flex-direction:column;gap:14px}
.rt .val{display:flex;align-items:baseline;gap:14px}
.rt .val .num-l{font-size:80px}
.gauge{position:relative;height:18px;border-radius:99px;background:var(--secondary);border:1.5px solid var(--border);margin:10px 0 0}
.gauge .gf{position:absolute;left:0;top:0;bottom:0;border-radius:99px;background:var(--primary);transform-origin:0 50%}
.gauge .gm{position:absolute;top:-8px;bottom:-8px;width:4px;background:var(--ink);border-radius:2px;transform:translateX(-50%)}
.gl{position:relative;height:30px;margin-top:16px;font-size:22px;color:var(--muted-foreground);font-weight:600}
.gl span{position:absolute;top:0;white-space:nowrap}
.gl .s0{left:0}.gl .sr{right:0}.gl .sm{transform:translateX(-50%)}
.appr{margin-top:auto;display:flex;align-items:center;gap:18px;padding-top:18px;border-top:1.5px solid var(--border)}
.appr .av{width:64px;height:64px;border-radius:var(--r2);background:var(--ink);color:var(--primary-foreground);display:grid;place-items:center;font-weight:650;font-size:26px;flex:none}
.appr .av.auto{background:var(--ok);}
.appr b{display:block;font-size:30px;font-weight:650;letter-spacing:-.02em}
.appr span{font-size:24px;color:var(--muted-foreground)}
.why{font-size:28px;line-height:1.3;color:var(--muted-foreground);margin:0}
.others{grid-column:1 / -1;display:grid;grid-template-columns:1fr 1fr;gap:26px}
html[data-layout="portrait"] .others{grid-column:auto;grid-template-columns:1fr}
.oc{display:flex;align-items:center;gap:20px;padding:22px 30px}
.oc .av{width:64px;height:64px;border-radius:var(--r2);background:var(--ink);color:var(--primary-foreground);display:grid;place-items:center;font-weight:650;font-size:26px;flex:none}
.oc b{font-size:30px;font-weight:650;letter-spacing:-.02em}
html[data-layout="portrait"] .rt{padding:22px 28px;gap:8px}
html[data-layout="portrait"] .rt .item{font-size:34px}
html[data-layout="portrait"] .iv{flex-direction:row;justify-content:space-between;align-items:center;gap:16px}
html[data-layout="portrait"] .rt .val{flex-direction:column;align-items:flex-end;gap:2px}
html[data-layout="portrait"] .rt .val .num-l{font-size:60px}
html[data-layout="portrait"] .appr{padding-top:12px;gap:14px}
html[data-layout="portrait"] .appr .av{width:56px;height:56px;font-size:24px}
html[data-layout="portrait"] .others{grid-template-columns:1fr 1fr;gap:18px}
html[data-layout="portrait"] .oc{padding:18px 20px;gap:14px;align-items:flex-start}
html[data-layout="portrait"] .oc .av{width:52px;height:52px;font-size:22px}
html[data-layout="portrait"] .oc b{font-size:28px}
.oc .small{display:block}
""", body=f"""
<div class="head">
  <div class="kicker"{A(0.2)}>config/policy.json · deterministic</div>
  <h1 class="title"{A(0.5)}>Value, criticality, and who may skip the inbox.</h1>
</div>
<div class="main p-main">
  <article class="card rt"{A(1.4, "y", 1.0)} data-on="2.0,7.4">
    <div class="row2"><span class="chip warn">Criticality A</span><span class="chip">Always-approve list</span></div>
    <div class="iv"><div class="item">SEAL-3300</div><div class="val">{count("0,2560,2.4,1.5", "usd", "num-l", "$0")}<span class="small">4 × $640</span></div></div>
    <div><div class="gauge"><div class="gf" style="width:25.6%" data-in="2.6" data-from="grow" data-d="1.4"></div><div class="gm" style="left:50%"></div></div><div class="gl"><span class="s0">$0</span><span class="sm" style="left:50%">$5,000 threshold</span><span class="sr">$10,000</span></div></div>
    <p class="why">Under the value limit, but A is always approved by a person.</p>
    <div class="appr"><div class="av">MB</div><div><b>Marcus Bell</b><span>Maintenance Manager · Pasadena Works</span></div></div>
  </article>
  <article class="card rt"{A(2.4, "y", 1.0)} data-on="7.4,13.0">
    <div class="row2"><span class="chip">Criticality B</span><span class="chip bad">Over threshold</span></div>
    <div class="iv"><div class="item">VFD-ACS580-15</div><div class="val">{count("0,9600,7.8,1.5", "usd", "num-l", "$0")}<span class="small">4 × $2,400</span></div></div>
    <div><div class="gauge"><div class="gf" style="width:96%;background:var(--destructive)" data-in="8.0" data-from="grow" data-d="1.4"></div><div class="gm" style="left:50%"></div></div><div class="gl"><span class="s0">$0</span><span class="sm" style="left:50%">$5,000 threshold</span><span class="sr">$10,000</span></div></div>
    <p class="why">$9,600 is above $5,000. Criticality is not the only gate.</p>
    <div class="appr"><div class="av">MB</div><div><b>Marcus Bell</b><span>Maintenance Manager · over threshold</span></div></div>
  </article>
  <article class="card rt tone-ok"{A(3.4, "y", 1.0)} data-on="13.0,22">
    <div class="row2"><span class="chip">Criticality C</span><span class="chip ok">Auto-approve</span></div>
    <div class="iv"><div class="item">GSK-SPW-150</div><div class="val">{count("0,144.5,13.4,1.5", "usd2", "num-l", "$0.00")}<span class="small">$144.50 gasket move</span></div></div>
    <div><div class="gauge"><div class="gf" style="width:28.9%;background:var(--ok)" data-in="13.6" data-from="grow" data-d="1.4"></div><div class="gm" style="left:99%"></div></div><div class="gl"><span class="s0">$0</span><span class="sr">$500 auto limit</span></div></div>
    <p class="why">Criticality C, transfer, same plant, at or under $500. Still a dry run until someone executes.</p>
    <div class="appr"><div class="av auto">P</div><div><b>Policy · auto</b><span>No inbox stop. Nothing posts in dry run.</span></div></div>
  </article>
  <div class="others">
    <div class="card oc"{A(16.4, "up", .9)}><div class="av">TB</div><div><b>Tom Brennan</b><span class="small">Master data steward · approves the merge of duplicates</span></div></div>
    <div class="card oc"{A(17.6, "up", .9)}><div class="av">KD</div><div><b>Kevin Doyle</b><span class="small">Buyer · approves the purchase requisition</span></div></div>
  </div>
</div>
""")

INDEX = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<title>Explainer motion pack</title>
<style>
@font-face{font-family:"Geist";src:url("fonts/Geist-Variable.woff2") format("woff2");font-weight:100 900}
@font-face{font-family:"Geist Mono";src:url("fonts/GeistMono-Variable.woff2") format("woff2");font-weight:100 900}
body{font:20px/1.5 "Geist",system-ui,sans-serif;background:oklch(0.985 0 0);color:oklch(0.141 0.005 285.823);margin:0;padding:40px 56px}
a{color:oklch(0.488 0.243 264.376)}
ul{padding-left:20px}
code{font-family:"Geist Mono",ui-monospace,Consolas,monospace}
</style>
</head>
<body>
<h1>Explainer motion pack</h1>
<p>Open a page, or add <code>?t=4.5</code> to freeze a frame and <code>?v=9x16</code> for the portrait canvas. Landscape is <code>?v=16x9</code>.</p>
<ul>
<li><a href="title-card.html">Title card</a> · 12s</li>
<li><a href="lower-third.html">Name card</a> · 12s · <code>?name=&amp;role=&amp;site=</code></li>
<li><a href="end-card.html">End card</a> · 14s</li>
<li><a href="system-map.html">System map</a> · 24s</li>
<li><a href="sto-chain.html">STO document chain</a> · 26s</li>
<li><a href="harmonize-funnel.html">Harmonization funnel</a> · 24s</li>
<li><a href="same-luw.html">Same-LUW wrappers</a> · 22s</li>
<li><a href="idempotency.html">Idempotency and compensation</a> · 24s</li>
<li><a href="approval-policy.html">Approval policy</a> · 22s</li>
</ul>
</body>
</html>
"""


def main():
    for name, html in PAGES.items():
        (HERE / name).write_text(html, encoding="utf-8")
        print(name, len(html))
    (HERE / "index.html").write_text(INDEX, encoding="utf-8")
    print("index.html")


if __name__ == "__main__":
    main()
