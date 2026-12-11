"""EAM record views (console/eam): work order, inventory, inventory usage (transfer) and asset records read from the Maximo mock's REST data, with
links to the SAP documents the agent posted. Both mocks and the console run in-process on ephemeral ports.

Run:  python -m pytest tests/test_eam.py -q"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS)
from connector_lab import ConnectorLab  # noqa: E402

from console.eam import records, source  # noqa: E402


class RecordTests(unittest.TestCase):
    """Fresh agent state for every class; the tests that execute documents live in their own classes."""

    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab(with_console=False).start()
        cls.lab.scan()
        cls.eam = source.EamSource(cls.lab.orch)

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()

    def test_work_order_header_asset_and_reserved_materials_with_availability(self):
        wo = records.work_order(self.eam, "WO-20418")
        self.assertEqual((wo["wonum"], wo["site"], wo["status"]), ("WO-20418", "NASHUA", "APPR"))
        self.assertIn("seal leak", wo["description"])
        self.assertEqual(wo["asset"]["num"], "P-207A")
        self.assertEqual((wo["asset"]["description"], wo["asset"]["criticality"]), ("Reactor Feed Pump", "A"))
        line = next(m for m in wo["materials"] if m["item"] == "SEAL-3300")
        self.assertEqual((line["storeroom"], line["qty_required"], line["on_hand"], line["reserved"], line["available"]), ("NASH-MAIN", 2, 0, 2, -2))
        self.assertEqual(line["coverage"], "short")
        self.assertEqual(line["shortfall"], 2)
        self.assertEqual(wo["materials_summary"], {"lines": 1, "short": 1, "covered": 0})

    def test_work_order_lists_the_proposals_that_serve_it(self):
        wo = records.work_order(self.eam, "WO-20418")
        self.assertTrue(any(p["type"] == "transfer" and p["item"] == "SEAL-3300" for p in wo["proposals"]))

    def test_status_history_is_labelled_derived_when_the_system_keeps_no_history(self):
        wo = records.work_order(self.eam, "WO-20418")
        self.assertEqual([h["status"] for h in wo["status_history"]], ["WAPPR", "APPR"])
        self.assertTrue(all(h["source"] == "derived" for h in wo["status_history"]))
        self.assertTrue(wo["status_history"][-1]["current"])

    def test_status_history_uses_the_recorded_wostatus_rows_when_present(self):
        raw = {"wonum": "WO-X", "siteid": "BEDFORD", "status": "INPRG", "wpmaterial": [],
               "wostatus": [{"status": "WAPPR", "changedate": "2026-11-20T08:00:00+00:00", "changeby": "DWHITFIELD"},
                            {"status": "APPR", "changedate": "2026-11-21T09:30:00+00:00", "changeby": "MBELL"},
                            {"status": "INPRG", "changedate": "2026-11-25T07:00:00+00:00", "changeby": "LORTEGA"}]}
        hist = records.status_history(raw)
        self.assertEqual([(h["status"], h["by"], h["source"]) for h in hist], [("WAPPR", "DWHITFIELD", "recorded"), ("APPR", "MBELL", "recorded"), ("INPRG", "LORTEGA", "recorded")])

    def test_unknown_work_order_is_none(self):
        self.assertIsNone(records.work_order(self.eam, "WO-NOPE"))

    def test_inventory_balances_by_storeroom_and_bin(self):
        inv = records.inventory(self.eam, "SEAL-3300")
        rooms = {r["storeroom"]: r for r in inv["storerooms"]}
        self.assertEqual(sorted(rooms), ["CENTRAL", "NASH-MAIN", "SATELLITE"])
        central = rooms["CENTRAL"]
        self.assertEqual((central["site"], central["curbal"], central["reserved"], central["available"]), ("BEDFORD", 9, 1, 8))
        self.assertEqual(sum(b["curbal"] for b in central["bins"]), 9)
        self.assertTrue(all(b["binnum"] for b in central["bins"]))
        self.assertEqual(inv["totals"]["curbal"], 10)
        self.assertEqual(inv["status"], "ACTIVE")
        self.assertIsNone(inv["duplicate"])

    def test_inventory_shows_the_items_manufacturer_and_part_number(self):
        inv = records.inventory(self.eam, "SEAL-3300")
        self.assertEqual((inv["manufacturer"], inv["mpn"], inv["uom"]), ("John Crane", "T21-1.750", "EA"))

    def test_asset_criticality_and_spare_parts_list(self):
        a = records.asset(self.eam, "P-207A")
        self.assertEqual((a["num"], a["description"], a["criticality"], a["site"]), ("P-207A", "Reactor Feed Pump", "A", "NASHUA"))
        part = next(p for p in a["spare_parts"] if p["item"] == "SEAL-3300")
        self.assertEqual(part["work_orders"], ["WO-20418"])
        self.assertEqual(part["qty_required"], 2)
        self.assertEqual(part["available_site"], -2)
        self.assertGreater(part["available_network"], 0)
        self.assertIn("WO-20418", [w["wonum"] for w in a["work_orders"]])

    def test_unknown_asset_is_none_and_ids_with_quotes_are_refused(self):
        self.assertIsNone(records.asset(self.eam, "ZZ-99"))
        with self.assertRaises(ValueError):
            records.work_order(self.eam, 'WO-1" or siteid="X')

    def test_invuse_seed_transfer_has_lines_and_no_sap_documents(self):
        raw = self.lab.mx.state.d["invuse"][0]
        rec = records.invuse(self.eam, raw["invusenum"])
        self.assertEqual(rec["status"], "SHIPPED")
        self.assertEqual(len(rec["lines"]), 1)
        line = rec["lines"][0]
        self.assertEqual((line["from_storeroom"], line["to_storeroom"]), (raw["invuseline"][0]["fromstoreloc"], raw["invuseline"][0]["tostoreloc"]))
        self.assertEqual(rec["sap_documents"], [])
        self.assertIsNone(rec["proposal"])


class ExecutedDocumentsTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab().start()
        props = cls.lab.scan()
        cls.sto = next(p for p in props if p["item"] == "SEAL-3300" and p["type"] == "transfer")
        cls.lab.orch.approve(cls.sto["id"], "Marcus Bell", "test", execute=True, dry_run=False)
        cls.eam = source.EamSource(cls.lab.orch)
        cls.invuse_no = next(s["doc"]["number"] for s in cls.lab.orch.get(cls.sto["id"])["execution"]["steps"] if (s.get("doc") or {}).get("type") == "INVUSE")

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()

    def test_invuse_links_to_the_sap_documents_of_the_same_execution(self):
        rec = records.invuse(self.eam, self.invuse_no)
        self.assertEqual(rec["status"], "COMPLETE")
        self.assertEqual(rec["lines"][0]["to_site"], "NASHUA")
        types = [d["type"] for d in rec["sap_documents"]]
        self.assertEqual(types, ["PurchaseOrder UB", "OutboundDelivery", "MaterialDocument 641", "MaterialDocument 101"])
        self.assertTrue(all(d["system"] == "SAP" and d["number"] for d in rec["sap_documents"]))
        self.assertEqual(rec["proposal"]["id"], self.sto["id"])
        p = self.lab.orch.get(self.sto["id"])
        self.assertEqual(rec["xblnr"], f"{p['key']}{p['execution']['attempt']:02d}")

    def test_inventory_of_the_moved_item_shows_the_new_balances(self):
        inv = records.inventory(self.eam, "SEAL-3300")
        room = {r["storeroom"]: r for r in inv["storerooms"]}
        self.assertEqual(room["CENTRAL"]["curbal"], 5)
        self.assertEqual(room["NASH-MAIN"]["curbal"], 4)

    def test_work_order_is_covered_after_the_transfer(self):
        wo = records.work_order(self.eam, "WO-20418")
        self.assertEqual(wo["materials"][0]["coverage"], "covered")

    def test_deep_links_from_the_proposal_open_the_matching_records(self):
        r = self.lab.get(f"/api/eam/links/{self.sto['id']}").json()
        hrefs = {l["kind"]: l["href"] for l in r["links"]}
        self.assertEqual(hrefs["workorder"], "/eam/workorder/WO-20418?site=NASHUA")
        self.assertEqual(hrefs["inventory"], "/eam/inventory/SEAL-3300")
        self.assertEqual(hrefs["invuse"], f"/eam/invuse/{self.invuse_no}")
        self.assertEqual(hrefs["live"], f"/live/{self.sto['id']}")
        self.assertEqual(hrefs["asset"], "/eam/asset/P-207A?site=NASHUA")
        self.assertTrue(all(self.lab.get(l["href"]).status_code == 200 for l in r["links"]))

    def test_pages_render_documents_in_monospace_with_system_badges(self):
        page = self.lab.get(f"/eam/invuse/{self.invuse_no}").text
        self.assertIn(f'<span class="doc big">{self.invuse_no}</span>', page)
        self.assertIn('<span class="sys MAXIMO">MAXIMO</span>', page)
        self.assertIn('<span class="sys SAP">SAP</span>', page)
        number = next(d["number"] for d in records.invuse(self.eam, self.invuse_no)["sap_documents"] if d["type"] == "MaterialDocument 641")
        self.assertIn(f'<span class="doc">{number}</span>', page)

    def test_pages_do_not_name_any_vendor_product_other_than_the_two_systems(self):
        for path in (f"/eam/invuse/{self.invuse_no}", "/eam/workorder/WO-20418?site=NASHUA", "/eam/inventory/SEAL-3300", "/eam/asset/P-207A", "/eam"):
            r = self.lab.get(path)
            self.assertEqual(r.status_code, 200, path)
            self.assertNotRegex(r.text.lower(), r"ibm maximo manage|work management|start center")

    def test_every_record_page_loads_and_unknown_ones_are_404(self):
        self.assertEqual(self.lab.get("/eam/workorder/WO-NOPE").status_code, 404)
        self.assertEqual(self.lab.get("/eam/inventory/NOPE").status_code, 404)
        self.assertEqual(self.lab.get("/eam/invuse/NOPE").status_code, 404)
        self.assertEqual(self.lab.get("/eam/asset/NOPE").status_code, 404)
        self.assertEqual(self.lab.get("/eam/workorder/%22%20or%20x").status_code, 404)

    def test_the_json_api_serves_the_same_record(self):
        j = self.lab.get("/api/eam/workorder/WO-20418").json()
        self.assertEqual(j["wonum"], "WO-20418")
        self.assertEqual(j["materials"][0]["item"], "SEAL-3300")

    def test_free_text_from_the_maintenance_system_is_escaped(self):
        self.lab.mx.state.d["workorders"][0]["description"] = "<script>alert(1)</script> bearing"
        wonum = self.lab.mx.state.d["workorders"][0]["wonum"]
        page = self.lab.get(f"/eam/workorder/{wonum}").text
        self.assertNotIn("<script>alert(1)", page)
        self.assertIn("&lt;script&gt;alert(1)&lt;/script&gt;", page)

    def test_index_lists_every_record_type(self):
        page = self.lab.get("/eam").text
        for label in ("Work orders", "Inventory", "Transfers", "Assets"):
            self.assertIn(label, page)
        self.assertIn("/eam/workorder/WO-20418", page)
        self.assertIn("/eam/asset/P-207A", page)


class MergeStatusTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab(with_console=False).start()
        props = cls.lab.scan()
        cls.merge = next(p for p in props if p["type"] == "duplicate_item")
        cls.eam = source.EamSource(cls.lab.orch)

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()

    def test_a_proposed_merge_flags_the_duplicate_and_the_survivor(self):
        m = self.merge["merge"]
        dup = records.inventory(self.eam, m["retire"][0])
        self.assertEqual(dup["status"], "ACTIVE")
        self.assertEqual(dup["duplicate"]["of"], m["survivor"])
        self.assertEqual(dup["duplicate"]["state"], "proposed")
        surv = records.inventory(self.eam, m["survivor"])
        self.assertIn(m["retire"][0], surv["survivor_of"])

    def test_an_executed_merge_shows_the_duplicate_status_set_in_maximo(self):
        self.lab.orch.approve(self.merge["id"], "Tom Brennan", "test", execute=True, dry_run=False)
        m = self.merge["merge"]
        dup = records.inventory(self.eam, m["retire"][0])
        self.assertEqual(dup["status"], "PENDOBS")
        self.assertEqual(dup["status_label"], "Pending obsolete")
        self.assertEqual(dup["duplicate"]["state"], "merged")
        self.assertEqual(dup["duplicate"]["proposal"], self.merge["id"])
        self.assertEqual(sum(r["curbal"] for r in dup["storerooms"]), 0)


if __name__ == "__main__":
    unittest.main(verbosity=2)
