"""Analyze section (agent/analytics): metrics from the store and the audit, the runs explorer, alert rules and the SVG charts.
Pure-function tests on synthetic proposals and audit rows; the console pages are in test_analytics_views.py.

Run:  python -m pytest -q tests/test_analytics.py
"""
import datetime as dt
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, os.path.dirname(TESTS))

import json
import tempfile
import xml.etree.ElementTree as ET

from agent.analytics import alerts, charts, metrics, operations, runs, series, stats  # noqa: E402
from agent.profile import Profile  # noqa: E402


class TestStats(unittest.TestCase):
    def test_percentile_interpolates_between_ranks(self):
        self.assertEqual(stats.percentile([10, 20, 30, 40], 50), 25.0)
        self.assertEqual(stats.percentile([1, 2, 3, 4, 5, 6, 7, 8, 9, 10], 90), 9.1)
        self.assertEqual(stats.percentile([7], 95), 7.0)
        self.assertIsNone(stats.percentile([], 50))

    def test_median_ignores_input_order(self):
        self.assertEqual(stats.median([5, 1, 3]), 3.0)

    def test_parse_ts_is_always_timezone_aware(self):
        a = stats.parse_ts("2026-12-01T10:00:00+00:00")
        b = stats.parse_ts("2026-12-01T10:00:00")  # naive is read as UTC
        self.assertEqual(a, b)
        self.assertIsNotNone(b.tzinfo)
        self.assertIsNone(stats.parse_ts(None))
        self.assertIsNone(stats.parse_ts("not a date"))

    def test_hours_between(self):
        self.assertEqual(stats.hours_between("2026-12-01T10:00:00+00:00", "2026-12-01T13:30:00+00:00"), 3.5)
        self.assertIsNone(stats.hours_between(None, "2026-12-01T13:30:00+00:00"))

    def test_human_duration_picks_a_readable_unit(self):
        self.assertEqual(stats.human_hours(0.0), "0 s")
        self.assertEqual(stats.human_hours(0.5 / 60), "30 s")
        self.assertEqual(stats.human_hours(0.75), "45 min")
        self.assertEqual(stats.human_hours(3.5), "3.5 h")
        self.assertEqual(stats.human_hours(52), "2.2 d")
        self.assertEqual(stats.human_hours(None), "n/a")


def soap(fn):
    return (f'<?xml version="1.0"?><soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/"><soapenv:Body>'
            f'<urn:{fn} xmlns:urn="urn:sap-com:document:sap:rfc:functions"><X>1</X></urn:{fn}></soapenv:Body></soapenv:Envelope>')


def soap_reply(kind):
    return (f'<SOAP-ENV:Envelope><SOAP-ENV:Body><n0:BAPI_X.Response><RETURN><item><TYPE>{kind}</TYPE><ID>M3</ID></item></RETURN>'
            f'</n0:BAPI_X.Response></SOAP-ENV:Body></SOAP-ENV:Envelope>')


def http(system, method, path, status=200, ms=10, request=None, response="", ts="2026-12-01T10:00:00+00:00", **kw):
    return {"ts": ts, "event": "http", "system": system, "method": method, "path": path, "status": status, "ms": ms, "request": request, "response": response, **kw}


class TestOperations(unittest.TestCase):
    def test_soap_rfc_call_is_named_by_its_function_module(self):
        c = operations.classify(http("SAP", "POST", "/sap/bc/soap/rfc", request=soap("BAPI_PO_CREATE1"), response=soap_reply("S")))
        self.assertEqual((c["system"], c["protocol"], c["operation"], c["error"]), ("SAP", "SOAP-RFC", "BAPI_PO_CREATE1", False))

    def test_bapi_return_type_e_is_an_error_even_when_http_is_200(self):
        c = operations.classify(http("SAP", "POST", "/sap/bc/soap/rfc", request=soap("BAPI_GOODSMVT_CREATE"), response=soap_reply("E")))
        self.assertTrue(c["error"])
        self.assertEqual(c["error_kind"], "BAPI RETURN E")

    def test_http_4xx_and_5xx_are_errors(self):
        c = operations.classify(http("MAXIMO", "POST", "/maximo/api/os/mxapiinvuse", status=500))
        self.assertTrue(c["error"])
        self.assertEqual(c["error_kind"], "HTTP 500")

    def test_odata_call_is_named_by_service_and_entity_without_keys_or_query(self):
        c = operations.classify(http("SAP", "POST", "/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV/A_MaterialDocumentHeader"))
        self.assertEqual((c["protocol"], c["operation"]), ("OData", "POST API_MATERIAL_DOCUMENT_SRV/A_MaterialDocumentHeader"))
        k = operations.classify(http("SAP", "GET", "/sap/opu/odata/sap/API_MATERIAL_STOCK_SRV/A_MatlStkInAcctMod('1')"))
        self.assertEqual(k["operation"], "GET API_MATERIAL_STOCK_SRV/A_MatlStkInAcctMod")

    def test_odata_csrf_handshake_is_its_own_operation(self):
        c = operations.classify(http("SAP", "GET", "/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV/"))
        self.assertEqual(c["operation"], "GET API_MATERIAL_DOCUMENT_SRV (CSRF fetch)")

    def test_maximo_call_is_named_by_object_structure_and_method_not_record_id(self):
        a = operations.classify(http("MAXIMO", "POST", "/maximo/api/os/mxapiinvuse/1109"))
        b = operations.classify(http("MAXIMO", "POST", "/maximo/api/os/mxapiinvuse/1110"))
        self.assertEqual((a["protocol"], a["operation"]), ("REST", "POST mxapiinvuse"))
        self.assertEqual(a["operation"], b["operation"])

    def test_unknown_paths_do_not_crash(self):
        c = operations.classify(http("SAP", "GET", "/something/else"))
        self.assertEqual(c["operation"], "GET /something/else")


# ----------------------------------------------------------------------------------------------------------------- builders for runs and metrics
def T(day, hh=8, mm=0, ss=0):
    return dt.datetime(2026, 12, day, hh, mm, ss, tzinfo=dt.timezone.utc).isoformat()


def step(pid, n, code, system, status="ok", ts=None, doc=None, detail="", before=None, after=None):
    return {"ts": ts or T(1), "event": "step", "proposal": pid, "n": n, "step": code, "system": system, "action": code.title(), "status": status,
            "doc": doc, "before": before, "after": after, "detail": detail}


