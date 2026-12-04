"""HTML for the Analyze pages. Performance and Breakdown are rendered on the server (data in, markup and inline SVG out); Runs and Alerts are shells that the
scripts in assets.py fill from /api/analyze/*. Every value shown is escaped here, and every chart is an inline SVG from charts.py."""
import datetime as dt
import html
from urllib.parse import urlencode

from .. import value as value_mod
from . import charts, metrics, stats

NAV = [("/analyze/performance", "Performance"), ("/analyze/breakdown", "Breakdown"), ("/analyze/runs", "Runs"), ("/analyze/alerts", "Alerts")]
DIM_NAMES = {"type": "Type", "plant": "Plant", "criticality": "Criticality", "status": "Status", "scope": "Scope", "category": "Value category", "decision": "How decided", "day": "Day detected"}
DECISION_LABELS = {"auto": "Auto-approved", "human": "Approved by a person", "rejected": "Rejected", "open": "No decision yet"}
MEASURE_NAMES = {"count": "Number of proposals", "value": "Recommended value ($)", "executed_value": "Executed value ($)"}
CATEGORY_LABELS = {k: label for k, label, _ in value_mod.CATEGORIES}
CATEGORY_LABELS["other"] = "Not value (purchases, rebooks)"


def e(x):
    return html.escape(str(x), quote=True)


def money(v):
    return f"${v:,.0f}"


def pct(v):
    return "n/a" if v is None else f"{v:g}%"


def label(dim, val, plant_name):
    """Display text for a dimension value."""
    if dim == "plant":
        return f"{plant_name(val)} ({val})" if val != "n/a" else "n/a"
    if dim == "decision":
        return DECISION_LABELS.get(val, val)
    if dim == "category":
        return CATEGORY_LABELS.get(val, val)
    if dim in ("type", "status", "scope"):
        return str(val).replace("_", " ")
    return str(val)


def chip(text, cls=""):
    return f'<span class="chip {cls}">{e(text)}</span>'


def sys_badge(system):
    cls, name = {"SAP": ("acc", "SAP"), "MAXIMO": ("eo", "Maximo")}.get(system, ("", system))
    return f'<span class="chip sysb {cls}">{e(name)}</span>'


# ----------------------------------------------------------------------------------------------------------------- performance
def _tile(label_, value, sub, href, tone=""):
    return f'<a class="kpi {tone}" href="{e(href)}"><span class="kpi-l">{e(label_)}</span><span class="kpi-v">{e(value)}</span><span class="kpi-s">{e(sub)}</span></a>'


def _kpis(m, alert_count):
    k, a, ig = m["kpis"], m["approvals"], m["integrations"]
    executed_pct = round(100.0 * k["executed_value"] / k["recommended_value"]) if k["recommended_value"] else 0
    sla = a["sla"]["overall"]["within_target_pct"]
    tiles = [
        _tile("Executed value", money(k["executed_value"]), f"of {money(k['recommended_value'])} recommended ({executed_pct}%)", "/#/value", "good"),
        _tile("Executed outcomes", str(k["executed"]), f"{k['real_runs']} real runs, reconciled in SAP and Maximo", "/analyze/runs?status=completed&dry_run=0", "good"),
        _tile("Auto-approve rate", pct(a["auto_approve_rate"]), f"{a['auto_approved']} of {a['approved']} approvals made by policy", "/analyze/breakdown?rows=decision&cols=criticality"),
        _tile("Detected to approved", k["median_detect_to_approve_label"], f"median; p90 {m['cycle_times']['detected_to_approved']['p90_label']}", "/analyze/breakdown?rows=day&cols=decision"),
        _tile("Human approval SLA met", pct(sla), f"{a['sla']['overall']['n']} decisions by people, target by criticality", "/analyze/breakdown?rows=criticality&cols=decision", "watch" if sla is not None and sla < 80 else "good"),
        _tile("Awaiting a person", str(k["awaiting_human"]), f"{k['awaiting_breaching_sla']} past SLA, oldest {stats.human_hours(a['awaiting']['oldest_h'])}", "/#/inbox",
              "alarm" if k["awaiting_breaching_sla"] else ""),
        _tile("SAP error rate", pct(k["sap_error_rate_pct"]), f"p95 latency {_ms(k['sap_p95_ms'])}, {ig['by_system'].get('SAP', {}).get('calls', 0)} calls", "/analyze/alerts",
              "alarm" if k["sap_error_rate_pct"] > 5 else ""),
        _tile("Maximo error rate", pct(k["maximo_error_rate_pct"]), f"p95 latency {_ms(k['maximo_p95_ms'])}, {ig['by_system'].get('MAXIMO', {}).get('calls', 0)} calls", "/analyze/alerts",
              "alarm" if k["maximo_error_rate_pct"] > 5 else ""),
        _tile("Drift incidents", str(k["drift_incidents"]), "stock drift or failed reconciliation", "/analyze/alerts", "watch" if k["drift_incidents"] else ""),
        _tile("Compensations", str(k["compensations"]), "runs unwound by reversals", "/analyze/runs?status=compensated", "watch" if k["compensations"] else ""),
    ]
    return '<div class="kpis">' + "".join(tiles) + "</div>"


