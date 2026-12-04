"""R1.5/R1.6 on the mocks: the master-data merge proposal, SAP movement 309 (reversal 310) over OData and SOAP RFC, the Maximo balance move and
pending-obsolete status, governance, compensation and idempotency, the real-adapter payload, and the console routes for clusters and the create gate.

Run:  python -I tests/test_merge.py"""
import os
import sys
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS)
sys.path.insert(0, os.path.dirname(TESTS))
from test_e2e import CONSOLE, Lab  # noqa: E402

from agent.config import Config  # noqa: E402
from agent.orchestrator import AgentError  # noqa: E402

DUPS = ("BRG-6205-B", "BRG-6205-FAG", "BRG-6205-NSK")
LINES = {("BRG-6205-B", "CENTRAL"): ("171A", 4), ("BRG-6205-FAG", "CENTRAL"): ("171A", 3), ("BRG-6205-FAG", "NASH-MAIN"): ("172A", 2), ("BRG-6205-NSK", "SATELLITE"): ("171B", 2)}


class MergeCase(Lab):
    def merge(self, props=None, survivor="BRG-6205"):
        return self.pick(props or self.scan(), survivor, "duplicate_item")

    def item_status(self, item):
        return next(i for i in self.mx.state.d["items"] if i["itemnum"] == item)["status"]

    def post_odata_309(self, body_item, tok=None):
        doc = "/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV"
        tok = tok or self.http.get(self.sap_url + doc + "/", auth=("u", "p"), headers={"X-CSRF-Token": "Fetch"}).headers["x-csrf-token"]
        body = {"GoodsMovementCode": "04", "PostingDate": "2026-12-02T00:00:00", "ReferenceDocument": "T309", "to_MaterialDocumentItem": {"results": [body_item]}}
        return self.http.post(self.sap_url + doc + "/A_MaterialDocumentHeader", json=body, auth=("u", "p"), headers={"X-CSRF-Token": tok})