def run_rows(pid, day, ok=True, compensated=False, dry_run=False, actor="Luis Ortega", hh=9):
    """Audit rows of one execution: started, a SAP leg, a Maximo leg, a reconcile, finished (optionally failed and compensated)."""
    r = [{"ts": T(day, hh), "event": "execution_started", "proposal": pid, "actor": actor, "dry_run": dry_run, "attempt": 1, "type": "transfer", "item": "BRG-1", "qty": 3},
         http("SAP", "POST", "/sap/bc/soap/rfc", ms=40, request=soap("BAPI_PO_CREATE1"), response=soap_reply("S"), ts=T(day, hh), proposal=pid),
         step(pid, 1, "SAP_311", "SAP", ts=T(day, hh, 0, 1), doc={"type": "MaterialDocument 311", "number": "4900000003", "year": "2026"}),
         http("MAXIMO", "POST", "/maximo/api/os/mxapiinvuse", ms=20, ts=T(day, hh), proposal=pid),
         step(pid, 2, "MX_INVUSE_COMPLETE", "MAXIMO", ts=T(day, hh, 0, 2), doc={"type": "INVUSE", "number": "T1002", "year": None})]
    if ok:
        r.append(step(pid, 3, "RECONCILE", "AGENT", ts=T(day, hh, 0, 3), detail="Both systems moved by the same quantity."))
        r.append({"ts": T(day, hh, 0, 4), "event": "execution_finished", "proposal": pid, "status": "dry_run" if dry_run else "completed", "dry_run": dry_run})
    else:
        r.append(step(pid, 3, "RECONCILE", "AGENT", status="failed", ts=T(day, hh, 0, 3), detail="Balances disagree after posting."))
        r.append(step(pid, 4, "FAILED", "AGENT", status="failed", ts=T(day, hh, 0, 3)))
        if compensated:
            r.append(step(pid, 5, "SAP_REVERSE_311", "SAP", status="compensated", ts=T(day, hh, 0, 5), doc={"type": "MaterialDocument reversal", "number": "4900000009", "year": "2026"}))
        r.append({"ts": T(day, hh, 0, 6), "event": "execution_finished", "proposal": pid, "status": "compensated" if compensated else "failed", "dry_run": dry_run})
    return r


def proposal(pid, typ="transfer", status="proposed", crit="B", created=T(1, 6), decisions=(), value=100.0, plant="1710", to_plant=None, reconcile_ok=None, **kw):
    p = {"id": pid, "key": pid[2:], "type": typ, "status": status, "criticality": crit, "created_at": created, "item": "BRG-1", "qty": 3, "value": value,
         "scope": "intra_plant", "actionable": typ in ("transfer", "requisition", "duplicate_item"), "flags": [], "from": {"plant": plant, "storeroom": "CENTRAL", "site": "BEDFORD"},
         "to": {"plant": to_plant or plant, "storeroom": "SATELLITE", "site": "BEDFORD"}, "decisions": [dict(d) for d in decisions],
         "approval": {"required": True, "auto_approvable": False}, "execution": {"status": "none", "steps": [], "reconcile": None if reconcile_ok is None else {"ok": reconcile_ok, "checks": [{"name": "c", "ok": reconcile_ok}]}}}
    p.update(kw)
    return p


def decision(who, day, hh, kind="approve", reason="ok"):
    return {"who": who, "ts": T(day, hh), "decision": kind, "reason": reason}


