"""Analyze console pages and APIs end to end: both mocks in-process, a demo week seeded through the real orchestrator, then a forced failure that the
executor compensates. Fetches /analyze/* and /api/analyze/* from the console over HTTP. Nothing real is contacted and nothing is sent.

Run:  python -m pytest -q tests/test_analytics_views.py
"""
import json
import os
import re
import shutil
import sys
import tempfile
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS)
sys.path.insert(0, os.path.dirname(TESTS))
from test_e2e import CONSOLE, Lab  # noqa: E402

from agent import clock, demo_week  # noqa: E402
from agent.analytics import alerts  # noqa: E402


# Any <script ... src=> except the exact same-origin /assistant/assistant.js (any quoting), a stylesheet link off-origin, a CDN host or an absolute .js URL.
EXTERNAL_ASSET = re.compile(r"<script\b[^>]*?\bsrc\s*=\s*(?![\"']?/assistant/assistant\.js[\"'\s>])|<link[^>]+href=[\"']?http|cdn\.|https?://[^\"' ]+\.js", re.I)


class TestNothingExternalPattern(unittest.TestCase):
    """The page check bans any <script src=...> except the one same-origin assistant script, whatever the quoting."""

    def test_off_origin_scripts_match_in_every_quoting_style_and_the_assistant_script_does_not(self):
        for bad in ("<script src=\"https://cdn.example.com/x.js\"></script>", "<script src='https://cdn.example.com/x.js'></script>", "<script src=https://cdn.example.com/x.js></script>",
                    "<script defer src='//evil.test/a'></script>", "<SCRIPT SRC=\"/static/other.js\"></SCRIPT>", "<script src=\"/assistant/assistant.js.evil\"></script>"):
            self.assertRegex(bad, EXTERNAL_ASSET, bad)
        for ok in ("<script src=\"/assistant/assistant.js\" defer></script>", "<script src=\"/assistant/assistant.js\"></script>", "<script>var a = 1;</script>"):
            self.assertNotRegex(ok, EXTERNAL_ASSET, ok)


class AnalyzeLab(Lab):
    """Demo week seeded, console served, alert rules read from a temporary copy so no test edits config/alerts.json."""

    def setUp(self):
        super().setUp()
        self.rules_dir = tempfile.mkdtemp(prefix="alerts_cfg_")
        self.rules_path = os.path.join(self.rules_dir, "alerts.json")
        shutil.copy(alerts.CONFIG_PATH, self.rules_path)
        self._old_env = os.environ.get("MRO_ALERTS_CONFIG")
        os.environ["MRO_ALERTS_CONFIG"] = self.rules_path
        demo_week.seed(self.o)
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        self.base = f"http://127.0.0.1:{srv.server_address[1]}"

    def tearDown(self):
        clock.thaw()
        if self._old_env is None:
            os.environ.pop("MRO_ALERTS_CONFIG", None)
        else:
            os.environ["MRO_ALERTS_CONFIG"] = self._old_env
        shutil.rmtree(self.rules_dir, ignore_errors=True)
        super().tearDown()

    def get(self, path, **kw):
        return self.http.get(self.base + path, **kw)

    def post(self, path, body=None):
        return self.http.post(self.base + path, json=body or {})

    def fail_and_compensate(self):
        """Executes the open VFD proposal while mock Maximo refuses the INVUSE: SAP posts the 311, the executor reverses it."""
        p = next(x for x in self.o.proposals()["proposals"] if x["item"] == "VFD-ACS580-15" and x["type"] == "transfer" and x["status"] == "proposed")
        self.inject("create")
        self.o.approve(p["id"], "Marcus Bell", "force a failure for the compensation alert", execute=True, dry_run=False)
        return p["id"]