class TestMock309(MergeCase):
    ITEM = {"Material": "BRG-6205-B", "Plant": "1710", "StorageLocation": "171A", "GoodsMovementType": "309", "QuantityInEntryUnit": "3", "EntryUnit": "EA",
            "IssgOrRcvgMaterial": "BRG-6205", "IssuingOrReceivingPlant": "1710", "IssuingOrReceivingStorageLoc": "171A"}

    def test_odata_309_moves_stock_between_materials_in_the_same_plant_and_sloc(self):
        r = self.post_odata_309(dict(self.ITEM))
        self.assertEqual(r.status_code, 201, r.text)
        self.assertEqual((self.sap_cur("BRG-6205-B", "1710", "171A"), self.sap_cur("BRG-6205", "1710", "171A")), (1, 21))
        self.assertEqual(self.sapsrv.state.d["matdocs"][0]["items"][0]["IssgOrRcvgMaterial"], "BRG-6205")

    def test_odata_cancel_of_a_309_is_a_310_that_puts_it_back(self):
        d = self.post_odata_309(dict(self.ITEM)).json()["d"]
        r = self.http.post(self.sap_url + "/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV/Cancel", params={"MaterialDocument": f"'{d['MaterialDocument']}'", "MaterialDocumentYear": f"'{d['MaterialDocumentYear']}'"},
                           auth=("u", "p"), headers={"X-CSRF-Token": self.http.get(self.sap_url + "/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV/", auth=("u", "p"), headers={"X-CSRF-Token": "Fetch"}).headers["x-csrf-token"]})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((self.sap_cur("BRG-6205-B", "1710", "171A"), self.sap_cur("BRG-6205", "1710", "171A")), (4, 18))
        self.assertEqual([i["GoodsMovementType"] for d in self.sapsrv.state.d["matdocs"] for i in d["items"]], ["309", "310"])

    def test_309_validation(self):
        tok = self.http.get(self.sap_url + "/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV/", auth=("u", "p"), headers={"X-CSRF-Token": "Fetch"}).headers["x-csrf-token"]
        no_target = {k: v for k, v in self.ITEM.items() if k != "IssgOrRcvgMaterial"}
        self.assertIn("receiving material", self.post_odata_309(no_target, tok).json()["error"]["message"]["value"])
        self.assertEqual(self.post_odata_309(dict(self.ITEM, IssuingOrReceivingStorageLoc="171B"), tok).json()["error"]["code"], "M7/007")  # not the same sloc
        self.assertEqual(self.post_odata_309(dict(self.ITEM, QuantityInEntryUnit="50"), tok).json()["error"]["code"], "M7/021")  # no negative stock
        self.assertEqual(self.post_odata_309(dict(self.ITEM, IssgOrRcvgMaterial="NOPE"), tok).status_code, 400)
        self.assertEqual(self.sap_cur("BRG-6205-B", "1710", "171A"), 4)

    def test_soap_bapi_309_with_move_mat_testrun_post_and_cancel(self):
        sap = self.o.sap
        item = {"MATERIAL": "BRG-6205-FAG", "PLANT": "1710", "STGE_LOC": "171A", "MOVE_TYPE": "309", "ENTRY_QNT": "3", "ENTRY_UOM": "EA", "MOVE_MAT": "BRG-6205",
                "MOVE_PLANT": "1710", "MOVE_STLOC": "171A"}
        p = {"GOODSMVT_HEADER": {"PSTNG_DATE": "2026-12-02", "DOC_DATE": "2026-12-02", "REF_DOC_NO": "X1"}, "GOODSMVT_CODE": {"GM_CODE": "04"}, "GOODSMVT_ITEM": [item]}
        rep = sap.soap("BAPI_GOODSMVT_CREATE", {**p, "TESTRUN": "X"})
        self.assertEqual(rep.errors, [])
        self.assertEqual(self.sap_cur("BRG-6205-FAG", "1710", "171A"), 3)  # test run posted nothing
        rep = sap.soap("BAPI_GOODSMVT_CREATE", p)
        self.assertEqual((self.sap_cur("BRG-6205-FAG", "1710", "171A"), self.sap_cur("BRG-6205", "1710", "171A")), (0, 21))
        bad = sap.soap("BAPI_GOODSMVT_CREATE", {**p, "GOODSMVT_ITEM": [dict(item, MOVE_PLANT="1720", MOVE_STLOC="172A")]})
        self.assertIn("same plant", bad.errors[0]["MESSAGE"])
        sap.cancel_goods_movement(rep.text("MATERIALDOCUMENT"), rep.text("MATDOCUMENTYEAR"))
        self.assertEqual((self.sap_cur("BRG-6205-FAG", "1710", "171A"), self.sap_cur("BRG-6205", "1710", "171A")), (3, 18))

    def test_client_post_matdoc_sends_the_receiving_material(self):
        num, year = self.o.sap.post_matdoc("04", "309", "BRG-6205-B", "1710", "171A", 4, "EA", "REFX", "merge", to_plant="1710", to_sloc="171A", move_mat="BRG-6205")
        self.assertEqual((self.sap_cur("BRG-6205-B", "1710", "171A"), self.sap_cur("BRG-6205", "1710", "171A")), (0, 22))
        self.assertTrue(num and year)


class TestMockMaximoMerge(MergeCase):
    def mx(self, method, path, **kw):
        return self.http.request(method, self.mx_url + path, headers={"apikey": "test-key", **kw.pop("headers", {})}, **kw)

    def test_balance_adjustment_moves_stock_and_is_guarded(self):
        inv = self.o.maximo.inventory_row("BEDFORD", "CENTRAL", "BRG-6205-B")
        self.assertTrue(inv["inventoryid"])
        self.o.maximo.adjust_balance(inv["inventoryid"], -4, "merge test")
        self.assertEqual(self.mx_cur("BRG-6205-B", "CENTRAL"), 0)
        with self.assertRaises(Exception) as cm:
            self.o.maximo.adjust_balance(inv["inventoryid"], -1, "below zero")
        self.assertIn("negative", str(cm.exception).lower())
        sat = self.o.maximo.inventory_row("BEDFORD", "SATELLITE", "BRG-6205")  # 1 on hand, 4 reserved by WO-10231
        with self.assertRaises(Exception) as cm:
            self.o.maximo.adjust_balance(sat["inventoryid"], -1, "reserved")
        self.assertIn("reserved", str(cm.exception).lower())

    def test_item_status_change_to_pending_obsolete_and_back(self):
        self.o.maximo.set_item_status("BRG-6205-B", "PENDOBS")
        self.assertEqual(self.item_status("BRG-6205-B"), "PENDOBS")
        self.o.maximo.set_item_status("BRG-6205-B", "ACTIVE")
        self.assertEqual(self.item_status("BRG-6205-B"), "ACTIVE")
        with self.assertRaises(Exception):
            self.o.maximo.set_item_status("BRG-6205-B", "NONSENSE")

    def test_items_expose_the_commodity_code(self):
        it = self.o.maximo.query("mxapiitem", where='itemnum="BRG-6205"')[0]
        self.assertEqual(it["commodity"], "31171500")