class TestRuns(unittest.TestCase):
    def test_one_run_per_execution_with_steps_documents_and_timing(self):
        pid = "P-AAA"
        rows = [{"ts": T(1, 6), "event": "proposal_created", "proposal": pid}] + run_rows(pid, 1)
        rs = runs.build_runs(rows, [proposal(pid, status="executed", reconcile_ok=True)])
        self.assertEqual(len(rs), 1)
        r = rs[0]
        self.assertEqual((r["id"], r["proposal"], r["status"], r["dry_run"], r["actor"]), ("P-AAA-1", "P-AAA", "completed", False, "Luis Ortega"))
        self.assertEqual([s["step"] for s in r["steps"]], ["SAP_311", "MX_INVUSE_COMPLETE", "RECONCILE"])
        self.assertEqual([(d["system"], d["number"]) for d in r["documents"]], [("SAP", "4900000003"), ("MAXIMO", "T1002")])
        self.assertEqual((r["http"]["calls"], r["http"]["ms_total"], r["http"]["errors"]), (2, 60, 0))
        self.assertEqual([(c["system"], c["operation"], c["status"], c["ms"], c["error"]) for c in r["calls"]],
                         [("SAP", "BAPI_PO_CREATE1", 200, 40, False), ("MAXIMO", "POST mxapiinvuse", 200, 20, False)])
        self.assertTrue(r["reconcile"]["ok"])
        self.assertEqual(r["reconcile"]["checks"], [{"name": "c", "ok": True}])
        self.assertEqual(r["executed_at"], T(1, 9, 0, 2))
        self.assertEqual(r["reconciled_at"], T(1, 9, 0, 3))

    def test_a_dry_run_followed_by_a_real_run_are_two_runs_of_the_same_proposal(self):
        pid = "P-BBB"
        rows = run_rows(pid, 1, dry_run=True, hh=9) + run_rows(pid, 2, hh=10)
        rs = runs.build_runs(rows, [proposal(pid, status="executed")])
        self.assertEqual([(r["id"], r["dry_run"], r["status"]) for r in rs], [("P-BBB-1", True, "dry_run"), ("P-BBB-2", False, "completed")])

    def test_failed_reconcile_is_compensated_and_flagged(self):
        rows = run_rows("P-CCC", 1, ok=False, compensated=True)
        r = runs.build_runs(rows, [proposal("P-CCC", status="compensated")])[0]
        self.assertEqual((r["status"], r["compensated"], r["reconcile"]["ok"]), ("compensated", True, False))
        self.assertIsNone(r["reconciled_at"])

    def test_events_sorted_by_timestamp_text_may_list_steps_before_their_execution_started(self):
        """'...:00+00:00' sorts before '...:00.000+00:00', so a log re-sorted as text (the demo-week seeder does this) puts a run's steps ahead of its start."""
        rows = run_rows("P-SORT", 1)
        steps = [r for r in rows if r["event"] == "step"]
        scrambled = steps + [r for r in rows if r["event"] != "step"]
        r = runs.build_runs(scrambled, [proposal("P-SORT", status="executed")])[0]
        self.assertEqual([s["step"] for s in r["steps"]], ["SAP_311", "MX_INVUSE_COMPLETE", "RECONCILE"])
        self.assertEqual(r["status"], "completed")
        self.assertEqual(len(r["documents"]), 2)

    def test_rows_in_text_order_are_rebuilt_by_parsed_time(self):
        """Reproduced case: started .100Z, finished .900Z and a step stamped 10:00:00Z. As text '...00Z' sorts after '...00.100Z', so the step looked late."""
        pid = "P-ORD"
        rows = [{"ts": "2026-12-01T10:00:00.100Z", "event": "execution_started", "proposal": pid, "actor": "Luis Ortega", "dry_run": False, "type": "transfer", "item": "X", "qty": 1},
                {"ts": "2026-12-01T10:00:00.900Z", "event": "execution_finished", "proposal": pid, "status": "completed", "dry_run": False},
                step(pid, 1, "SAP_311", "SAP", ts="2026-12-01T10:00:00Z", doc={"type": "MaterialDocument 311", "number": "49", "year": "2026"})]
        r = runs.build_runs(rows, [proposal(pid)])[0]
        self.assertEqual([x["step"] for x in r["steps"]], ["SAP_311"])
        self.assertEqual(r["documents"][0]["number"], "49")
        self.assertEqual(r["executed_at"], "2026-12-01T10:00:00Z")

    def test_equal_timestamps_keep_their_original_order(self):
        rows = run_rows("P-EQ", 1)
        self.assertEqual([s["step"] for s in runs.build_runs(rows, [])[0]["steps"]], ["SAP_311", "MX_INVUSE_COMPLETE", "RECONCILE"])

    def test_a_start_with_no_finish_followed_by_another_start_is_closed_as_incomplete(self):
        first = run_rows("P-INC", 1)[:5]                 # started, calls, two posting steps, never finished
        second = run_rows("P-INC", 2)
        a, b = runs.build_runs(first + second, [proposal("P-INC")])
        self.assertEqual((a["status"], a["finished_at"]), ("incomplete", None))
        self.assertEqual(len(a["documents"]), 2)         # _close_steps ran: documents and the posting anchor are derived
        self.assertIsNotNone(a["executed_at"])
        self.assertEqual(b["status"], "completed")

    def test_run_without_finish_is_running(self):
        rows = run_rows("P-DDD", 1)[:3]
        self.assertEqual(runs.build_runs(rows, [])[0]["status"], "running")

    def test_http_errors_are_counted_per_run(self):
        rows = run_rows("P-EEE", 1)
        rows.insert(2, http("MAXIMO", "POST", "/maximo/api/os/mxapiinvuse", status=500, ms=5, proposal="P-EEE", ts=T(1, 9)))
        self.assertEqual(runs.build_runs(rows, [])[0]["http"]["errors"], 1)

    def test_filters(self):
        rs = (runs.build_runs(run_rows("P-A", 1) + run_rows("P-B", 2, ok=False, compensated=True, dry_run=False), [proposal("P-A", plant="1710"), proposal("P-B", plant="1720")]))
        self.assertEqual([r["proposal"] for r in runs.filter_runs(rs, status="compensated")], ["P-B"])
        self.assertEqual([r["proposal"] for r in runs.filter_runs(rs, plant="1710")], ["P-A"])
        self.assertEqual([r["proposal"] for r in runs.filter_runs(rs, q="p-b")], ["P-B"])
        self.assertEqual([r["proposal"] for r in runs.filter_runs(rs, since=T(2, 0))], ["P-B"])
        self.assertEqual(len(runs.filter_runs(rs, dry_run="0")), 2)
        self.assertEqual(len(runs.filter_runs(rs)), 2)


def executed(pid, day_approved=1, hh_created=6, hh_approved=8, hh_run=9, crit="B", value=100.0, **kw):
    """A proposal approved and executed by a person, with the audit rows of its run."""
    p = proposal(pid, status="executed", crit=crit, created=T(day_approved, hh_created), value=value, reconcile_ok=True,
                 decisions=[decision("Luis Ortega", day_approved, hh_approved)], **kw)
    return p, run_rows(pid, day_approved, hh=hh_run)


NOW = dt.datetime(2026, 12, 3, 12, 0, tzinfo=dt.timezone.utc)