class TestPages(AnalyzeLab):
    def test_performance_page_has_kpis_inline_svg_charts_and_nothing_external(self):
        r = self.get("/analyze/performance")
        self.assertEqual(r.status_code, 200)
        self.assertIn("text/html", r.headers["Content-Type"])
        html = r.text
        self.assertGreaterEqual(html.count("<svg"), 5)
        self.assertIn("Executed value", html)
        self.assertIn("Auto-approve rate", html)
        self.assertIn("Pasadena Works", html)            # plant names come from the customer profile
        self.assertNotRegex(html, EXTERNAL_ASSET)
        self.assertIn('href="/analyze/breakdown"', html)  # the section's own navigation

    def test_analyze_root_redirects_to_performance(self):
        r = self.get("/analyze", allow_redirects=False)
        self.assertEqual((r.status_code, r.headers["Location"]), (302, "/analyze/performance"))

    def test_breakdown_page_pivots_with_filters(self):
        r = self.get("/analyze/breakdown?rows=plant&cols=type&measure=count&status=executed")
        self.assertEqual(r.status_code, 200)
        self.assertIn("<table", r.text)
        self.assertIn("Pasadena Works", r.text)
        self.assertIn("transfer", r.text)
        self.assertEqual(self.get("/analyze/breakdown?rows=colour").status_code, 400)

    def test_runs_and_alerts_pages_are_served(self):
        for path in ("/analyze/runs", "/analyze/alerts"):
            r = self.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertIn("<h2>", r.text)

    def test_console_navigation_links_to_the_analyze_section(self):
        for page in ("/", "/analyze/performance", "/interfaces"):
            html = self.get(page).text
            for href in ("/analyze/performance", "/analyze/breakdown", "/analyze/runs", "/analyze/alerts"):
                self.assertIn(f'href="{href}"', html, (page, href))
        self.assertIn('href="/#/value"', self.get("/analyze/runs").text)   # and the main console links are still there


class TestMetricsApi(AnalyzeLab):
    def test_value_in_performance_equals_the_value_record(self):
        m = self.get("/api/analyze/metrics").json()
        v = self.get("/api/value").json()
        self.assertEqual(m["kpis"]["executed_value"], v["totals"]["executed"]["value"])
        self.assertEqual(m["kpis"]["recommended_value"], v["totals"]["recommended"]["value"])
        self.assertGreater(m["kpis"]["executed"], 0)

    def test_metrics_cover_every_section_from_the_demo_week(self):
        m = self.get("/api/analyze/metrics").json()
        self.assertGreater(m["approvals"]["approved"], 5)
        self.assertGreater(m["approvals"]["auto_approved"], 0)
        self.assertGreater(m["cycle_times"]["detected_to_approved"]["n"], 5)
        self.assertGreaterEqual(len(m["approvals"]["rejection_reasons"]), 2)
        self.assertEqual(len(m["trend"]), 7)
        ops = {o["operation"] for o in m["integrations"]["by_operation"]}
        self.assertIn("BAPI_PO_CREATE1", ops)
        self.assertTrue(any(o.startswith("POST mxapiinvuse") for o in ops))
        self.assertEqual(set(m["integrations"]["by_system"]), {"SAP", "MAXIMO"})
        self.assertIn("1710", m["proposals"]["by_plant"])

    def test_reading_the_analytics_never_writes_to_the_audit_or_the_store(self):
        before = (len(self.o.audit.read(10 ** 7)), json.dumps(self.o.store.load(), sort_keys=True))
        for path in ("/analyze/performance", "/analyze/breakdown", "/analyze/runs", "/analyze/alerts", "/api/analyze/metrics", "/api/analyze/runs", "/api/analyze/alerts",
                     "/api/analyze/breakdown?rows=status"):
            self.assertEqual(self.get(path).status_code, 200, path)
        self.assertEqual((len(self.o.audit.read(10 ** 7)), json.dumps(self.o.store.load(), sort_keys=True)), before)


