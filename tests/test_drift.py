"""Reconciliation drift view (GET /api/drift): the pure builder in agent/drift.py, the Orchestrator method and the console route.

Builder tests use small in-memory structures; mock-lab tests run both mocks and the console in-process on ephemeral ports (offline).
Property tests use a seeded random.Random, no extra dependency.

Run:  python -I tests/test_drift.py"""
import copy
import os
import random
import sys
import unittest
from types import SimpleNamespace

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, TESTS)
sys.path.insert(0, LAB)
from connector_lab import ConnectorLab  # noqa: E402

from agent import drift  # noqa: E402
from agent.store import Audit  # noqa: E402

SEED = 20260101
CASES = 200
STOREROOMS = {"CENTRAL": {"site": "ST1", "storeroom": "CENTRAL", "plant": "1710", "sloc": "171A"},
              "SATELLITE": {"site": "ST1", "storeroom": "SATELLITE", "plant": "1710", "sloc": "171B"}}


def cfg_with(tol):
    return SimpleNamespace(policy={"reconcile_tolerance": tol}, loc=lambda sr: dict(STOREROOMS[sr]))


def inv(curbal, in_transit, sap_qty):
    return {"curbal": curbal, "in_transit": in_transit, "sap_qty": sap_qty}


def snap_of(entries):
    """entries: {(item, storeroom): inv(...)}"""
    return SimpleNamespace(inv=dict(entries), items={i: {"description": f"desc {i}"} for i, _ in entries}, today="2026-01-01")


def build_one_row(curbal, in_transit, sap_qty, tolerance):
    snap = snap_of({("X-1", "CENTRAL"): inv(curbal, in_transit, sap_qty)})
    return drift.build(snap, cfg_with(tolerance), [], [])["rows"][0]


def prop(pid, item, to=None, frm=None, type_="transfer", status="proposed", finished=None):
    return {"id": pid, "item": item, "type": type_, "status": status, "to": {"storeroom": to} if to else None,
            "from": {"storeroom": frm} if frm else None, "execution": {"finished_at": finished}}


def aud(ts, event="step", **kw):
    return {"ts": ts, "run": "r1", "actor": "a", "event": event, **kw}