class TestMetrics(unittest.TestCase):
    def compute(self, props, rows=(), **kw):
        return metrics.compute(props, list(rows), now=NOW, **kw)

    def test_proposals_counted_by_type_plant_criticality_and_status(self):
        props = [proposal("P-1", plant="1710"), proposal("P-2", plant="1720", crit="A"), proposal("P-3", typ="requisition", status="executed", plant="1720"),
                 proposal("P-4", typ="duplicate_item", plant="1710")]
        props[3]["from"] = props[3]["to"] = None
        props[3]["evidence"] = {"duplicate": {"items": [{"stock": [{"storeroom": "CENTRAL"}]}]}}
        m = self.compute(props, storeroom_plant={"CENTRAL": "1710"})
        self.assertEqual(m["proposals"]["by_type"], {"transfer": 2, "requisition": 1, "duplicate_item": 1})
        self.assertEqual(m["proposals"]["by_plant"], {"1710": 2, "1720": 2})   # the merge is placed by the storeroom of its stock
        self.assertEqual(m["proposals"]["by_criticality"], {"A": 1, "B": 3})
        self.assertEqual(m["proposals"]["by_status"], {"proposed": 3, "executed": 1})

    def test_cycle_times_report_median_and_p90_per_stage(self):
        a, ra = executed("P-A", hh_created=6, hh_approved=8, hh_run=9)    # detected -> approved 2 h
        b, rb = executed("P-B", hh_created=2, hh_approved=6, hh_run=10)   # 4 h
        m = self.compute([a, b], ra + rb)
        ct = m["cycle_times"]["detected_to_approved"]
        self.assertEqual((ct["n"], ct["median_h"], ct["p90_h"]), (2, 3.0, 3.8))
        self.assertEqual(ct["median_label"], "3 h")
        self.assertEqual(m["cycle_times"]["approved_to_executed"]["n"], 2)
        self.assertAlmostEqual(m["cycle_times"]["approved_to_executed"]["median_h"], 2.5, delta=0.01)   # 1 h and 4 h between approval and the last posting
        self.assertEqual(m["cycle_times"]["detected_to_reconciled"]["n"], 2)

    def test_dry_runs_do_not_enter_cycle_times(self):
        p = proposal("P-D", status="dry_run_done", decisions=[decision("Luis Ortega", 1, 8)])
        m = self.compute([p], run_rows("P-D", 1, dry_run=True))
        self.assertEqual(m["cycle_times"]["detected_to_reconciled"]["n"], 0)
        self.assertIsNone(m["cycle_times"]["detected_to_reconciled"]["median_h"])

    def test_auto_approve_rate_counts_policy_approvals_among_approved(self):
        props = [proposal("P-1", status="executed", decisions=[decision("policy:auto-approve", 1, 6)]),
                 proposal("P-2", status="executed", decisions=[decision("Luis Ortega", 1, 8)]),
                 proposal("P-3", status="approved", decisions=[decision("Tom Brennan", 1, 8)]),
                 proposal("P-4", status="rejected", decisions=[decision("Luis Ortega", 1, 9, "reject", "Rejected: hold for MOC-4471 review")]),
                 proposal("P-5")]
        a = self.compute(props)["approvals"]
        self.assertEqual((a["approved"], a["auto_approved"], a["human_approved"], a["rejected"]), (3, 1, 2, 1))
        self.assertAlmostEqual(a["auto_approve_rate"], 33.3, places=1)

    def test_human_approval_sla_is_measured_per_criticality_against_its_target(self):
        props = [proposal("P-1", crit="A", created=T(1, 6), decisions=[decision("Marcus Bell", 1, 8)]),     # 2 h, target 4 h: met
                 proposal("P-2", crit="A", created=T(1, 6), decisions=[decision("Marcus Bell", 1, 14)]),    # 8 h: missed
                 proposal("P-3", crit="B", created=T(1, 6), decisions=[decision("policy:auto-approve", 1, 6)])]  # policy is not a human decision
        sla = self.compute(props, targets={"A": 4, "B": 24, "C": 72})["approvals"]["sla"]
        self.assertEqual(sla["overall"]["n"], 2)
        self.assertEqual(sla["by_criticality"]["A"]["target_h"], 4)
        self.assertEqual(sla["by_criticality"]["A"]["within_target_pct"], 50.0)
        self.assertNotIn("B", sla["by_criticality"])

    def test_awaiting_decision_counts_open_actionable_proposals_and_sla_breaches(self):
        props = [proposal("P-1", crit="A", created=T(1, 6)),               # 54 h old at NOW, target 4 h: breaching
                 proposal("P-2", crit="C", created=T(3, 6)),               # 6 h old, target 72 h
                 proposal("P-3", typ="eo_review", crit="A", created=T(1, 6))]  # informational: nothing to decide
        w = self.compute(props)["approvals"]["awaiting"]
        self.assertEqual((w["count"], w["breaching_sla"], w["oldest_h"]), (2, 1, 54.0))

    def test_rejection_reasons_are_grouped_into_categories_with_examples(self):
        props = [proposal(f"P-{i}", status="rejected", decisions=[decision("Luis Ortega", 1, 9, "reject", r)])
                 for i, r in enumerate(["Rejected: hold for MOC-4471 review", "Rejected: recount the Main Stores bin first, SAP shows 12", "Hold until the review is done"])]
        rr = self.compute(props)["approvals"]["rejection_reasons"]
        self.assertEqual([(r["category"], r["count"]) for r in rr], [("On hold pending review", 2), ("Stock count to verify", 1)])
        self.assertEqual(rr[0]["examples"][0]["proposal"], "P-0")

    def test_executed_versus_recommended_value_by_category(self):
        a, ra = executed("P-A", value=100.0)
        props = [a, proposal("P-B", value=50.0), proposal("P-C", status="rejected", value=25.0)]
        v = self.compute(props, ra)["value"]
        pa = v["categories"]["purchases_avoided"]
        self.assertEqual((pa["recommended"]["value"], pa["executed"]["value"]), (175.0, 100.0))
        self.assertEqual(v["totals"]["executed"]["value"], 100.0)

    def test_call_counts_latency_percentiles_and_error_rate_by_operation(self):
        rows = [http("SAP", "POST", "/sap/bc/soap/rfc", ms=ms, request=soap("BAPI_PO_CREATE1"), response=soap_reply("E" if i == 3 else "S")) for i, ms in enumerate([10, 20, 30, 100])]
        rows += [http("MAXIMO", "GET", "/maximo/api/os/mxapiinventory", ms=5), http("MAXIMO", "GET", "/maximo/api/os/mxapiinventory", ms=7, status=500)]
        ig = self.compute([], rows)["integrations"]
        po = next(o for o in ig["by_operation"] if o["operation"] == "BAPI_PO_CREATE1")
        self.assertEqual((po["system"], po["calls"], po["errors"], po["error_rate_pct"], po["p50_ms"], po["p95_ms"]), ("SAP", 4, 1, 25.0, 25.0, 89.5))
        self.assertEqual(ig["by_system"]["SAP"]["calls"], 4)
        self.assertEqual((ig["by_system"]["MAXIMO"]["calls"], ig["by_system"]["MAXIMO"]["error_rate_pct"]), (2, 50.0))
        self.assertEqual(ig["total"]["calls"], 6)
        self.assertEqual(ig["by_operation"][0]["operation"], "BAPI_PO_CREATE1")   # busiest first

    def test_drift_incidents_are_drift_proposals_and_failed_reconciliations(self):
        drift = proposal("P-DR", typ="reconciliation_drift", status="blocked", crit="A", created=T(2, 6), summary="VLV-1 at CENTRAL: Maximo 5 vs SAP 3.")
        bad = proposal("P-BAD", status="compensated", crit="B")
        inc = self.compute([drift, bad], run_rows("P-BAD", 2, ok=False, compensated=True))
        kinds = sorted((i["proposal"], i["kind"]) for i in inc["incidents"]["drift"])
        self.assertEqual(kinds, [("P-BAD", "reconcile failed"), ("P-DR", "stock drift")])
        self.assertEqual(inc["incidents"]["compensations"][0]["proposal"], "P-BAD")
        self.assertEqual(inc["kpis"]["drift_incidents"], 2)
        self.assertEqual(inc["kpis"]["compensations"], 1)

    def test_trend_has_one_point_per_day_for_at_least_a_week(self):
        a, ra = executed("P-A", day_approved=1, value=100.0)
        m = self.compute([a, proposal("P-B", created=T(2, 6))], ra)
        t = m["trend"]
        self.assertEqual(len(t), 7)
        self.assertEqual(t[-1]["date"], "2026-12-03")
        day1 = next(d for d in t if d["date"] == "2026-12-01")
        self.assertEqual((day1["detected"], day1["approved"], day1["executed"], day1["executed_value"]), (1, 1, 1, 100.0))
        self.assertEqual(next(d for d in t if d["date"] == "2026-12-02")["detected"], 1)
        self.assertEqual(day1["calls"], 2)

    def test_kpis_summarise_the_week(self):
        a, ra = executed("P-A", value=100.0)
        k = self.compute([a, proposal("P-B", value=60.0)], ra)["kpis"]
        self.assertEqual((k["proposals"], k["actionable"], k["executed"]), (2, 2, 1))
        self.assertEqual((k["executed_value"], k["recommended_value"]), (100.0, 160.0))

    def test_empty_inputs_produce_a_complete_zeroed_structure(self):
        m = self.compute([])
        for key in ("kpis", "proposals", "cycle_times", "approvals", "value", "integrations", "incidents", "trend"):
            self.assertIn(key, m)
        self.assertEqual(m["kpis"]["proposals"], 0)
        self.assertIsNone(m["approvals"]["auto_approve_rate"])