class TestBreakdownApi(AnalyzeLab):
    def test_pivot_rows_columns_and_filters(self):
        d = self.get("/api/analyze/breakdown?rows=plant&cols=type&measure=count").json()
        self.assertEqual(d["pivot"]["total"], len(self.o.proposals()["proposals"]))
        f = self.get("/api/analyze/breakdown?rows=type&measure=value&status=executed&criticality=B").json()
        self.assertEqual(set(f["pivot"]["rows"]) <= {"transfer", "requisition", "duplicate_item"}, True)
        self.assertTrue(all(p["status"] == "executed" and p["criticality"] == "B" for p in f["proposals"]))

    def test_csv_export(self):
        r = self.get("/api/analyze/breakdown?rows=plant&cols=type&format=csv")
        self.assertIn("text/csv", r.headers["Content-Type"])
        lines = r.text.strip().splitlines()
        self.assertTrue(lines[0].startswith("plant,"))
        self.assertTrue(lines[-1].startswith("Total,"))

    def test_bad_dimension_or_measure_is_a_400_with_a_message(self):
        for q in ("rows=colour", "rows=type&measure=happiness", "rows=type&cols=nope"):
            r = self.get("/api/analyze/breakdown?" + q)
            self.assertEqual(r.status_code, 400, q)
            self.assertIn("error", r.json())


class TestRunsApi(AnalyzeLab):
    def test_every_execution_in_the_audit_is_a_run(self):
        started = len([e for e in self.o.audit.read(10 ** 7) if e["event"] == "execution_started"])
        d = self.get("/api/analyze/runs").json()
        self.assertEqual(d["count"], started)
        self.assertGreater(started, 5)
        r = d["runs"][0]
        self.assertNotIn("steps", r)               # the list is light; the drawer fetches the detail
        self.assertIn("steps_count", r)

    def test_run_detail_has_steps_documents_reconciliation_and_calls(self):
        runs = self.get("/api/analyze/runs?type=transfer&status=completed").json()["runs"]
        self.assertTrue(runs)
        d = self.get("/api/analyze/runs/" + runs[0]["id"]).json()
        self.assertTrue(d["steps"])
        self.assertTrue(d["documents"])
        self.assertTrue(all(x["system"] in ("SAP", "MAXIMO") for x in d["documents"]))
        self.assertTrue(d["reconcile"]["ok"])
        self.assertTrue(d["reconcile"]["checks"])
        self.assertTrue(d["calls"])
        self.assertEqual(d["links"]["proposal"], f"/#/proposal/{d['proposal']}")
        self.assertEqual(self.get("/api/analyze/runs/P-NOPE-1").status_code, 404)

    def test_filters_narrow_the_list(self):
        allr = self.get("/api/analyze/runs").json()["runs"]
        t = self.get("/api/analyze/runs?type=duplicate_item").json()["runs"]
        self.assertTrue(t and all(r["type"] == "duplicate_item" for r in t))
        self.assertLess(len(t), len(allr))
        one = allr[0]["item"]
        self.assertTrue(all(one.lower() in json.dumps(r).lower() for r in self.get("/api/analyze/runs?q=" + one).json()["runs"]))
        self.assertEqual(self.get("/api/analyze/runs?status=compensated").json()["count"], 0)

    def test_facets_list_the_values_to_filter_on(self):
        f = self.get("/api/analyze/runs").json()["facets"]
        self.assertIn("completed", f["statuses"])
        self.assertIn({"id": "1710", "label": "Pasadena Works"}, f["plants"])