class TestBuilder(unittest.TestCase):
    def test_row_reports_both_quantities_and_difference(self):
        r = build_one_row(5, 2, 4, 0)
        self.assertEqual((r["maximo"], r["sap_qty"], r["difference"]), ({"curbal": 5, "in_transit": 2, "total": 7}, 4, -3))
        self.assertEqual((r["itemnum"], r["site"], r["storeroom"], r["plant"], r["sloc"]), ("X-1", "ST1", "CENTRAL", "1710", "171A"))
        self.assertTrue(r["drift"])

    def test_tolerance_boundary(self):
        self.assertFalse(build_one_row(5, 0, 7, 2)["drift"])  # equal to the tolerance
        self.assertTrue(build_one_row(5, 0, 7.25, 2)["drift"])  # a quarter above
        self.assertTrue(build_one_row(5, 0, 5.25, 0)["drift"])  # tolerance 0 flags any inequality
        self.assertFalse(build_one_row(5, 0, 5, 0)["drift"])

    def test_sap_absent_row_has_no_difference_and_no_flag(self):
        r = build_one_row(5, 0, None, 0)
        self.assertEqual((r["sap_qty"], r["difference"], r["drift"]), (None, None, False))

    def test_summary_partitions_and_drift_rows_come_first(self):
        snap = snap_of({("A", "CENTRAL"): inv(5, 0, 5), ("B", "CENTRAL"): inv(5, 0, 4), ("C", "CENTRAL"): inv(5, 0, None),
                        ("D", "CENTRAL"): inv(5, 0, 1), ("E", "CENTRAL"): inv(5, 0, 6)})
        out = drift.build(snap, cfg_with(0), [], [])
        self.assertEqual(out["summary"], {"compared": 5, "in_agreement": 1, "drift": 3, "sap_absent": 1})
        self.assertEqual([r["itemnum"] for r in out["rows"]], ["D", "B", "E", "A", "C"])
        self.assertEqual((out["tolerance"], out["as_of"]), (0, "2026-01-01"))

    def test_open_proposal_is_the_non_terminal_drift_proposal(self):
        snap = snap_of({("A", "CENTRAL"): inv(5, 0, 3)})
        props = [prop("P-OLD", "A", to="CENTRAL", type_="reconciliation_drift", status="executed"),
                 prop("P-NEW", "A", to="CENTRAL", type_="reconciliation_drift", status="proposed"),
                 prop("P-OTHER", "A", to="SATELLITE", type_="reconciliation_drift", status="proposed")]
        row = drift.build(snap, cfg_with(0), props, [])["rows"][0]
        self.assertEqual(row["open_proposal"], {"id": "P-NEW", "status": "proposed"})
        self.assertIsNone(drift.build(snap, cfg_with(0), props[:1], [])["rows"][0]["open_proposal"])

    def test_empty_evidence(self):
        row = build_one_row(5, 0, 5, 0)
        self.assertEqual(row["evidence"], {"proposals": [], "audit": [], "omitted": 0})
        self.assertIsNone(row["open_proposal"])

    def test_evidence_excludes_http_and_bodies_and_caps_with_omitted_count(self):
        props = [prop("P-1", "A", frm="CENTRAL", finished="2026-01-01T00:00:00Z")]
        rows = [aud(f"2026-01-01T00:00:{i:02d}", proposal="P-1") for i in range(25)]
        rows += [aud("2026-01-02T00:00:00", event="http", proposal="P-1", request={"h": "secret"}, response={"b": 1}),
                 aud("2026-01-01T01:00:00", item="A"), aud("2026-01-01T01:00:01", item="B"), aud("2026-01-01T01:00:02", proposal="P-2")]
        ev = drift._evidence("A", "CENTRAL", props, rows)
        self.assertEqual(ev["proposals"], [{"id": "P-1", "type": "transfer", "status": "proposed", "finished_at": "2026-01-01T00:00:00Z"}])
        self.assertEqual(len(ev["audit"]), drift.EVIDENCE_LIMIT)
        self.assertEqual(ev["omitted"], 26 - drift.EVIDENCE_LIMIT)
        self.assertEqual([e["ts"] for e in ev["audit"]], sorted((e["ts"] for e in ev["audit"]), reverse=True))
        self.assertEqual(ev["audit"][0]["ts"], "2026-01-01T01:00:00")
        for e in ev["audit"]:
            self.assertEqual(set(e), {"ts", "event", "actor", "proposal", "run"})
            self.assertNotEqual(e["event"], "http")

    def test_repeated_build_is_identical(self):
        snap = snap_of({("A", "CENTRAL"): inv(5, 0, 3), ("B", "SATELLITE"): inv(1, 1, 2)})
        props, rows = [prop("P-1", "A", to="CENTRAL")], [aud("2026-01-01T00:00:00", proposal="P-1")]
        self.assertEqual(drift.build(snap, cfg_with(0), props, rows), drift.build(snap, cfg_with(0), props, rows))