class TestPivot(unittest.TestCase):
    PROPS = [proposal("P-1", plant="1710", value=100.0), proposal("P-2", plant="1710", crit="A", value=50.0),
             proposal("P-3", plant="1720", status="executed", value=30.0, reconcile_ok=True), proposal("P-4", typ="requisition", plant="1720", value=70.0)]

    def test_pivot_counts_rows_by_columns_with_totals(self):
        pv = metrics.pivot(self.PROPS, rows="plant", cols="type")
        self.assertEqual(pv["rows"], ["1710", "1720"])
        self.assertEqual(pv["cols"], ["requisition", "transfer"])
        self.assertEqual(pv["cells"]["1720"]["transfer"], 1)
        self.assertEqual(pv["cells"]["1710"].get("requisition", 0), 0)
        self.assertEqual((pv["row_totals"]["1710"], pv["col_totals"]["transfer"], pv["total"]), (2, 3, 4))

    def test_pivot_sums_value_and_applies_filters(self):
        pv = metrics.pivot(self.PROPS, rows="criticality", cols=None, measure="value", filters={"plant": ["1710"]})
        self.assertEqual(pv["cells"], {"A": {"all": 50.0}, "B": {"all": 100.0}})
        self.assertEqual(pv["total"], 150.0)

    def test_executed_value_measure_counts_only_reconciled_outcomes(self):
        pv = metrics.pivot(self.PROPS, rows="status", measure="executed_value")
        self.assertEqual(pv["total"], 30.0)

    def test_unknown_dimension_is_rejected(self):
        with self.assertRaises(ValueError):
            metrics.pivot(self.PROPS, rows="colour")


# ----------------------------------------------------------------------------------------------------------------- alerts
PROFILE = Profile()


def rule(rid, typ, **params):
    return {"id": rid, "name": rid.replace("_", " "), "type": typ, "enabled": True, "severity": "high", "notify_role": "maintenance_manager", "params": params}


class TestAlertRules(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="alerts_")
        self.path = os.path.join(self.dir, "alerts.json")

    def test_shipped_rules_load_and_validate(self):
        cfg = alerts.load_config()
        ids = {r["id"] for r in cfg["rules"]}
        self.assertTrue({"critical_unapproved", "sap_error_rate", "drift_critical", "compensation_fired"} <= ids)
        for r in cfg["rules"]:
            alerts.validate_rule(r, PROFILE)
        self.assertEqual(cfg["sla_hours"]["A"], 4)

    def test_validation_rejects_bad_rules(self):
        for bad in [rule("x y", "unapproved_age", hours=1), rule("ok", "nonsense"), {**rule("ok", "unapproved_age", hours=-3)}, rule("ok", "error_rate", system="SAP", threshold_pct=150, window_minutes=60),
                    {**rule("ok", "drift", criticality=["Z"])}, {**rule("ok", "drift", criticality=["A"]), "severity": "panic"}, {**rule("ok", "drift", criticality=["A"]), "notify_role": "wizard"}]:
            with self.assertRaises(ValueError, msg=bad):
                alerts.validate_rule(bad, PROFILE)

    def test_wrong_typed_fields_and_non_dict_bodies_are_value_errors_not_crashes(self):
        base = rule("ok", "drift", criticality=["A"])
        for bad in [{**base, "notify_role": ["maintenance_manager"]}, {**base, "params": "oops"}, {**base, "name": 5}, {**base, "enabled": "yes"}, {**base, "id": 7},
                    {**base, "severity": ["high"]}, {**base, "type": {"a": 1}}, {**base, "params": {"criticality": "A"}}, {**base, "params": {"criticality": [["A"]]}},
                    [], "x", None, 3]:
            with self.assertRaises(ValueError, msg=bad):
                alerts.validate_rule(bad, PROFILE)
        with self.assertRaises(ValueError):
            alerts.upsert_rule(["not", "a", "dict"], PROFILE, self.path)

    def test_numbers_must_be_finite_and_inside_sane_bounds(self):
        ok = dict(system="SAP", threshold_pct=5, window_minutes=60, min_calls=5)
        for key, bad in [("threshold_pct", float("nan")), ("threshold_pct", float("inf")), ("threshold_pct", -1), ("window_minutes", 1e300), ("window_minutes", 1441), ("min_calls", 1e300), ("min_calls", 0)]:
            with self.assertRaises(ValueError, msg=(key, bad)):
                alerts.validate_rule(rule("x1", "error_rate", **{**ok, key: bad}), PROFILE)
        for bad in (float("nan"), float("inf"), 1e300, 8761, 0, -5):
            with self.assertRaises(ValueError, msg=bad):
                alerts.validate_rule(rule("x1", "unapproved_age", criticality=["A"], hours=bad), PROFILE)
        alerts.validate_rule(rule("x1", "unapproved_age", criticality=["A"], hours=8760), PROFILE)

    def test_unknown_fields_are_rejected_so_nothing_like_sent_true_is_persisted(self):
        alerts.save_config({"sla_hours": {"A": 4}, "rules": [rule("critical_unapproved", "unapproved_age", criticality=["A"], hours=24)]}, self.path)
        for change in [{"id": "critical_unapproved", "sent": True}, {"id": "critical_unapproved", "notification": {"sent": True}},
                       {"id": "critical_unapproved", "params": {"hours": 5, "sent": True}}, {"id": "critical_unapproved", "params": {"threshold_pct": 5}}]:
            with self.assertRaises(ValueError, msg=change):
                alerts.upsert_rule(change, PROFILE, self.path)
        self.assertNotIn("sent", json.dumps(alerts.load_config(self.path)))
        with self.assertRaises(ValueError):
            alerts.validate_rule({**rule("ok", "drift", criticality=["A"]), "extra": 1}, PROFILE)

    def test_upsert_changes_a_rule_and_survives_a_reload(self):
        base = {"sla_hours": {"A": 4}, "rules": [rule("critical_unapproved", "unapproved_age", criticality=["A"], hours=24)]}
        alerts.save_config(base, self.path)
        alerts.upsert_rule({"id": "critical_unapproved", "params": {"hours": 12}, "severity": "critical", "enabled": False}, PROFILE, self.path)
        r = alerts.load_config(self.path)["rules"][0]
        self.assertEqual((r["params"], r["severity"], r["enabled"]), ({"criticality": ["A"], "hours": 12}, "critical", False))
        alerts.upsert_rule(rule("new_drift", "drift", criticality=["A", "B"]), PROFILE, self.path)
        self.assertEqual([x["id"] for x in alerts.load_config(self.path)["rules"]], ["critical_unapproved", "new_drift"])
        alerts.delete_rule("new_drift", self.path)
        self.assertEqual([x["id"] for x in alerts.load_config(self.path)["rules"]], ["critical_unapproved"])
        with self.assertRaises(ValueError):
            alerts.upsert_rule({"id": "critical_unapproved", "params": {"hours": 0}}, PROFILE, self.path)
        with self.assertRaises(alerts.RuleNotFound):
            alerts.delete_rule("ghost", self.path)
        self.assertFalse(issubclass(alerts.RuleNotFound, KeyError))   # an internal KeyError must never read as "no such rule"