class TestRealAdapterPayload(MergeCase):
    def test_real_adapter_sends_move_mat_through_the_goods_movement_wrapper(self):
        from agent.sap_real import SapReal
        cfg = Config(sap_base=self.sap_url, maximo_base=self.mx_url, maximo_apikey="test-key", sap_mode="real", sap_user="u", sap_password="p", runtime_dir=os.path.join(self.tmp, "rt3"))
        sap = SapReal(cfg, self.o.audit)
        seen = {}

        class Rep:
            errors = []
            def text(self, tag):
                return {"MATERIALDOCUMENT": "4900000001", "MATDOCUMENTYEAR": "2026"}.get(tag, "")
        sap._wrapper = lambda fm, params, label: seen.update(fm=fm, params=params) or Rep()
        self.assertEqual(sap.post_matdoc("04", "309", "ST-1022", "1710", "171A", 4, "ST", "REF1", "merge", to_plant="1710", to_sloc="171A", move_mat="SP001"), ("4900000001", "2026"))
        it = seen["params"]["GOODSMVT_ITEM"][0]
        self.assertEqual((seen["fm"], seen["params"]["GOODSMVT_CODE"]["GM_CODE"]), ("Z_ST_GOODSMVT", "04"))
        self.assertEqual((it["MOVE_TYPE"], it["MATERIAL"], it["MOVE_MAT"], it["MOVE_PLANT"], it["MOVE_STLOC"]), ("309", "ST-1022", "SP001", "1710", "171A"))
        sap.post_matdoc("04", "309", "ST-1022", "1710", "171A", 4, "ST", "REF1", "merge", to_plant="1710", to_sloc="171A", move_mat="SP001", testrun=True)
        self.assertEqual(seen["params"]["TESTRUN"], "X")

    def test_wrapper_abap_passes_the_whole_item_table_so_move_mat_needs_no_abap_change(self):
        with open(os.path.join(os.path.dirname(TESTS), "abap", "z_st_goodsmvt.abap"), encoding="utf-8") as f:
            src = f.read().lower()
        self.assertIn("goodsmvt_item    = goodsmvt_item", src)
        self.assertIn("bapi2017_gm_item_create_t", src)  # the BAPI's own item type: it carries MOVE_MAT


class TestMergeProposal(MergeCase):
    def test_one_governed_merge_proposal_per_cluster(self):
        props = self.scan()
        p = self.merge(props)
        self.assertEqual((p["type"], p["scope"], p["status"], p["actionable"], p["item"]), ("duplicate_item", "item_merge", "proposed", True, "BRG-6205"))
        self.assertEqual(sorted(p["merge"]["retire"]), sorted(DUPS))
        self.assertEqual({(l["from_item"], l["storeroom"]): (l["sloc"], l["qty"]) for l in p["merge"]["lines"]}, LINES)
        self.assertEqual((p["qty"], p["value"]), (11, 161.0))
        self.assertTrue(p["approval"]["required"] and not p["approval"]["auto_approvable"])
        self.assertTrue(any("309" in d for d in p["planned_documents"]["sap"]) and any("PENDOBS" in d for d in p["planned_documents"]["maximo"]))
        ev = p["evidence"]["duplicate"]
        self.assertEqual({i["itemnum"] for i in ev["items"]}, {"BRG-6205", *DUPS})
        self.assertEqual(ev["review"], ["BRG-6205-GEN"])
        self.assertIn("interchange", {e["type"] for i in ev["items"] for e in i["evidence"]})
        six = self.merge(props, "BRG-6310-SKF")
        self.assertEqual((six["merge"]["retire"], six["qty"]), (["BRG-6310"], 10))
        self.assertEqual(len([x for x in props if x["type"] == "duplicate_item"]), 2)

    def test_survivor_keeps_its_own_proposals_and_the_item_merged_away_is_withheld(self):
        props = self.scan()
        self.assertIsNotNone(self.pick(props, "BRG-6205"))  # hero case 1 is untouched
        for it in ("BRG-6310", *DUPS):
            self.assertIsNone(self.pick(props, it), it)
            self.assertIsNone(self.pick(props, it, "requisition"), it)

    def test_the_merge_never_auto_approves(self):
        self.scan()
        done = self.o.auto_run(execute=False)
        self.assertNotIn("duplicate_item", {p["type"] for p in done})
        p = self.merge(self.o.proposals()["proposals"])
        with self.assertRaises(AgentError):
            self.o.approve(p["id"], "policy:auto-approve", "x", execute=True, dry_run=False)

    def test_overview_flags_every_member(self):
        flags = {r["itemnum"]: r["flags"] for r in self.o.overview()["rows"]}
        for it in ("BRG-6205", *DUPS):
            self.assertIn("DUPLICATE_ITEM", flags[it], it)