class TestProperties(unittest.TestCase):
    def test_property_1_difference_equals_sap_minus_maximo(self):
        # Feature: reconciliation-drift-view, Property 1: difference equals sap_qty - (curbal + in_transit) when SAP is present
        rng = random.Random(SEED)
        for i in range(CASES):
            curbal, in_transit, sap_qty = (rng.randint(0, 400) / 4 for _ in range(3))
            with self.subTest(case=i, curbal=curbal, in_transit=in_transit, sap_qty=sap_qty):
                row = build_one_row(curbal, in_transit, sap_qty, 0)
                self.assertEqual(row["difference"], sap_qty - (curbal + in_transit))

    def test_property_2_absent_sap_never_flags(self):
        # Feature: reconciliation-drift-view, Property 2: absent SAP quantity gives null difference and no drift flag
        rng = random.Random(SEED)
        for i in range(CASES):
            curbal, in_transit, tol = rng.randint(0, 400) / 4, rng.randint(0, 40) / 4, rng.randint(0, 20) / 4
            with self.subTest(case=i, curbal=curbal, in_transit=in_transit, tol=tol):
                row = build_one_row(curbal, in_transit, None, tol)
                self.assertEqual((row["sap_qty"], row["difference"], row["drift"]), (None, None, False))

    def test_property_3_flag_matches_tolerance_predicate(self):
        # Feature: reconciliation-drift-view, Property 3: drift is true iff abs(difference) > tolerance, exact at the boundary
        rng = random.Random(SEED)
        for i in range(CASES):
            curbal, in_transit, tol = rng.randint(0, 400) / 4, rng.randint(0, 40) / 4, rng.randint(0, 20) / 4
            step = rng.choice([None, 0.0, 0.25, -0.25])
            diff = (rng.randint(-80, 80) / 4) if step is None else max(0.0, tol + step) * rng.choice([1, -1])
            with self.subTest(case=i, tol=tol, diff=diff):
                row = build_one_row(curbal, in_transit, curbal + in_transit + diff, tol)
                self.assertEqual(row["drift"], abs(diff) > tol)
                if abs(diff) == tol:
                    self.assertFalse(row["drift"])

    @staticmethod
    def _rows(rng):
        entries = {}
        for n in range(rng.randint(0, 30)):
            sap = None if rng.random() < 0.2 else rng.randint(0, 20) / 4
            entries[(f"IT-{rng.randint(0, 9)}-{n}", rng.choice(list(STOREROOMS)))] = inv(rng.randint(0, 20) / 4, 0, sap)
        return entries

    def test_property_4_summary_partitions_rows(self):
        # Feature: reconciliation-drift-view, Property 4: compared == in_agreement + drift + sap_absent, each row counted once
        rng = random.Random(SEED)
        for i in range(CASES):
            entries, tol = self._rows(rng), rng.randint(0, 8) / 4
            with self.subTest(case=i, rows=len(entries), tol=tol):
                out = drift.build(snap_of(entries), cfg_with(tol), [], [])
                s = out["summary"]
                self.assertEqual(s["compared"], len(entries))
                self.assertEqual(s["compared"], s["in_agreement"] + s["drift"] + s["sap_absent"])
                self.assertEqual(s["sap_absent"], sum(1 for r in out["rows"] if r["sap_qty"] is None))
                self.assertEqual(s["drift"], sum(1 for r in out["rows"] if r["drift"]))
                self.assertTrue(all(not (r["drift"] and r["sap_qty"] is None) for r in out["rows"]))

    def test_property_5_drift_rows_sort_first_by_abs_difference_then_item(self):
        # Feature: reconciliation-drift-view, Property 5: drift rows first, abs(difference) descending, then itemnum ascending
        rng = random.Random(SEED)
        for i in range(CASES):
            entries, tol = self._rows(rng), rng.randint(0, 8) / 4
            with self.subTest(case=i, rows=len(entries), tol=tol):
                rows = drift.build(snap_of(entries), cfg_with(tol), [], [])["rows"]
                flags = [r["drift"] for r in rows]
                self.assertEqual(flags, sorted(flags, reverse=True))
                keys = [(-abs(r["difference"]), r["itemnum"]) for r in rows if r["drift"]]
                self.assertEqual(keys, sorted(keys))

    def _evidence_case(self, rng, item="T-1", sr="CENTRAL"):
        props = [prop(f"P-{n}", rng.choice([item, "OTHER"]), to=rng.choice([sr, "SATELLITE", None]), frm=rng.choice([sr, "SATELLITE", None]))
                 for n in range(rng.choice([0, 0, 1, 3, 8]))]
        rows = [aud(f"2026-01-01T00:{n // 60:02d}:{n % 60:02d}", event=rng.choice(["step", "http", "decision"]),
                    **rng.choice([{"proposal": f"P-{rng.randint(0, 9)}"}, {"item": rng.choice([item, "OTHER"])}, {}]))
                for n in range(rng.choice([0, 0, 5, 30, 80]))]
        return props, rows

    def test_property_6_evidence_excludes_http_and_caps_with_accurate_omitted(self):
        # Feature: reconciliation-drift-view, Property 6: no http entries, at most EVIDENCE_LIMIT, newest first, omitted is exact
        rng = random.Random(SEED)
        for i in range(CASES):
            props, rows = self._evidence_case(rng)
            with self.subTest(case=i, props=len(props), rows=len(rows)):
                ev = drift._evidence("T-1", "CENTRAL", props, rows)
                ids = {p["id"] for p in props if drift._touches(p, "T-1", "CENTRAL")}
                linked = [r for r in rows if r["event"] != "http" and (r.get("proposal") in ids or r.get("item") == "T-1")]
                self.assertTrue(all(e["event"] != "http" for e in ev["audit"]))
                self.assertLessEqual(len(ev["audit"]), drift.EVIDENCE_LIMIT)
                ts = [e["ts"] for e in ev["audit"]]
                self.assertEqual(ts, sorted(ts, reverse=True))
                self.assertEqual(ev["omitted"], max(0, len(linked) - drift.EVIDENCE_LIMIT))
                self.assertEqual(len(ev["audit"]) + ev["omitted"], len(linked))

    def test_property_7_proposal_matching_is_exact_on_item_and_location(self):
        # Feature: reconciliation-drift-view, Property 7: a proposal is included iff item matches and to/from storeroom matches
        rng = random.Random(SEED)
        for i in range(CASES):
            props, rows = self._evidence_case(rng)
            with self.subTest(case=i, props=len(props)):
                got = {p["id"] for p in drift._evidence("T-1", "CENTRAL", props, rows)["proposals"]}
                want = {p["id"] for p in props if p["item"] == "T-1" and "CENTRAL" in ((p["to"] or {}).get("storeroom"), (p["from"] or {}).get("storeroom"))}
                self.assertEqual(got, want)

    def test_property_8_no_evidence_gives_empty_lists(self):
        # Feature: reconciliation-drift-view, Property 8: nothing linked gives empty lists and omitted 0
        rng = random.Random(SEED)
        for i in range(CASES):
            props = [prop(f"P-{n}", rng.choice(["OTHER", "ELSE"]), to=rng.choice(["SATELLITE", None])) for n in range(rng.randint(0, 5))]
            rows = [aud(f"2026-01-01T00:00:{n:02d}", event=rng.choice(["step", "http"]), item="OTHER") for n in range(rng.randint(0, 5))]
            with self.subTest(case=i):
                self.assertEqual(drift._evidence("T-1", "CENTRAL", props, rows), {"proposals": [], "audit": [], "omitted": 0})