class TestAlertEvaluation(unittest.TestCase):
    def ev(self, rules, props=(), rows=(), now=NOW):
        return alerts.evaluate(rules, list(props), list(rows), PROFILE, now)

    def test_critical_shortage_unapproved_for_more_than_24h_raises_one_event_with_a_draft_to_the_maintenance_manager(self):
        old = proposal("P-OLD", crit="A", created=T(1, 6))                       # 54 h at NOW
        fresh = proposal("P-NEW", crit="A", created=T(3, 6))                     # 6 h
        done = proposal("P-OK", crit="A", created=T(1, 6), status="approved", decisions=[decision("Marcus Bell", 1, 8)])
        low = proposal("P-LOW", crit="C", created=T(1, 6))
        evs = self.ev([rule("critical_unapproved", "unapproved_age", criticality=["A"], hours=24)], [old, fresh, done, low])
        self.assertEqual([e["subject"]["proposal"] for e in evs], ["P-OLD"])
        e = evs[0]
        self.assertEqual((e["rule_id"], e["severity"], e["ts"]), ("critical_unapproved", "high", T(2, 6)))   # crossed 24 h at created + 24 h
        self.assertEqual(e["evidence_link"], "/#/proposal/P-OLD")
        n = e["notification"]
        self.assertEqual((n["to"]["name"], n["to"]["role"], n["sent"], n["drafted"]), ("Marcus Bell", "maintenance_manager", False, True))
        self.assertIn("marcus.bell@", n["to"]["email"])
        self.assertIn("P-OLD", n["body"])
        self.assertIn("/#/proposal/P-OLD", n["body"])

    def test_the_limit_is_inclusive_in_alerts_and_in_metrics(self):
        """A proposal exactly at the limit has breached it, in the alert rule and in the awaiting-SLA count alike."""
        p = proposal("P-EDGE", crit="A", created=T(3, 8))      # exactly 4 h old at NOW (12:00), target 4 h
        self.assertEqual(len(self.ev([rule("critical_unapproved", "unapproved_age", criticality=["A"], hours=4)], [p])), 1)
        self.assertEqual(metrics.compute([p], [], now=NOW)["approvals"]["awaiting"]["breaching_sla"], 1)
        d = proposal("P-DEC", crit="A", created=T(3, 6), decisions=[decision("Marcus Bell", 3, 10)])     # decided at exactly 4 h
        self.assertEqual(metrics.compute([d], [], now=NOW)["approvals"]["sla"]["by_criticality"]["A"]["within_target_pct"], 0.0)

    def test_the_title_survives_a_proposal_without_criticality(self):
        p = proposal("P-NC", created=T(1, 6))
        del p["criticality"]
        r = rule("u", "unapproved_age", criticality=["C"], hours=1)
        self.assertEqual(len(self.ev([r], [p])), 1)
        self.assertIn("Criticality C", self.ev([r], [p])[0]["title"])

    def test_disabled_rules_raise_nothing(self):
        r = rule("critical_unapproved", "unapproved_age", criticality=["A"], hours=24)
        r["enabled"] = False
        self.assertEqual(self.ev([r], [proposal("P-OLD", crit="A", created=T(1, 6))]), [])

    def test_sap_error_rate_over_threshold_in_an_hour_window(self):
        bad = [http("SAP", "POST", "/sap/bc/soap/rfc", request=soap("BAPI_PO_CREATE1"), response=soap_reply("E" if i < 2 else "S"), ts=T(1, 10, i)) for i in range(10)]    # 20% in the 10:00 hour
        fine = [http("SAP", "POST", "/sap/bc/soap/rfc", request=soap("BAPI_PO_CREATE1"), response=soap_reply("S"), ts=T(1, 11, i)) for i in range(10)]
        quiet = [http("SAP", "POST", "/sap/bc/soap/rfc", request=soap("BAPI_X"), response=soap_reply("E"), ts=T(1, 12))]   # 100% but one call: below min_calls
        mx = [http("MAXIMO", "GET", "/maximo/api/os/mxapiitem", status=500, ts=T(1, 10, i)) for i in range(10)]               # other system
        r = rule("sap_error_rate", "error_rate", system="SAP", threshold_pct=5, window_minutes=60, min_calls=5)
        evs = self.ev([r], rows=bad + fine + quiet + mx)
        self.assertEqual(len(evs), 1)
        e = evs[0]
        self.assertEqual(e["ts"], T(1, 11))   # the end of the window that breached
        self.assertEqual((e["evidence"]["calls"], e["evidence"]["errors"], e["evidence"]["error_rate_pct"]), (10, 2, 20.0))
        self.assertEqual(e["evidence"]["top_operations"][0]["operation"], "BAPI_PO_CREATE1")
        self.assertIn("20.0%", e["title"])

    def test_error_rate_event_links_to_the_run_the_failing_call_belonged_to(self):
        rows = run_rows("P-RUN", 1)
        rows.insert(2, http("SAP", "POST", "/sap/bc/soap/rfc", request=soap("BAPI_GOODSMVT_CREATE"), response=soap_reply("E"), ts=T(1, 9), proposal="P-RUN"))
        r = rule("sap_error_rate", "error_rate", system="SAP", threshold_pct=5, window_minutes=60, min_calls=2)
        e = self.ev([r], [proposal("P-RUN")], rows)[0]
        self.assertEqual(e["evidence_link"], "/analyze/runs?run=P-RUN-1")

    def test_drift_on_a_critical_item_but_not_on_a_routine_one(self):
        a = proposal("P-DA", typ="reconciliation_drift", status="blocked", crit="A", created=T(2, 6), summary="VLV-1: Maximo 5 vs SAP 3")
        b = proposal("P-DB", typ="reconciliation_drift", status="blocked", crit="B", created=T(2, 6))
        evs = self.ev([rule("drift_critical", "drift", criticality=["A"])], [a, b])
        self.assertEqual([e["subject"]["proposal"] for e in evs], ["P-DA"])
        self.assertIn("Maximo 5 vs SAP 3", evs[0]["detail"])
        self.assertEqual(evs[0]["notification"]["to"]["role"], "maintenance_manager")

    def test_a_failed_reconciliation_on_a_critical_item_is_drift_too_and_links_to_its_run(self):
        p = proposal("P-RF", status="compensated", crit="A")
        evs = self.ev([rule("drift_critical", "drift", criticality=["A"])], [p], run_rows("P-RF", 2, ok=False, compensated=True))
        self.assertEqual((evs[0]["evidence_link"], evs[0]["subject"]["run"]), ("/analyze/runs?run=P-RF-1", "P-RF-1"))

    def test_compensation_fired_raises_an_event_per_compensated_run(self):
        evs = self.ev([rule("compensation_fired", "compensation", criticality=[])], [proposal("P-C1"), proposal("P-C2")],
                      run_rows("P-C1", 1, ok=False, compensated=True) + run_rows("P-C2", 2))
        self.assertEqual([e["subject"]["run"] for e in evs], ["P-C1-1"])
        self.assertIn("SAP_REVERSE_311", evs[0]["detail"])

    def test_events_are_deterministic_so_a_second_evaluation_adds_nothing(self):
        rules = [rule("critical_unapproved", "unapproved_age", criticality=["A"], hours=24)]
        props = [proposal("P-OLD", crit="A", created=T(1, 6))]
        self.assertEqual(self.ev(rules, props)[0]["id"], self.ev(rules, props)[0]["id"])

    def test_notification_goes_to_the_role_at_the_proposals_site_and_is_a_draft_only(self):
        r = rule("critical_unapproved", "unapproved_age", criticality=["A"], hours=1)
        r["notify_role"] = "storeroom_lead"
        n = self.ev([r], [proposal("P-1", crit="A", created=T(1, 6))])[0]["notification"]
        self.assertEqual(n["to"]["name"], "Luis Ortega")
        self.assertFalse(n["sent"])
        self.assertIn("draft", n["subject"].lower() + n["body"].lower())


