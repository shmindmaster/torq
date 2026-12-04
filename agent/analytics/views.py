"""Console routes for the Analyze section, registered from console/integration_views.py (GET pages and APIs) and console/server.py (POST).

  GET  /analyze  (redirects to /analyze/performance)
  GET  /analyze/performance  /analyze/breakdown  /analyze/runs  /analyze/alerts
  GET  /api/analyze/metrics
  GET  /api/analyze/charts   /api/analyze/charts/<name>   (chart-ready JSON: {x, y} series and named-field row arrays, units stated)
  GET  /api/analyze/breakdown?rows=&cols=&measure=&<dimension>=<value>[&format=csv]
  GET  /api/analyze/runs?status=&type=&plant=&dry_run=&q=&since=&until=     /api/analyze/runs/<run id>
  GET  /api/analyze/alerts
  POST /api/analyze/alerts/evaluate   (records new events in runtime/alert_events.jsonl; drafts notifications, sends nothing)
  POST /api/analyze/alerts/rules      (create or change a rule)    POST /api/analyze/alerts/rules/<id>/delete

Everything except the rule file (config/alerts.json, or the file named by MRO_ALERTS_CONFIG) and the alert history is read-only: the pages recompute from
the proposal store and the audit log on every request."""
import csv
import html
import io
import os
import re

from .. import clock
from . import alerts, assets, metrics, pages, series
from . import runs as runs_mod

LOOKBACK = 10 ** 7
CAP_PROPOSALS = 200


def alerts_path():
    return os.environ.get("MRO_ALERTS_CONFIG") or alerts.CONFIG_PATH


def _storeroom_plant(orch):
    return {s["storeroom"]: s["plant"] for s in orch.cfg.storerooms}


def _load(orch):
    return list(orch.store.load().values()), orch.audit.read(LOOKBACK)


def _event_log(orch):
    return alerts.EventLog(os.path.join(orch.cfg.runtime_dir, "alert_events.jsonl"))


def _metrics(orch):
    props, rows = _load(orch)
    return metrics.compute(props, rows, now=clock.now(), storeroom_plant=_storeroom_plant(orch), targets=alerts.load_config(alerts_path()).get("sla_hours"))


def charts_data(orch):
    props, _ = _load(orch)
    return series.build(_metrics(orch), orch.cfg.profile.plant_name, props, _storeroom_plant(orch))


# ----------------------------------------------------------------------------------------------------------------- breakdown
def _filters(q):
    return {d: q[d] for d in metrics.DIMENSIONS if q.get(d)}


def breakdown_data(orch, q):
    props, _ = _load(orch)
    sp = _storeroom_plant(orch)
    rows, cols = q.get("rows") or "plant", (q.get("cols") or None) if "cols" in q else "type"
    measure, filt = q.get("measure") or "count", _filters(q)
    pv = metrics.pivot(props, rows, cols, measure, filt, sp)
    hits = sorted(metrics.matching(props, filt, sp), key=lambda p: p.get("created_at") or "", reverse=True)
    listing = [{"id": p["id"], "type": p["type"], "item": p.get("item"), "plant": metrics.plant_of(p, sp), "criticality": p.get("criticality") or "C", "status": p["status"],
                "value": float(p.get("value") or 0), "decision": metrics.decision_kind(p), "created_at": p.get("created_at"), "link": f"/#/proposal/{p['id']}"} for p in hits[:CAP_PROPOSALS]]
    options = {d: sorted({metrics.dimension_value(p, d, sp) for p in props}) for d in metrics.DIMENSIONS if d != "day"}
    return {"pivot": pv, "rows": series.pivot_rows(pv), "units": {"value": series.pivot_unit(measure), "timestamps": series.UNITS["timestamps"]}, "filters": filt, "proposals": listing, "matching": len(hits), "options": options, "dimensions": list(metrics.DIMENSIONS), "measures": list(metrics.MEASURES)}


def _safe_cell(v):
    """A text cell that a spreadsheet would read as a formula (= + - @, or a leading tab or carriage return) gets a leading apostrophe."""
    return "'" + v if isinstance(v, str) and v[:1] in ("=", "+", "-", "@", "\t", "\r") else v


def breakdown_csv(pv):
    out = io.StringIO()
    w = csv.writer(out, lineterminator="\n")

    def row(cells):
        w.writerow([_safe_cell(c) for c in cells])
    rows_dim, cols_dim = pv["dimension"]["rows"], pv["dimension"]["cols"]
    row([rows_dim] + (pv["cols"] + ["Total"] if cols_dim else ["Total"]))
    for r in pv["rows"]:
        row([r] + ([pv["cells"][r].get(c, 0) for c in pv["cols"]] + [pv["row_totals"][r]] if cols_dim else [pv["row_totals"][r]]))
    row(["Total"] + ([pv["col_totals"][c] for c in pv["cols"]] + [pv["total"]] if cols_dim else [pv["total"]]))
    return out.getvalue()