class TestConnectorLab(unittest.TestCase):
    def setUp(self):
        self.lab = ConnectorLab().start()
        self.o = self.lab.orch

    def tearDown(self):
        self.lab.stop()

    def row(self, out, item, sr):
        return next(r for r in out["rows"] if r["itemnum"] == item and r["storeroom"] == sr)

    def test_rows_match_the_mock_balances_and_cover_every_mapped_inventory_record(self):
        out = self.o.drift()
        mapped = set(self.o.cfg.by_sr)
        recs = [r for r in self.lab.mx.state.d["inventory"] if r["location"] in mapped]
        self.assertEqual(len(out["rows"]), len({(r["itemnum"], r["location"]) for r in recs}))
        r = self.row(out, "BRG-6205", "CENTRAL")
        mx = next(x for x in recs if x["itemnum"] == "BRG-6205" and x["location"] == "CENTRAL")
        self.assertEqual(r["maximo"]["curbal"], sum(b["curbal"] for b in mx["invbalances"]))
        self.assertEqual(r["sap_qty"], self.lab.sap.state.d["stock"]["BRG-6205|1710|171A"])
        self.assertEqual(r["difference"], r["sap_qty"] - r["maximo"]["total"])
        s = out["summary"]
        self.assertEqual(s["compared"], s["in_agreement"] + s["drift"] + s["sap_absent"])

    def test_sap_absent_row_from_the_mocks(self):
        del self.lab.sap.state.d["stock"]["BRG-6205|1710|171A"]
        r = self.row(self.o.drift(), "BRG-6205", "CENTRAL")
        self.assertEqual((r["sap_qty"], r["difference"], r["drift"]), (None, None, False))

    def test_tolerance_is_read_at_request_time(self):
        self.assertEqual(self.o.drift()["tolerance"], 0)
        self.assertTrue(self.row(self.o.drift(), "VLV-BALL-2", "CENTRAL")["drift"])
        self.o.cfg.policy["reconcile_tolerance"] = 2
        out = self.o.drift()
        self.assertEqual(out["tolerance"], 2)
        self.assertFalse(self.row(out, "VLV-BALL-2", "CENTRAL")["drift"])  # |-2| equals the tolerance
        self.o.cfg.policy["reconcile_tolerance"] = 1.75
        self.assertTrue(self.row(self.o.drift(), "VLV-BALL-2", "CENTRAL")["drift"])

    def test_e9_planted_drift_is_flagged_and_clears_after_reconcile(self):
        props = self.lab.scan()
        d = next(p for p in props if p["item"] == "VLV-BALL-2" and p["type"] == "reconciliation_drift")
        r = self.row(self.o.drift(), "VLV-BALL-2", "CENTRAL")
        self.assertEqual((r["drift"], r["difference"]), (True, -2))
        self.assertEqual(r["open_proposal"], {"id": d["id"], "status": "proposed"})
        self.assertTrue(any(p["id"] == d["id"] for p in r["evidence"]["proposals"]))
        self.o.approve(d["id"], "Elaine Cho", "Cycle count confirms Maximo", execute=True, dry_run=False)
        out = self.o.drift()
        r = self.row(out, "VLV-BALL-2", "CENTRAL")
        self.assertEqual((r["drift"], r["difference"], r["open_proposal"]), (False, 0, None))
        self.assertTrue(any(p["id"] == d["id"] and p["status"] == "executed" and p["finished_at"] for p in r["evidence"]["proposals"]))
        self.assertTrue(r["evidence"]["audit"])
        self.assertTrue(all(e["event"] != "http" for e in r["evidence"]["audit"]))

    def test_rows_with_no_history_return_empty_evidence_lists(self):
        r = self.row(self.o.drift(), "BRG-6205", "CENTRAL")
        self.assertEqual(r["evidence"], {"proposals": [], "audit": [], "omitted": 0})

    def test_missing_audit_file_still_returns_balances(self):
        if os.path.exists(self.o.audit.path):  # the file may not exist yet; remove it either way
            os.remove(self.o.audit.path)
        out = self.o.drift()
        self.assertTrue(out["rows"])
        self.assertTrue(all(r["evidence"]["audit"] == [] for r in out["rows"]))
        self.assertEqual(drift.build(self.o.snapshot(), self.o.cfg, [], Audit(os.path.join(self.lab.tmp, "none.jsonl")).read(10))["summary"]["compared"], len(out["rows"]))

    def test_unreadable_system_raises_before_any_rows(self):
        self.lab.sap.shutdown()
        self.lab.sap.server_close()
        with self.assertRaises(Exception):
            self.o.drift()

    def test_request_writes_nothing_but_http_audit_entries(self):
        self.lab.scan()
        rt = self.o.cfg.runtime_dir

        def state():
            files = {}
            for n in ("proposals.json", "ledger.jsonl"):
                if os.path.exists(os.path.join(rt, n)):
                    with open(os.path.join(rt, n), "rb") as fh:
                        files[n] = fh.read()
            audit = [r for r in self.o.audit.read(100000) if r["event"] != "http"]
            return files, audit, copy.deepcopy(self.lab.mx.state.d), copy.deepcopy(self.lab.sap.state.d)

        before = state()
        first, second = self.o.drift(), self.o.drift()
        self.assertEqual(state(), before)
        self.assertEqual(first, second)

    def test_route_returns_the_view_without_http_bodies(self):
        self.lab.scan()
        r = self.lab.get("/api/drift")
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertTrue({"rows", "summary", "tolerance"} <= set(body))
        self.assertTrue(body["rows"])
        for row in body["rows"]:
            for e in row["evidence"]["audit"]:
                self.assertNotIn("request", e)
                self.assertNotIn("response", e)
                self.assertNotEqual(e["event"], "http")

    def test_route_returns_an_error_body_and_no_rows_when_a_system_is_down(self):
        self.lab.sap.shutdown()
        self.lab.sap.server_close()
        r = self.lab.get("/api/drift")
        self.assertGreaterEqual(r.status_code, 500)
        body = r.json()
        self.assertIn("error", body)
        self.assertNotIn("rows", body)


if __name__ == "__main__":
    unittest.main(verbosity=2)