class TestMergeExecution(MergeCase):
    def run_merge(self, **kw):
        p = self.merge()
        return p, self.o.approve(p["id"], "steward", "same part, five numbers", execute=True, dry_run=False, **kw)

    def test_dry_run_changes_nothing(self):
        p = self.merge()
        r = self.o.approve(p["id"], "steward", "", execute=True)
        self.assertEqual((r["status"], r["execution"]["status"]), ("dry_run_done", "dry_run"))
        self.assertEqual(self.sapsrv.state.d["matdocs"], [])
        self.assertEqual((self.mx_cur("BRG-6205-FAG", "CENTRAL"), self.item_status("BRG-6205-FAG")), (3, "ACTIVE"))
        self.assertIn("SAP_309_PLAN", self.steps(r))

    def test_execute_posts_309_per_line_moves_maximo_balances_and_retires_the_duplicates(self):
        p, r = self.run_merge()
        self.assertEqual((r["status"], r["execution"]["status"]), ("executed", "completed"), r["execution"]["steps"][-2:])
        self.assertEqual(self.steps(r), ["PRECHECK"] + ["SAP_309"] * 4 + ["MX_ADJUST"] * 4 + ["MX_ITEM_PENDOBS"] * 3 + ["RECONCILE"])
        d = self.sapsrv.state.d
        self.assertEqual([i["GoodsMovementType"] for x in d["matdocs"] for i in x["items"]], ["309"] * 4)
        for (item, sr), (sloc, qty) in LINES.items():
            plant = "1720" if sr == "NASH-MAIN" else "1710"
            self.assertEqual(self.sap_cur(item, plant, sloc), 0, item)
            self.assertEqual(self.mx_cur(item, sr), 0, item)
        self.assertEqual((self.sap_cur("BRG-6205", "1710", "171A"), self.sap_cur("BRG-6205", "1710", "171B"), self.sap_cur("BRG-6205", "1720", "172A")), (25, 3, 8))
        self.assertEqual((self.mx_cur("BRG-6205", "CENTRAL"), self.mx_cur("BRG-6205", "SATELLITE"), self.mx_cur("BRG-6205", "NASH-MAIN")), (25, 3, 8))
        self.assertTrue(all(self.item_status(x) == "PENDOBS" for x in DUPS))
        self.assertEqual(self.item_status("BRG-6205-GEN"), "ACTIVE")  # the review candidate is untouched
        self.assertEqual(self.mx_cur("BRG-6205-GEN", "NASH-MAIN"), 3)
        self.assertTrue(r["execution"]["reconcile"]["ok"])
        self.assertEqual(r["execution"]["reconcile"]["after"]["BRG-6205-FAG@CENTRAL"],
                         {"sap_from": 0, "maximo_from": 0, "sap_to": 25, "maximo_to": 25})
        self.assertEqual(self.o.ledger.status(p["key"]), "done")
        docs = [s["doc"]["number"] for s in r["execution"]["steps"] if s["step"] == "SAP_309"]
        self.assertEqual(len(set(docs)), 4)
        self.assertTrue(self.audit(event="decision", proposal=p["id"], actor="steward"))
        self.assertEqual(len(self.audit(event="step", proposal=p["id"], step="SAP_309")), 4)
        reconciliation = self.audit(event="step", proposal=p["id"], step="RECONCILE")[0]
        self.assertEqual(reconciliation["after"], r["execution"]["reconcile"]["after"])
        refs = [x["ReferenceDocument"] for x in d["matdocs"]]
        self.assertEqual(len(set(refs)), 4)  # one XBLNR per line, so each posting is individually idempotent
        self.assertTrue(all(len(x) <= 16 for x in refs))

    def test_after_the_merge_the_cluster_and_the_retired_items_are_gone_from_the_next_scan(self):
        p, _ = self.run_merge()
        props = self.scan()
        self.assertFalse([x for x in props if x["item"] == "BRG-6205" and x["type"] == "duplicate_item" and x["status"] != "executed"])  # no longer a cluster
        self.assertIsNotNone(self.pick(props, "BRG-6310-SKF", "duplicate_item"))  # the other one is still open
        kept = self.o.get(p["id"])
        self.assertEqual(kept["status"], "executed")  # history stays
        self.assertFalse([x for x in props if x["item"] in DUPS and x["status"] in ("proposed", "auto_approvable")])

    def test_merge_values_are_recorded_for_the_valuation_view(self):
        _, r = self.run_merge()
        v = r["merge_valuation"]
        self.assertEqual(v["value_consolidated"], 161.0)
        self.assertEqual(v["price_difference"], round(4 * (13.9 - 14.2) + 3 * (15.8 - 14.2) + 2 * (15.8 - 14.2) + 2 * (13.2 - 14.2), 2))
        self.assertEqual(len(v["lines"]), 4)

    def test_maximo_failure_after_the_sap_postings_reverses_them_with_310(self):
        self.inject("adjust")
        p, r = self.run_merge()
        self.assertEqual((r["status"], r["execution"]["status"]), ("compensated", "compensated"), r["execution"]["steps"][-3:])
        self.assertEqual(self.steps(r, "compensated"), ["SAP_REVERSE_309"] * 4)
        d = self.sapsrv.state.d
        self.assertEqual([i["GoodsMovementType"] for x in d["matdocs"] for i in x["items"]], ["309"] * 4 + ["310"] * 4)
        for (item, sr), (sloc, qty) in LINES.items():
            self.assertEqual(self.sap_cur(item, "1720" if sr == "NASH-MAIN" else "1710", sloc), qty, item)
            self.assertEqual(self.mx_cur(item, sr), qty, item)
        self.assertEqual(self.sap_cur("BRG-6205", "1710", "171A"), 18)
        self.assertTrue(all(self.item_status(x) == "ACTIVE" for x in DUPS))
        self.assertEqual(self.o.ledger.status(p["key"]), "compensated")

    def test_failure_while_retiring_an_item_undoes_balances_and_sap_in_reverse_order(self):
        self.inject("item_status")
        p, r = self.run_merge()
        self.assertEqual(r["execution"]["status"], "compensated")
        comp = self.steps(r, "compensated")
        self.assertEqual(comp[:8], ["MX_ADJUST_BACK"] * 8)  # Maximo first (latest), then SAP
        self.assertEqual(comp[8:], ["SAP_REVERSE_309"] * 4)
        for (item, sr), (sloc, qty) in LINES.items():
            self.assertEqual(self.mx_cur(item, sr), qty, item)
        self.assertEqual((self.mx_cur("BRG-6205", "CENTRAL"), self.sap_cur("BRG-6205", "1710", "171A")), (18, 18))

    def test_replaying_the_same_merge_is_refused_and_posts_nothing_twice(self):
        p, _ = self.run_merge()
        n = len(self.sapsrv.state.d["matdocs"])
        with self.assertRaises(AgentError):
            self.o.execute(p["id"], "steward", dry_run=False)
        with self.assertRaises(AgentError):
            self.o.approve(p["id"], "steward", "again", execute=True, dry_run=False)
        self.assertEqual(len(self.sapsrv.state.d["matdocs"]), n)

    def test_stock_that_changed_since_the_proposal_is_caught_before_any_write(self):
        p = self.merge()
        self.sapsrv.state.d["stock"]["BRG-6205-FAG|1720|172A"] = 1.0  # SAP changed after the scan
        r = self.o.approve(p["id"], "steward", "", execute=True, dry_run=False)
        self.assertEqual((r["execution"]["status"], r["status"]), ("failed", "failed"))
        self.assertEqual(self.steps(r), ["PRECHECK", "FAILED"])
        self.assertEqual(self.sapsrv.state.d["matdocs"], [])
        self.assertEqual(self.mx_cur("BRG-6205-FAG", "CENTRAL"), 3)

    def test_survivor_drift_is_caught_before_any_write_and_excluded_from_outcomes(self):
        p = self.merge()
        self.sapsrv.state.d["stock"]["BRG-6205|1710|171A"] = 17.0
        r = self.o.approve(p["id"], "steward", "", execute=True, dry_run=False)
        self.assertEqual((r["execution"]["status"], r["status"]), ("failed", "failed"))
        self.assertEqual(self.steps(r), ["PRECHECK", "FAILED"])
        self.assertIn("Survivor BRG-6205@CENTRAL: SAP 17, Maximo 18", r["execution"]["steps"][0]["detail"])
        self.assertEqual(self.sapsrv.state.d["matdocs"], [])
        self.assertEqual((self.mx_cur("BRG-6205-FAG", "CENTRAL"), self.item_status("BRG-6205-FAG")), (3, "ACTIVE"))
        self.assertEqual(self.o.value()["categories"]["duplicate_value_consolidated"]["executed"], {"count": 0, "value": 0.0})

    def test_a_retry_after_compensation_succeeds_with_a_new_attempt_and_references(self):
        self.inject("adjust")
        p, r = self.run_merge()
        self.assertEqual(r["execution"]["status"], "compensated")
        r2 = self.o.approve(p["id"], "steward", "retry", execute=True, dry_run=False)
        self.assertEqual((r2["execution"]["status"], r2["execution"]["attempt"]), ("completed", 2))