def _ms(v):
    return "n/a" if v is None else (f"{v / 1000:.1f} s" if v >= 1000 else f"{round(v)} ms")


def _day_label(iso):
    return dt.date.fromisoformat(iso).strftime("%a %d")


def _stage_table(ct):
    names = [("detected_to_approved", "Detected to approved"), ("approved_to_executed", "Approved to executed"), ("executed_to_reconciled", "Executed to reconciled"),
             ("detected_to_reconciled", "Detected to reconciled (end to end)")]
    rows = "".join(f'<tr><td>{e(n)}</td><td class="num">{ct[k]["n"]}</td><td class="num">{e(ct[k]["median_label"])}</td><td class="num">{e(ct[k]["p90_label"])}</td></tr>' for k, n in names)
    return f'<table><tr><th>Stage</th><th class="num">Proposals</th><th class="num">Median</th><th class="num">p90</th></tr>{rows}</table>'


def _sla_table(a, targets):
    rows = "".join(f'<tr><td>{chip(c, "bad" if c == "A" else "warn" if c == "B" else "")}</td><td class="num">{v["n"]}</td><td class="num">{e(stats.human_hours(v["target_h"]))}</td>'
                   f'<td class="num">{e(v["median_label"])}</td><td class="num">{e(v["p90_label"])}</td><td class="num">{pct(v["within_target_pct"])}</td></tr>' for c, v in a["sla"]["by_criticality"].items())
    body = rows or '<tr><td colspan="6" class="muted">No decision by a person yet.</td></tr>'
    return f'<table><tr><th>Criticality</th><th class="num">Decisions</th><th class="num">Target</th><th class="num">Median</th><th class="num">p90</th><th class="num">Within target</th></tr>{body}</table>'


def _ops_table(ig, limit=14):
    top = max((o["p95_ms"] or 0 for o in ig["by_operation"][:limit]), default=0) or 1
    rows = "".join(f'<tr><td>{sys_badge(o["system"])}</td><td class="small">{e(o["protocol"])}</td><td class="mono">{e(o["operation"])}</td><td class="num">{o["calls"]}</td>'
                   f'<td class="num">{chip(pct(o["error_rate_pct"]), "bad" if o["errors"] else "ok")}</td><td class="num">{_ms(o["p50_ms"])}</td>'
                   f'<td class="num"><span class="bar-cell" style="width:{max(2, round(60 * (o["p95_ms"] or 0) / top))}px"></span>{_ms(o["p95_ms"])}</td></tr>' for o in ig["by_operation"][:limit])
    body = rows or '<tr><td colspan="7" class="muted">No calls in the audit yet.</td></tr>'
    more = f'<div class="legend-note">Showing the {limit} busiest of {len(ig["by_operation"])} operations.</div>' if len(ig["by_operation"]) > limit else ""
    return f'<table><tr><th>System</th><th>Protocol</th><th>Operation</th><th class="num">Calls</th><th class="num">Errors</th><th class="num">p50</th><th class="num">p95</th></tr>{body}</table>{more}'