# ----------------------------------------------------------------------------------------------------------------- runs
def _plants_text(orch, r):
    name = orch.cfg.profile.plant_name
    a, b = r["from_plant"], r["to_plant"]
    if a and b and a != b:
        return f"{name(a)} to {name(b)}"
    return name(b or a) if (a or b) else "n/a"


def _light(orch, r):
    out = {k: v for k, v in r.items() if k not in ("steps", "calls", "reconcile", "notes")}
    out.update(steps_count=len(r["steps"]), reconcile_ok=None if r["reconcile"] is None else r["reconcile"]["ok"], plants=_plants_text(orch, r))
    return out


def runs_data(orch, q):
    props, rows = _load(orch)
    every = runs_mod.build_runs(rows, props)
    chosen = runs_mod.filter_runs(every, status=q.get("status"), type=q.get("type"), plant=q.get("plant"), dry_run=q.get("dry_run"), q=q.get("q"), since=q.get("since"), until=q.get("until"), actor=q.get("actor"))
    chosen.sort(key=lambda r: r["started_at"], reverse=True)
    name = orch.cfg.profile.plant_name
    plants = sorted({p for r in every for p in (r["from_plant"], r["to_plant"]) if p})
    facets = {"statuses": sorted({r["status"] for r in every}), "types": sorted({r["type"] for r in every if r["type"]}), "plants": [{"id": str(p), "label": name(p)} for p in plants],
              "actors": sorted({r["actor"] for r in every if r["actor"]})}
    return {"runs": [_light(orch, r) for r in chosen[:int(q.get("limit") or 500)]], "count": len(chosen), "total": len(every), "facets": facets,
            "units": {"timestamps": series.UNITS["timestamps"], "api_time": "milliseconds", "value": "USD"}}


def run_detail(orch, run_id):
    props, rows = _load(orch)
    r = next((x for x in runs_mod.build_runs(rows, props) if x["id"] == run_id), None)
    if r is None:
        return None
    p = next((x for x in props if x["id"] == r["proposal"]), None) or {}
    return {**r, "plants": _plants_text(orch, r),
            "proposal_info": {"description": p.get("description"), "status": p.get("status"), "criticality": p.get("criticality"), "decisions": p.get("decisions", [])},
            "links": {"proposal": f"/#/proposal/{r['proposal']}", "audit": f"/#/audit/{r['proposal']}", "interfaces": "/interfaces"}}


# ----------------------------------------------------------------------------------------------------------------- alerts
def alerts_data(orch):
    cfg = alerts.load_config(alerts_path())
    status = {p["id"]: p["status"] for p in orch.store.load().values()}
    history = [{**e, "proposal_status": status.get((e.get("subject") or {}).get("proposal"))} for e in _event_log(orch).history()]
    roles = sorted({(p["role"], p["title"]) for p in orch.cfg.profile.people})
    return {"rules": cfg["rules"], "sla_hours": cfg.get("sla_hours", metrics.DEFAULT_SLA_HOURS), "history": history, "roles": [{"role": r, "title": t} for r, t in roles],
            "types": list(alerts.TYPES), "severities": list(alerts.SEVERITIES), "file": "config/alerts.json", "units": {"timestamps": series.UNITS["timestamps"], "age_h": "hours"}}


def evaluate_alerts(orch):
    props, rows = _load(orch)
    events = alerts.evaluate(alerts.load_config(alerts_path())["rules"], props, rows, orch.cfg.profile, clock.now())
    fresh = _event_log(orch).record(events)
    return {"new": len(fresh), "events": events, "history_total": len(_event_log(orch).history())}


# ----------------------------------------------------------------------------------------------------------------- navigation
_NAV_STYLE = ('<div style="border-top:1px solid rgba(255,255,255,.12);margin:10px 6px 4px;padding-top:8px;color:var(--navtext);opacity:.7;font-size:11px;'
              'text-transform:uppercase;letter-spacing:.6px">Analyze</div>')


def _links(active=None):
    return _NAV_STYLE + "".join(f'<a href="{h}"{" class=active" if h == active else ""}>{html.escape(t)}</a>' for h, t in pages.NAV)


