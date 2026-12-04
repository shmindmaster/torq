"""Hand-rolled inline SVG charts (no chart library, no script, nothing loaded from outside the page).

Each function returns one `<svg>` string with a viewBox, so it scales to its container; text is at least 12 px at the drawn size so it stays legible on a
1920x1080 screen. Colours are plain attributes with a CSS class on the same element (`.ch-grid`, `.ch-axis`, `.ch-text`), so the console stylesheet can
retheme them while a standalone SVG still renders. Every data point carries a `<title>` tooltip with its exact value."""
import html
import math

PALETTE = ["#2557d6", "#1f8a4c", "#d9822b", "#6b3fb0", "#b42318", "#0e7490", "#8a94a6"]
FONT = "system-ui,-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif"
INK, MUTED, GRID = "#1b2433", "#5d6b82", "#dde3ec"


def esc(s):
    return html.escape(str(s), quote=True)


def _num(x):
    """Compact coordinate: no trailing zeros."""
    return f"{x:.1f}".rstrip("0").rstrip(".")


def nice_ticks(maximum, intervals=5):
    """Round axis ticks from 0 up to the first tick above `maximum` (so the tallest bar never touches the top)."""
    if maximum <= 0:
        return [0, 1]
    raw = maximum / intervals
    mag = 10 ** math.floor(math.log10(raw))
    step = next(m * mag for m in (1, 2, 5, 10) if m * mag >= raw - 1e-12)
    ticks, t = [], 0.0
    while True:
        ticks.append(round(t, 10))
        if t > maximum:
            break
        t += step
    return [int(v) if float(v).is_integer() else v for v in ticks]


def _svg(width, height, label, body):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" class="chart" viewBox="0 0 {width} {height}" width="100%" role="img" aria-label="{esc(label)}" '
            f'font-family="{esc(FONT)}" font-size="12" preserveAspectRatio="xMidYMid meet">{body}</svg>')


def _empty(label, width=420, height=90):
    return _svg(width, height, f"{label}: no data", f'<text class="ch-text" x="{width / 2}" y="{height / 2 + 4}" text-anchor="middle" fill="{MUTED}" font-size="13">No data yet</text>')


def _text(x, y, s, anchor="start", fill=MUTED, size=12, weight=None, extra="", tip=None):
    w = f' font-weight="{weight}"' if weight else ""
    t = f"<title>{esc(tip)}</title>" if tip else ""
    return f'<text class="ch-text" x="{_num(x)}" y="{_num(y)}" text-anchor="{anchor}" fill="{fill}" font-size="{size}"{w}{extra}>{esc(s)}{t}</text>'


def _legend(items, x, y):
    out, cx = [], x
    for name, color in items:
        out.append(f'<rect x="{_num(cx)}" y="{_num(y - 10)}" width="12" height="12" rx="2" fill="{color}"/>' + _text(cx + 17, y, name, fill=INK))
        cx += 17 + 7.2 * len(name) + 18
    return "".join(out)


def _truncate(s, n):
    s = str(s)
    return s if len(s) <= n else s[: n - 1] + "…"


def _y_axis(ticks, x0, x1, y_of, fmt):
    out = []
    for t in ticks:
        y = y_of(t)
        out.append(f'<line class="ch-grid" x1="{_num(x0)}" x2="{_num(x1)}" y1="{_num(y)}" y2="{_num(y)}" stroke="{GRID}"/>' + _text(x0 - 8, y + 4, fmt.format(t), "end"))
    return "".join(out)


# ----------------------------------------------------------------------------------------------------------------- line
def line_chart(labels, series, width=760, height=290, y_title="", value_fmt="{:g}"):
    """Several series over the same x labels (a trend over days)."""
    if not labels or not series:
        return _empty("Line chart")
    left, right, top, bottom = 76, 20, 38, 40
    pw, ph = width - left - right, height - top - bottom
    ticks = nice_ticks(max((v for s in series for v in s["values"]), default=0))
    ymax = ticks[-1]
    y_of = lambda v: top + ph - (v / ymax) * ph  # noqa: E731
    x_of = lambda i: left + (pw / 2 if len(labels) == 1 else i * pw / (len(labels) - 1))  # noqa: E731
    body = [_y_axis(ticks, left, left + pw, y_of, value_fmt)]
    for i, lab in enumerate(labels):
        body.append(_text(x_of(i), top + ph + 20, lab, "middle"))
    if y_title:
        body.append(_text(14, top + ph / 2, y_title, "middle", extra=f' transform="rotate(-90 14 {_num(top + ph / 2)})"'))
    colors = [s.get("color") or PALETTE[i % len(PALETTE)] for i, s in enumerate(series)]
    for s, c in zip(series, colors):
        pts = " ".join(f"{_num(x_of(i))},{_num(y_of(v))}" for i, v in enumerate(s["values"]))
        body.append(f'<polyline fill="none" stroke="{c}" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" points="{pts}"/>')
        for i, v in enumerate(s["values"]):
            body.append(f'<circle cx="{_num(x_of(i))}" cy="{_num(y_of(v))}" r="3.5" fill="#fff" stroke="{c}" stroke-width="2"><title>{esc(s["name"])}, {esc(labels[i])}: {esc(value_fmt.format(v))}</title></circle>')
    body.append(_legend([(s["name"], c) for s, c in zip(series, colors)], left, 16))
    return _svg(width, height, "Line chart of " + ", ".join(s["name"] for s in series), "".join(body))