class TestConsoleMasterData(MergeCase):
    def setUp(self):
        super().setUp()
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        self.base = f"http://127.0.0.1:{srv.server_address[1]}"

    def test_clusters_route_lists_evidence_stock_and_the_linked_proposal(self):
        self.scan()
        d = self.http.get(self.base + "/api/harmonize").json()
        c = next(c for c in d["clusters"] if c["survivor"] == "BRG-6205")
        self.assertEqual((c["kind"], c["confidence"], len(c["merge_lines"])), ("confirmed", 0.9, 4))
        self.assertTrue(c["proposal"].startswith("P-"))
        self.assertEqual(self.o.get(c["proposal"])["item"], "BRG-6205")
        self.assertEqual(d["summary"]["clusters"], 2)
        self.assertEqual(d["summary"]["duplicate_value"], 161.0 + 380.0)

    def test_create_gate_route_blocks_warns_allows_and_validates(self):
        post = lambda b: self.http.post(self.base + "/api/materials/check", json=b)  # noqa: E731
        r = post({"description": "BEARING 25X52X15 2RS"}).json()
        self.assertEqual((r["decision"], r["use_instead"], r["matches"][0]["itemnum"]), ("block", "BRG-6205", "BRG-6205"))
        r = post({"description": "Bearing", "manufacturer": "NSK", "mpn": "6205 DDU"}).json()
        self.assertEqual((r["decision"], r["use_instead"]), ("block", "BRG-6205"))
        r = post({"description": "SEAL MECH JC T21 1.75 PUMP"}).json()
        self.assertEqual(r["decision"], "warn")
        self.assertIn("SEAL-3300", [m["itemnum"] for m in r["matches"]])
        self.assertTrue(all(m["score"] < 0.75 for m in r["matches"]))
        r = post({"description": "Hydraulic hose 1/2in 3000psi", "manufacturer": "Gates", "mpn": "G2-8"}).json()
        self.assertEqual(r["decision"], "allow")
        bad = post({"description": " "})
        self.assertEqual(bad.status_code, 400)
        self.assertIn("description", bad.json()["error"].lower())
        self.assertEqual([e["decision"] for e in self.audit(event="material_check")], ["block", "block", "warn", "allow"])

    def test_console_title_and_nav_are_neutral_and_have_a_master_data_view(self):
        page = self.http.get(self.base + "/").text
        self.assertIn("Torq Console", page)
        self.assertIn('data-r="master-data"', page)
        self.assertNotIn("Business Case", page)


if __name__ == "__main__":
    unittest.main(verbosity=2)