def _incidents(inc):
    def li(i, kind):
        link = f'/analyze/runs?run={i["run"]}' if i.get("run") else f'/#/proposal/{i["proposal"]}'
        return (f'<tr><td class="small mono">{e(stats.parse_ts(i["ts"]).strftime("%m-%d %H:%M") if stats.parse_ts(i["ts"]) else "")}</td><td>{chip(kind, "warn")}</td>'
                f'<td class="mono">{e(i["item"])}</td><td>{chip(i.get("criticality") or "C")}</td><td class="small">{e(i.get("detail") or ", ".join(i.get("steps", [])))}</td><td><a href="{e(link)}">Evidence</a></td></tr>')
    rows = "".join(li(i, i["kind"]) for i in inc["drift"]) + "".join(li(i, "compensation") for i in inc["compensations"])
    body = rows or '<tr><td colspan="6" class="muted">No drift or compensation in the audit.</td></tr>'
    return f'<table><tr><th>When (UTC)</th><th>Kind</th><th>Item</th><th>Crit.</th><th>Detail</th><th></th></tr>{body}</table>'


def _reasons(a):
    if not a["rejection_reasons"]:
        return '<div class="muted">Nothing has been rejected.</div>'
    rows = "".join(f'<tr><td>{e(r["category"])}</td><td class="num">{r["count"]}</td><td class="small">' + "<br>".join(f'<span class="mono">{e(x["proposal"])}</span> {e(x["reason"])} <span class="muted">({e(x["who"])})</span>' for x in r["examples"][:3]) + "</td></tr>"
                   for r in a["rejection_reasons"])
    return f'<table><tr><th>Reason</th><th class="num">Count</th><th>Examples</th></tr>{rows}</table>'


def performance(m, plant_name, pv_plant_type, alert_count):
    k, trend = m["kpis"], m["trend"]
    days = [_day_label(d["date"]) for d in trend]
    activity = charts.line_chart(days, [{"name": "Detected", "values": [d["detected"] for d in trend]}, {"name": "Approved", "values": [d["approved"] for d in trend]},
                                         {"name": "Executed", "values": [d["executed"] for d in trend]}], y_title="proposals per day")
    value_line = charts.line_chart(days, [{"name": "Executed value", "values": [d["executed_value"] for d in trend], "color": "#1f8a4c"}], y_title="executed value per day", value_fmt="${:,.0f}")
    types = sorted(pv_plant_type["cols"], key=lambda t: -pv_plant_type["col_totals"][t])
    by_plant = charts.stacked_bar_chart([plant_name(p) for p in pv_plant_type["rows"]], [{"name": t.replace("_", " "), "values": [pv_plant_type["cells"][p].get(t, 0) for p in pv_plant_type["rows"]]} for t in types], width=560)
    crit = m["proposals"]["by_criticality"]
    by_crit = charts.bar_chart([(f"Criticality {c}", crit[c]) for c in sorted(crit)], width=520, color="#d9822b")
    status = sorted(m["proposals"]["by_status"].items(), key=lambda kv: -kv[1])
    by_status = charts.bar_chart([(s.replace("_", " "), n) for s, n in status], width=520)
    cats = m["value"]["categories"]
    compare = charts.compare_bars([(c["label"], c["recommended"]["value"], c["executed"]["value"]) for c in cats.values()], value_fmt="${:,.0f}")
    calls = charts.bar_chart([(f'{o["operation"]}', o["p95_ms"] or 0) for o in m["integrations"]["by_operation"][:8]], width=620, value_fmt="{:,.0f} ms", color="#6b3fb0")
    box = lambda svg: f'<div class="chartbox">{svg}</div>'  # noqa: E731
    return f"""<div class="az"><h2>Performance</h2>
<p class="lead">What the agent found, what people decided and what was executed, computed from the proposal store and the audit log as of <b>{e(m["as_of"].replace("T", " ")[:16])} UTC</b>.
Every number can be recomputed by hand from <span class="mono">runtime/proposals.json</span> and <span class="mono">runtime/audit.jsonl</span>. <a href="/analyze/alerts">{alert_count} alert event(s)</a> in the history.</p>
{_kpis(m, alert_count)}
<div class="cols2"><div class="card"><h3>Activity over the week</h3>{box(activity)}</div><div class="card"><h3>Executed value per day</h3>{box(value_line)}</div></div>
<div class="cols3"><div class="card"><h3>Proposals by plant and type</h3>{box(by_plant)}</div><div class="card"><h3>By criticality</h3>{box(by_crit)}</div><div class="card"><h3>By status</h3>{box(by_status)}</div></div>
<div class="cols2"><div class="card"><h3>Executed versus recommended value, by category</h3>{box(compare)}<div class="legend-note">{e(m["value"]["basis"])}</div></div>
<div class="card"><h3>Cycle times <span class="sub small">detected, approved, executed, reconciled</span></h3>{_stage_table(m["cycle_times"])}<h3 style="margin-top:14px">Human approval SLA <span class="sub small">time to the first decision by a person</span></h3>{_sla_table(m["approvals"], m["sla_targets_h"])}
<div class="legend-note">Policy auto-approvals are not human decisions. Stages measure the timestamps the agent wrote; the posting and reconcile steps of one run are seconds apart.</div></div></div>
<div class="cols2"><div class="card"><h3>SAP and Maximo calls <span class="sub small">by BAPI, OData entity or Maximo object structure</span></h3>{_ops_table(m["integrations"])}</div>
<div class="card"><h3>Slowest operations <span class="sub small">p95 latency</span></h3>{box(calls)}<div class="legend-note">Latency is the <span class="mono">ms</span> the client recorded for every call in the audit. An error is an HTTP 4xx/5xx or a BAPI RETURN of type E.</div></div></div>
<div class="cols2"><div class="card"><h3>Drift incidents and compensations</h3>{_incidents(m["incidents"])}</div><div class="card"><h3>Why proposals were rejected</h3>{_reasons(m["approvals"])}</div></div></div>"""