class TestAlertsApi(AnalyzeLab):
    def test_evaluate_records_events_with_drafted_notifications_and_is_idempotent(self):
        first = self.post("/api/analyze/alerts/evaluate").json()
        self.assertGreater(first["new"], 0)
        ev = first["events"][0]
        for k in ("id", "rule_id", "severity", "ts", "title", "evidence_link", "notification"):
            self.assertIn(k, ev)
        self.assertFalse(ev["notification"]["sent"])
        self.assertTrue(ev["notification"]["drafted"])
        self.assertEqual(self.post("/api/analyze/alerts/evaluate").json()["new"], 0)
        hist = self.get("/api/analyze/alerts").json()
        self.assertEqual(len(hist["history"]), len(first["events"]))
        self.assertTrue(all(not e["notification"]["sent"] for e in hist["history"]))
        self.assertTrue(os.path.exists(os.path.join(self.cfg.runtime_dir, "alert_events.jsonl")))

    def test_the_demo_weeks_unapproved_critical_items_raise_the_24h_rule(self):
        evs = self.post("/api/analyze/alerts/evaluate").json()["events"]
        crit = [e for e in evs if e["rule_id"] == "critical_unapproved"]
        self.assertTrue(crit)
        for e in crit:
            self.assertEqual(e["notification"]["to"]["role"], "maintenance_manager")
            self.assertEqual(e["notification"]["to"]["name"], "Marcus Bell")
            self.assertTrue(e["evidence_link"].startswith("/#/proposal/P-"))

    def test_a_forced_failure_is_compensated_and_raises_compensation_and_error_alerts(self):
        pid = self.fail_and_compensate()
        runs = self.get("/api/analyze/runs?status=compensated").json()["runs"]
        self.assertEqual([r["proposal"] for r in runs], [pid])
        d = self.get("/api/analyze/runs/" + runs[0]["id"]).json()
        self.assertTrue(d["compensated"])
        self.assertTrue(any(s["status"] == "compensated" for s in d["steps"]))
        evs = self.post("/api/analyze/alerts/evaluate").json()["events"]
        comp = [e for e in evs if e["rule_id"] == "compensation_fired"]
        self.assertEqual([e["subject"]["run"] for e in comp], [runs[0]["id"]])
        self.assertEqual(comp[0]["evidence_link"], f"/analyze/runs?run={runs[0]['id']}")
        m = self.get("/api/analyze/metrics").json()
        self.assertEqual(m["kpis"]["compensations"], 1)
        self.assertGreater(m["integrations"]["by_system"]["MAXIMO"]["errors"], 0)

    def test_editing_a_rule_changes_what_fires_and_validates_input(self):
        r = self.post("/api/analyze/alerts/rules", {"id": "critical_unapproved", "params": {"hours": 8760}})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["rule"]["params"]["hours"], 8760)
        self.assertEqual([e for e in self.post("/api/analyze/alerts/evaluate").json()["events"] if e["rule_id"] == "critical_unapproved"], [])
        bad = self.post("/api/analyze/alerts/rules", {"id": "critical_unapproved", "severity": "panic"})
        self.assertEqual(bad.status_code, 400)
        self.assertIn("severity", bad.json()["error"])
        self.assertEqual(json.load(open(self.rules_path))["rules"][0]["params"]["hours"], 8760)   # saved to the (temporary) rules file

    def test_create_and_delete_a_rule(self):
        new = {"id": "any_drift", "name": "Any drift", "type": "drift", "severity": "low", "notify_role": "storeroom_lead", "params": {"criticality": ["A", "B", "C"]}}
        self.assertEqual(self.post("/api/analyze/alerts/rules", new).status_code, 200)
        rules = self.get("/api/analyze/alerts").json()["rules"]
        self.assertIn("any_drift", [x["id"] for x in rules])
        evs = self.post("/api/analyze/alerts/evaluate").json()["events"]
        self.assertTrue([e for e in evs if e["rule_id"] == "any_drift"])          # the demo week has a drift proposal (criticality B)
        self.assertEqual(self.post("/api/analyze/alerts/rules/any_drift/delete").status_code, 200)
        self.assertEqual(self.post("/api/analyze/alerts/rules/any_drift/delete").status_code, 404)

    def test_malformed_rule_bodies_are_400_never_500(self):
        for body in ({"id": "critical_unapproved", "notify_role": ["maintenance_manager"]}, {"id": "critical_unapproved", "params": "oops"}, {"id": "critical_unapproved", "sent": True},
                     {"id": "critical_unapproved", "params": {"hours": 1e300}}, [], "text", 7, None):
            r = self.http.post(self.base + "/api/analyze/alerts/rules", data=json.dumps(body), headers={"Content-Type": "application/json"})
            self.assertEqual(r.status_code, 400, body)
            self.assertIn("error", r.json())
        self.assertEqual(json.load(open(self.rules_path))["rules"][0]["params"]["hours"], 24)   # nothing was persisted

    def test_an_internal_key_error_is_not_reported_as_a_missing_rule(self):
        from agent.analytics import views
        real = views.alerts.delete_rule
        views.alerts.delete_rule = lambda *a, **k: {}["boom"]
        try:
            self.assertEqual(self.post("/api/analyze/alerts/rules/any_rule/delete").status_code, 500)
        finally:
            views.alerts.delete_rule = real

    def test_csv_cells_that_start_like_formulas_are_neutralised(self):
        from agent.analytics import views
        out = views.breakdown_csv({"rows": ["=1+1", "+x", "-y", "@z", "ok"], "cols": ["@c"], "cells": {r: {"@c": 1} for r in ["=1+1", "+x", "-y", "@z", "ok"]},
                                   "row_totals": {r: 1 for r in ["=1+1", "+x", "-y", "@z", "ok"]}, "col_totals": {"@c": 5}, "total": 5, "dimension": {"rows": "=cmd", "cols": "t"}})
        cells = [c for line in out.splitlines() for c in line.split(",")]
        for c in cells:
            self.assertNotRegex(c, r"^[=+\-@]")
        self.assertIn("'=1+1", cells)
        self.assertIn("'@c", cells)

    def test_alerts_response_lists_roles_to_notify(self):
        d = self.get("/api/analyze/alerts").json()
        self.assertIn("maintenance_manager", [r["role"] for r in d["roles"]])
        self.assertEqual(d["sla_hours"]["A"], 4)