class TestEventLog(unittest.TestCase):
    def test_recording_is_idempotent_and_history_is_newest_first(self):
        d = tempfile.mkdtemp(prefix="alog_")
        log = alerts.EventLog(os.path.join(d, "alert_events.jsonl"))
        rules = [rule("critical_unapproved", "unapproved_age", criticality=["A"], hours=24)]
        props = [proposal("P-1", crit="A", created=T(1, 6)), proposal("P-2", crit="A", created=T(1, 8))]
        evs = alerts.evaluate(rules, props, [], PROFILE, NOW)
        self.assertEqual(len(log.record(evs)), 2)
        self.assertEqual(log.record(evs), [])            # nothing new the second time
        self.assertEqual([e["subject"]["proposal"] for e in log.history()], ["P-2", "P-1"])
        self.assertEqual(len(log.history(limit=1)), 1)
        self.assertEqual(alerts.EventLog(os.path.join(d, "missing.jsonl")).history(), [])


# ----------------------------------------------------------------------------------------------------------------- charts
def svg_root(markup):
    """Charts must be well-formed XML with an svg root and nothing that loads from outside."""
    root = ET.fromstring(markup)
    assert root.tag.endswith("svg"), root.tag
    return root


def texts(root):
    return [t.text for t in root.iter() if t.tag.endswith("text") and t.text]