def with_nav(raw, active=None):
    """Adds the Analyze links to an integration page's navigation (and this section's stylesheet when the page belongs to it)."""
    if b"Analyze</div>" in raw:
        return raw
    raw = raw.replace(b"</nav>", _links(active).encode() + b"\n  </nav>", 1)
    if active in dict(pages.NAV):
        raw = raw.replace(b"</style>", assets.CSS.encode() + b"</style>", 1)
    return raw


def inject_nav(raw):
    """Same links for the main console page (index.html is served with them added; the file on disk is not edited)."""
    return raw.replace(b"</nav>", _links().encode() + b"\n  </nav>", 1)


# ----------------------------------------------------------------------------------------------------------------- routing
def _page(h, title, active, body, script="", status=200):
    from console import integration_views as iv  # late: this module is imported by integration_views itself
    h.send(status, iv.page(title, active, body, assets.COMMON + script), "text/html; charset=utf-8")


def handle(h, orch, path, q):
    """GET routes. Returns True when it answered."""
    if not path.startswith(("/analyze", "/api/analyze")):
        return False
    try:
        if path == "/analyze":
            h.send(302, b"", "text/plain", {"Location": "/analyze/performance"})
        elif path == "/analyze/performance":
            props, _ = _load(orch)
            m = _metrics(orch)
            pv = metrics.pivot(props, "plant", "type", "count", None, _storeroom_plant(orch))
            _page(h, "Analyze: Performance", path, pages.performance(m, orch.cfg.profile.plant_name, pv, len(_event_log(orch).history())))
        elif path == "/analyze/breakdown":
            _page(h, "Analyze: Breakdown", path, pages.breakdown(breakdown_data(orch, q), orch.cfg.profile.plant_name, q))
        elif path == "/analyze/runs":
            _page(h, "Analyze: Runs", path, pages.runs_shell(), assets.RUNS_JS)
        elif path == "/analyze/alerts":
            _page(h, "Analyze: Alerts", path, pages.alerts_shell(), assets.ALERTS_JS)
        elif path == "/api/analyze/metrics":
            h.jsend(200, {**_metrics(orch), "units": series.UNITS})
        elif path == "/api/analyze/charts":
            h.jsend(200, charts_data(orch))
        elif re.fullmatch(r"/api/analyze/charts/[\w-]+", path):
            d = charts_data(orch)
            name = path.rsplit("/", 1)[1]
            h.jsend(200, {"name": name, "as_of": d["as_of"], "units": d["units"], **d["charts"][name]}) if name in d["charts"] else h.jsend(404, {"error": "No such chart"})
        elif path == "/api/analyze/breakdown":
            d = breakdown_data(orch, q)
            if q.get("format") == "csv":
                h.send(200, breakdown_csv(d["pivot"]).encode(), "text/csv; charset=utf-8", {"Content-Disposition": 'attachment; filename="breakdown.csv"'})
            else:
                h.jsend(200, d)
        elif path == "/api/analyze/runs":
            h.jsend(200, runs_data(orch, q))
        elif re.fullmatch(r"/api/analyze/runs/[\w.-]+", path):
            d = run_detail(orch, path.rsplit("/", 1)[1])
            h.jsend(200, d) if d else h.jsend(404, {"error": "No such run"})
        elif path == "/api/analyze/alerts":
            h.jsend(200, alerts_data(orch))
        else:
            return False
    except ValueError as ex:
        if path.startswith("/api/"):
            h.jsend(400, {"error": str(ex)})
        else:
            _page(h, "Analyze", path, f'<div class="card bad"><h2>Cannot show this view</h2><p>{html.escape(str(ex))}</p><p><a href="/analyze/breakdown">Back to the breakdown</a></p></div>', status=400)
    return True


def handle_post(h, orch, path, body):
    """POST routes (alert rules and evaluation). Returns True when it answered."""
    if not path.startswith("/api/analyze/"):
        return False
    try:
        if path == "/api/analyze/alerts/evaluate":
            h.jsend(200, evaluate_alerts(orch))
        elif path == "/api/analyze/alerts/rules":
            h.jsend(200, {"rule": alerts.upsert_rule(body, orch.cfg.profile, alerts_path())})
        elif re.fullmatch(r"/api/analyze/alerts/rules/[\w-]+/delete", path):
            alerts.delete_rule(path.split("/")[-2], alerts_path())
            h.jsend(200, {"ok": True})
        else:
            return False
    except (ValueError, TypeError, AttributeError) as ex:  # a malformed body is the caller's mistake, not a server fault
        h.jsend(400, {"error": str(ex)})
    except alerts.RuleNotFound:
        h.jsend(404, {"error": "No such rule"})
    return True