class TestChartJsonApi(AnalyzeLab):
    """The JSON a separate front end draws from: series as {x, y} points, row arrays with named fields, units stated."""

    def test_all_charts_in_one_call(self):
        d = self.get("/api/analyze/charts").json()
        self.assertEqual(self.get("/api/analyze/charts").headers["Content-Type"], "application/json")
        self.assertIn("activity_trend", d["charts"])
        for name, c in d["charts"].items():
            self.assertTrue(c["unit"] and c["title"], name)
        pts = d["charts"]["activity_trend"]["series"][0]["points"]
        self.assertEqual(len(pts), 7)
        self.assertEqual(set(pts[0]), {"x", "y"})

    def test_one_chart_by_name_and_unknown_is_404(self):
        c = self.get("/api/analyze/charts/calls_by_operation").json()
        self.assertEqual(c["name"], "calls_by_operation")
        self.assertTrue(any(r["operation"] == "BAPI_PO_CREATE1" for r in c["rows"]))
        self.assertEqual(self.get("/api/analyze/charts/nope").status_code, 404)

    def test_chart_numbers_agree_with_the_metrics_and_the_store(self):
        d = self.get("/api/analyze/charts").json()["charts"]
        m = self.get("/api/analyze/metrics").json()
        n = len(self.o.proposals()["proposals"])
        self.assertEqual(sum(r["count"] for r in d["proposals_by_status"]["rows"]), n)
        self.assertEqual(sum(r["count"] for r in d["proposals_by_plant_type"]["rows"]), n)
        self.assertEqual(sum(r["executed_value"] for r in d["value_by_category"]["rows"]), m["kpis"]["executed_value"])

    def test_breakdown_also_returns_a_long_format_row_array(self):
        d = self.get("/api/analyze/breakdown?rows=plant&cols=type").json()
        self.assertEqual(sum(r["value"] for r in d["rows"]), d["pivot"]["total"])
        self.assertEqual(set(d["rows"][0]), {"plant", "type", "value"})
        self.assertEqual(d["units"]["value"], "proposals")
        v = self.get("/api/analyze/breakdown?rows=status&measure=value").json()
        self.assertEqual(v["units"]["value"], "USD")

    def test_units_are_stated_on_metrics_runs_and_alerts(self):
        self.assertEqual(self.get("/api/analyze/metrics").json()["units"]["duration_h"], "hours")
        r = self.get("/api/analyze/runs").json()
        self.assertEqual((r["units"]["api_time"], r["units"]["timestamps"]), ("milliseconds", "ISO 8601, UTC"))
        self.assertIn("timestamps", self.get("/api/analyze/alerts").json()["units"])


if __name__ == "__main__":
    unittest.main()