# ----------------------------------------------------------------------------------------------------------------- breakdown
def _select(name, options, current, any_label=None):
    opts = (f'<option value="">{e(any_label)}</option>' if any_label is not None else "") + "".join(f'<option value="{e(v)}"{" selected" if str(v) == str(current) else ""}>{e(t)}</option>' for v, t in options)
    return f'<select name="{name}" id="{name}" onchange="this.form.submit()">{opts}</select>'


def breakdown(d, plant_name, form_values):
    pv, measure = d["pivot"], d["pivot"]["measure"]
    rows_dim, cols_dim = pv["dimension"]["rows"], pv["dimension"]["cols"]
    money_fmt = measure != "count"
    fmt = (lambda v: f"${v:,.0f}") if money_fmt else (lambda v: f"{v:,}")
    vmax = max((v for r in pv["cells"].values() for v in r.values()), default=0) or 1
    head = "".join(f'<th class="num">{e(label(cols_dim, c, plant_name))}</th>' for c in pv["cols"]) if cols_dim else '<th class="num">Total</th>'
    body = ""
    for r in pv["rows"]:
        cells = ""
        for c in pv["cols"]:
            v = pv["cells"][r].get(c, 0)
            shade = f' style="background:rgba(37,87,214,{0.08 + 0.42 * v / vmax:.2f})"' if v else ""
            cells += f'<td class="num"{shade}>{fmt(v) if v else "&ndash;"}</td>'
        total = "" if not cols_dim else f'<td class="num"><b>{fmt(pv["row_totals"][r])}</b></td>'
        body += f'<tr><th scope="row">{e(label(rows_dim, r, plant_name))}</th>{cells}{total}</tr>'
    foot = "".join(f'<td class="num"><b>{fmt(pv["col_totals"][c])}</b></td>' for c in pv["cols"])
    foot += f'<td class="num"><b>{fmt(pv["total"])}</b></td>' if cols_dim else ""
    table = (f'<table class="heat"><tr><th>{e(DIM_NAMES[rows_dim])}</th>{head}{"<th class=num>Total</th>" if cols_dim else ""}</tr>{body}'
             f'<tr><th>Total</th>{foot}</tr></table>') if pv["rows"] else '<div class="muted">No proposals match these filters.</div>'
    bars = charts.bar_chart([(label(rows_dim, r, plant_name), pv["row_totals"][r]) for r in pv["rows"]], width=560, value_fmt="${:,.0f}" if money_fmt else "{:,}") if pv["rows"] else ""
    dims = [(k, v) for k, v in DIM_NAMES.items()]
    filt = "".join(f'<label>{e(DIM_NAMES[dim])}{_select(dim, [(v, label(dim, v, plant_name)) for v in d["options"][dim]], form_values.get(dim, ""), "Any")}</label>' for dim in metrics.DIMENSIONS if dim != "day")
    form = (f'<form class="filters" method="get" action="/analyze/breakdown"><label>Rows{_select("rows", dims, rows_dim)}</label><label>Columns{_select("cols", dims, cols_dim or "", "None")}</label>'
            f'<label>Measure{_select("measure", list(MEASURE_NAMES.items()), measure)}</label>{filt}<button class="btn primary" type="submit">Apply</button>'
            f'<a class="btn" href="/analyze/breakdown" style="text-decoration:none">Reset</a>'
            f'<a class="btn" href="/api/analyze/breakdown?{e(urlencode({**{k: v for k, v in form_values.items() if v}, "format": "csv"}))}" style="text-decoration:none">Download CSV</a></form>')
    plist = d["proposals"]
    rows = "".join(f'<tr><td class="mono"><a href="/#/proposal/{e(p["id"])}">{e(p["id"])}</a></td><td>{e(p["type"].replace("_", " "))}</td><td class="mono">{e(p["item"])}</td><td>{e(plant_name(p["plant"]))}</td>'
                   f'<td>{chip(p["criticality"])}</td><td>{chip(p["status"].replace("_", " "), "ok" if p["status"] == "executed" else "bad" if p["status"] == "rejected" else "")}</td>'
                   f'<td>{e(DECISION_LABELS.get(p["decision"], p["decision"]))}</td><td class="num">{money(p["value"])}</td><td class="small mono">{e((p["created_at"] or "")[:16].replace("T", " "))}</td></tr>' for p in plist)
    shown = f"Showing {len(plist)} of {d['matching']} matching proposals." if d["matching"] > len(plist) else f"{d['matching']} matching proposal(s)."
    return f"""<div class="az"><h2>Breakdown</h2>
<p class="lead">Pivot the proposals by any two dimensions, filter them, and open the list that adds up to a cell. Counts and values come from the same store as the Performance page.</p>
<div class="card">{form}</div>
<div class="cols2"><div class="card"><h3>{e(MEASURE_NAMES[measure])} by {e(DIM_NAMES[rows_dim].lower())}{(" and " + e(DIM_NAMES[cols_dim].lower())) if cols_dim else ""}</h3><div style="overflow:auto">{table}</div></div>
<div class="card"><h3>Totals by {e(DIM_NAMES[rows_dim].lower())}</h3><div class="chartbox">{bars}</div></div></div>
<div class="card"><h3>Proposals <span class="sub small">{e(shown)}</span></h3><div style="overflow:auto"><table><tr><th>Proposal</th><th>Type</th><th>Item</th><th>Plant</th><th>Crit.</th><th>Status</th><th>How decided</th><th class="num">Value</th><th>Detected (UTC)</th></tr>{rows}</table></div></div></div>"""


# ----------------------------------------------------------------------------------------------------------------- runs and alerts shells
def runs_shell():
    return """<div class="az"><h2>Runs explorer</h2>
<p class="lead">Every execution the agent started, dry or real, rebuilt from the audit log. Open one to see its steps, the SAP and Maximo documents it posted, its reconciliation and every call it made.</p>
<div class="card"><form class="filters" id="filters" onsubmit="return false"></form><div id="count" class="small muted" style="margin-top:8px"></div></div>
<div class="card" style="overflow:auto"><div id="view"><div class="muted">Loading...</div></div></div>
<div id="scrim" hidden></div><aside class="drawer" id="drawer" hidden aria-label="Run detail"></aside></div>"""


def alerts_shell():
    return """<div class="az"><h2>Alerts</h2>
<p class="lead">Rules that watch the proposal store and the audit log. A fired rule records an event with its severity and a link to the evidence, and drafts a notification to the right role from the customer profile.
Drafts are never sent: a person reads them and decides.</p><div id="view"><div class="card muted">Loading...</div></div></div>"""