# ----------------------------------------------------------------------------------------------------------------- horizontal bars
def bar_chart(rows, width=560, bar_h=22, gap=9, value_fmt="{:g}", color=PALETTE[0]):
    """rows: [(label, value)] drawn top to bottom in the given order."""
    if not rows:
        return _empty("Bar chart")
    left = min(230, max(70, int(max(len(_truncate(l, 30)) for l, _ in rows) * 7.2) + 14))
    right = 70
    pw = width - left - right
    top = 6
    height = top * 2 + len(rows) * (bar_h + gap)
    vmax = max((v for _, v in rows), default=0) or 1
    body = []
    for i, (label, v) in enumerate(rows):
        y = top + i * (bar_h + gap)
        w = max(2.0, pw * v / vmax) if v else 0
        body.append(_text(left - 10, y + bar_h / 2 + 4, _truncate(label, 30), "end", INK, tip=label if len(str(label)) > 30 else None))
        body.append(f'<rect class="bar" x="{left}" y="{y}" width="{_num(w)}" height="{bar_h}" rx="3" fill="{color}"><title>{esc(label)}: {esc(value_fmt.format(v))}</title></rect>')
        body.append(_text(left + w + 8, y + bar_h / 2 + 4, value_fmt.format(v), fill=INK, weight=600))
    return _svg(width, height, "Bar chart: " + ", ".join(str(l) for l, _ in rows), "".join(body))


# ----------------------------------------------------------------------------------------------------------------- stacked columns
def stacked_bar_chart(categories, series, width=560, height=300, value_fmt="{:g}"):
    """Columns per category, each stacked by series (for example proposals by plant, split by type)."""
    if not categories or not series:
        return _empty("Stacked bar chart")
    left, right, top, bottom = 48, 16, 38, 34
    pw, ph = width - left - right, height - top - bottom
    totals = [sum(s["values"][i] for s in series) for i in range(len(categories))]
    ticks = nice_ticks(max(totals, default=0))
    ymax = ticks[-1]
    y_of = lambda v: top + ph - (v / ymax) * ph  # noqa: E731
    slot = pw / len(categories)
    bw = min(72, slot * 0.6)
    colors = [s.get("color") or PALETTE[i % len(PALETTE)] for i, s in enumerate(series)]
    body = [_y_axis(ticks, left, left + pw, y_of, value_fmt)]
    for i, cat in enumerate(categories):
        x, base = left + slot * i + (slot - bw) / 2, 0
        for s, c in zip(series, colors):
            v = s["values"][i]
            if not v:
                continue
            body.append(f'<rect class="seg" x="{_num(x)}" y="{_num(y_of(base + v))}" width="{_num(bw)}" height="{_num(y_of(base) - y_of(base + v))}" fill="{c}" stroke="#fff" stroke-width="1">'
                        f'<title>{esc(cat)}, {esc(s["name"])}: {esc(value_fmt.format(v))}</title></rect>')
            base += v
        body.append(_text(x + bw / 2, y_of(base) - 6, value_fmt.format(base), "middle", INK, weight=600) if base else "")
        body.append(_text(x + bw / 2, top + ph + 20, cat, "middle", INK))
    body.append(_legend([(s["name"], c) for s, c in zip(series, colors)], left, 16))
    return _svg(width, height, "Stacked bar chart of " + ", ".join(s["name"] for s in series) + " by " + ", ".join(categories), "".join(body))


# ----------------------------------------------------------------------------------------------------------------- recommended versus executed
def compare_bars(rows, width=620, value_fmt="{:g}"):
    """rows: [(label, recommended, executed)]. Two bars per row on one scale, so the gap between what was proposed and what happened is visible."""
    if not rows:
        return _empty("Comparison chart")
    left, right, top, bar_h, pair_gap, row_gap = 190, 90, 34, 16, 3, 16
    pw = width - left - right
    vmax = max((max(r, e) for _, r, e in rows), default=0) or 1
    height = top + len(rows) * (2 * bar_h + pair_gap + row_gap)
    body = [_legend([("Recommended", "#b8c7ec"), ("Executed", PALETTE[1])], left, 16)]
    for i, (label, rec, ex) in enumerate(rows):
        y = top + i * (2 * bar_h + pair_gap + row_gap)
        body.append(_text(left - 10, y + bar_h + 1, label, "end", INK))
        for k, (v, c, name) in enumerate(((rec, "#b8c7ec", "Recommended"), (ex, PALETTE[1], "Executed"))):
            yy = y + k * (bar_h + pair_gap)
            w = max(2.0, pw * v / vmax) if v else 0
            body.append(f'<rect class="bar" x="{left}" y="{yy}" width="{_num(w)}" height="{bar_h}" rx="3" fill="{c}"><title>{esc(label)}, {name}: {esc(value_fmt.format(v))}</title></rect>')
            body.append(_text(left + w + 8, yy + bar_h - 4, value_fmt.format(v), fill=INK, weight=600))
    return _svg(width, height, "Recommended versus executed value: " + ", ".join(r[0] for r in rows), "".join(body))


# ----------------------------------------------------------------------------------------------------------------- sparkline
def sparkline(values, width=120, height=30, color=PALETTE[0]):
    if not values:
        return _empty("Sparkline", width, height)
    lo, hi = min(values), max(values)
    span = (hi - lo) or 1
    n = len(values)
    pts = " ".join(f"{_num(2 + i * (width - 4) / max(n - 1, 1))},{_num(height - 3 - (v - lo) / span * (height - 6)) if hi != lo else _num(height / 2)}" for i, v in enumerate(values))
    return (f'<svg xmlns="http://www.w3.org/2000/svg" class="spark" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="Trend">'
            f'<polyline fill="none" stroke="{color}" stroke-width="2" stroke-linejoin="round" stroke-linecap="round" points="{pts}"/></svg>')