class TestCharts(unittest.TestCase):
    def test_nice_ticks_cover_the_maximum_with_round_steps(self):
        self.assertEqual(charts.nice_ticks(0), [0, 1])
        self.assertEqual(charts.nice_ticks(7)[-1] >= 7, True)
        self.assertEqual(charts.nice_ticks(940), [0, 200, 400, 600, 800, 1000])
        self.assertEqual(charts.nice_ticks(3), [0, 1, 2, 3, 4])

    def test_line_chart_has_a_polyline_per_series_axis_labels_and_a_legend(self):
        svg = charts.line_chart(["Mon", "Tue", "Wed"], [{"name": "Detected", "values": [2, 5, 3]}, {"name": "Executed", "values": [0, 1, 2]}], y_title="proposals")
        root = svg_root(svg)
        self.assertEqual(len([e for e in root.iter() if e.tag.endswith("polyline")]), 2)
        t = texts(root)
        for want in ("Mon", "Wed", "Detected", "Executed", "proposals"):
            self.assertIn(want, t)
        self.assertIn("viewBox", root.attrib)
        self.assertEqual(root.attrib["role"], "img")
        self.assertTrue(root.attrib["aria-label"])

    def test_line_chart_points_carry_tooltips_with_the_value(self):
        root = svg_root(charts.line_chart(["Mon", "Tue"], [{"name": "Detected", "values": [2, 5]}]))
        titles = [e.text for e in root.iter() if e.tag.endswith("title")]
        self.assertIn("Detected, Tue: 5", titles)

    def test_bar_chart_orders_as_given_and_labels_values(self):
        root = svg_root(charts.bar_chart([("Pasadena Works", 12), ("Geismar Works", 3)], value_fmt="{:,.0f}"))
        t = texts(root)
        self.assertLess(t.index("Pasadena Works"), t.index("Geismar Works"))
        self.assertIn("12", t)
        rects = [e for e in root.iter() if e.tag.endswith("rect") and e.attrib.get("class") == "bar"]
        self.assertEqual(len(rects), 2)
        self.assertGreater(float(rects[0].attrib["width"]), float(rects[1].attrib["width"]))

    def test_stacked_bars_have_one_rect_per_nonzero_segment_and_a_legend(self):
        root = svg_root(charts.stacked_bar_chart(["1710", "1720"], [{"name": "transfer", "values": [4, 2]}, {"name": "requisition", "values": [1, 0]}]))
        segs = [e for e in root.iter() if e.tag.endswith("rect") and e.attrib.get("class") == "seg"]
        self.assertEqual(len(segs), 3)
        self.assertIn("requisition", texts(root))

    def test_compare_bars_draws_recommended_and_executed_per_row(self):
        root = svg_root(charts.compare_bars([("Purchases avoided", 1000.0, 400.0)], value_fmt="${:,.0f}"))
        t = texts(root)
        self.assertIn("$1,000", t)
        self.assertIn("$400", t)
        self.assertIn("Recommended", t)
        self.assertIn("Executed", t)

    def test_sparkline_is_small_and_handles_a_flat_series(self):
        root = svg_root(charts.sparkline([3, 3, 3]))
        self.assertEqual(len([e for e in root.iter() if e.tag.endswith("polyline")]), 1)

    def test_labels_are_escaped(self):
        svg = charts.bar_chart([("<script>alert(1)</script> & co", 1)])
        self.assertNotIn("<script>", svg)
        svg_root(svg)

    def test_empty_data_renders_a_message_instead_of_failing(self):
        for svg in (charts.line_chart([], []), charts.bar_chart([]), charts.stacked_bar_chart([], []), charts.compare_bars([])):
            self.assertIn("No data", " ".join(texts(svg_root(svg))))

    def test_nothing_in_a_chart_loads_from_outside_the_page(self):
        svg = charts.line_chart(["a", "b"], [{"name": "x", "values": [1, 2]}])
        for banned in ("<image", "<script", "href=", "<foreignObject", "@import"):
            self.assertNotIn(banned, svg)


# ----------------------------------------------------------------------------------------------------------------- chart-ready JSON
class TestSeries(unittest.TestCase):
    def build(self):
        a, ra = executed("P-A", value=100.0, plant="1710")
        b = proposal("P-B", plant="1720", crit="A", value=60.0)
        rows = ra + [http("SAP", "POST", "/sap/bc/soap/rfc", ms=30, request=soap("BAPI_X"), response=soap_reply("E"), ts=T(2, 9))]
        m = metrics.compute([a, b], rows, now=NOW)
        return series.build(m, lambda p: {"1710": "Pasadena Works", "1720": "Geismar Works"}.get(p, p), [a, b])

    def test_every_chart_states_its_title_and_unit(self):
        d = self.build()
        for name in ("activity_trend", "executed_value_trend", "api_calls_trend", "proposals_by_plant_type", "proposals_by_criticality", "proposals_by_status", "value_by_category",
                     "cycle_times", "approval_sla", "rejection_reasons", "calls_by_operation", "calls_by_system"):
            c = d["charts"][name]
            self.assertTrue(c["title"] and c["unit"], name)
            self.assertTrue(("series" in c) != ("rows" in c), name)

    def test_trend_series_are_lists_of_x_y_points_over_dates(self):
        c = self.build()["charts"]["activity_trend"]
        self.assertEqual(c["x"], "date")
        det = next(s for s in c["series"] if s["name"] == "detected")
        self.assertEqual(len(det["points"]), 7)
        self.assertEqual(det["points"][0].keys(), {"x", "y"})
        self.assertEqual(next(p["y"] for p in det["points"] if p["x"] == "2026-12-01"), 2)   # both proposals were created that day
        v = self.build()["charts"]["executed_value_trend"]
        self.assertEqual(v["unit"], "USD")
        self.assertEqual(next(p["y"] for p in v["series"][0]["points"] if p["x"] == "2026-12-01"), 100.0)

    def test_breakdowns_are_row_arrays_with_named_fields(self):
        c = self.build()["charts"]
        self.assertIn({"plant": "1710", "plant_name": "Pasadena Works", "type": "transfer", "count": 1}, c["proposals_by_plant_type"]["rows"])
        self.assertEqual(sorted(r["criticality"] for r in c["proposals_by_criticality"]["rows"]), ["A", "B"])
        cat = next(r for r in c["value_by_category"]["rows"] if r["category"] == "purchases_avoided")
        self.assertEqual((cat["recommended_value"], cat["executed_value"], cat["executed_count"]), (100.0, 100.0, 1))
        ops = c["calls_by_operation"]["rows"]
        self.assertTrue({"system", "protocol", "operation", "calls", "errors", "error_rate_pct", "p50_ms", "p95_ms"} <= ops[0].keys())
        self.assertEqual(c["calls_by_operation"]["unit"], "calls, % and milliseconds (columns end in _pct or _ms)")
        ct = c["cycle_times"]["rows"][0]
        self.assertEqual(set(ct), {"stage", "n", "median_hours", "p90_hours"})

    def test_pivot_long_format_has_one_row_per_cell(self):
        pv = metrics.pivot([proposal("P-1", plant="1710"), proposal("P-2", plant="1720", typ="requisition")], "plant", "type")
        long = series.pivot_rows(pv)
        self.assertEqual(sorted((r["plant"], r["type"], r["value"]) for r in long), [("1710", "transfer", 1), ("1720", "requisition", 1)])
        flat = series.pivot_rows(metrics.pivot([proposal("P-1")], "status", None, "value"))
        self.assertEqual(flat, [{"status": "proposed", "value": 100.0}])

    def test_json_serialisable(self):
        json.dumps(self.build())


if __name__ == "__main__":
    unittest.main()
