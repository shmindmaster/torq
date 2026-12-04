"""Seed data: the planted 6205 master-data cluster (and the existing 6310 pair) exist, existing scenarios are untouched, and the
real-SAP seed and material map know the new materials.

Run:  python -I tests/test_seed.py"""
import json
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, LAB)
sys.path.insert(0, os.path.join(LAB, "data"))
import datetime as dt  # noqa: E402

import generate  # noqa: E402
import sap_seed_real  # noqa: E402

from agent import harmonize as hz  # noqa: E402

NEW_ITEMS = ["BRG-6205-B", "BRG-6205-FAG", "BRG-6205-NSK", "BRG-6205-GEN"]


def dataset():
    return generate.build(dt.date(2026, 12, 2))


def clusters(d):
    sr = {"CENTRAL": ("BEDFORD", "1710", "171A"), "SATELLITE": ("BEDFORD", "1710", "171B"), "NASH-MAIN": ("NASHUA", "1720", "172A")}
    cost = {i["itemnum"]: i["unit_cost"] for i in d["items"]}
    stock = {}
    for b in d["balances"]:
        site, plant, sloc = sr[b["storeroom"]]
        stock.setdefault(b["itemnum"], []).append({"itemnum": b["itemnum"], "storeroom": b["storeroom"], "site": site, "plant": plant, "sloc": sloc,
                                                   "qty": b["curbal"], "unit_cost": cost[b["itemnum"]], "sap_qty": b["curbal"]})
    items = [{"itemnum": i["itemnum"], "description": i["description"], "manufacturer": i["manufacturer"], "mpn": i["mpn"], "status": "ACTIVE", "commodity": i["unspsc"]}
             for i in d["items"]]
    return hz.build_clusters(items, stock, hz.load_interchange(), {"merge_min": 0.9, "block_min": 0.75})


class TestSeed(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = dataset()

    def test_four_new_items_with_different_names_makers_and_mpn_formats(self):
        by = {i["itemnum"]: i for i in self.d["items"]}
        self.assertEqual(len(by), 44)
        self.assertTrue(all(n in by for n in NEW_ITEMS))
        self.assertEqual({by[n]["manufacturer"] for n in NEW_ITEMS[:3]} | {by["BRG-6205"]["manufacturer"]}, {"SKF", "S.K.F.", "FAG", "NSK Ltd."})
        self.assertEqual(len({by[n]["description"] for n in NEW_ITEMS + ["BRG-6205"]}), 5)

    def test_the_6205_cluster_is_found_with_a_survivor_and_stock_on_several_members(self):
        cl = {c["survivor"]: c for c in clusters(self.d) if c["kind"] == "confirmed"}
        self.assertEqual(set(cl), {"BRG-6205", "BRG-6310-SKF"})
        c = cl["BRG-6205"]
        self.assertEqual({m["itemnum"] for m in c["members"] if m["role"] == "duplicate"}, {"BRG-6205-B", "BRG-6205-FAG", "BRG-6205-NSK"})
        self.assertEqual(c["review"], ["BRG-6205-GEN"])
        self.assertGreater(sum(1 for m in c["members"] if m["on_hand"] > 0), 2)
        self.assertEqual(c["warnings"], [])
        self.assertEqual(len(c["merge_lines"]), 4)
        self.assertEqual({"normalized_mpn", "interchange"}, {e["type"] for e in c["evidence"]} & {"normalized_mpn", "interchange"})
        self.assertEqual(set(c["retire"]), {"BRG-6205-B", "BRG-6205-FAG", "BRG-6205-NSK"})

    def test_the_6310_pair_is_still_a_cluster_and_nothing_else_clusters(self):
        cl = clusters(self.d)
        self.assertEqual(sorted(c["survivor"] for c in cl if c["kind"] == "confirmed"), ["BRG-6205", "BRG-6310-SKF"])
        self.assertEqual([c for c in cl if c["kind"] == "review"], [])
        six = next(c for c in cl if c["survivor"] == "BRG-6310-SKF")
        self.assertEqual(six["retire"], ["BRG-6310"])

    def test_existing_hero_balances_are_untouched(self):
        bal = {(b["itemnum"], b["storeroom"]): b["curbal"] for b in self.d["balances"]}
        self.assertEqual((bal[("BRG-6205", "CENTRAL")], bal[("BRG-6205", "SATELLITE")], bal[("BRG-6205", "NASH-MAIN")]), (18, 1, 6))
        self.assertEqual((bal[("SEAL-3300", "CENTRAL")], bal[("BLT-B68", "SATELLITE")]), (9, 8))

    def test_new_items_have_no_work_orders_and_are_never_short(self):
        wo_items = {m["itemnum"] for w in self.d["workorders"] for m in w["materials"]}
        self.assertFalse(set(NEW_ITEMS) & wo_items)
        for b in self.d["balances"]:
            if b["itemnum"] in NEW_ITEMS:
                self.assertGreaterEqual(b["curbal"], b["sstock"])

    def test_every_item_has_stock_in_sap_matching_maximo(self):
        sap = {(r["material"], r["sloc"]): r["qty"] for r in self.d["sap_stock"]}
        for n in NEW_ITEMS:
            self.assertTrue(any(k[0] == n for k in sap), n)


class TestRealSapSeed(unittest.TestCase):
    def test_new_materials_are_in_the_loader_and_the_real_map(self):
        with open(os.path.join(LAB, "config", "material_map.json"), encoding="utf-8") as f:
            real = json.load(f)["real_map"]
        for n in NEW_ITEMS:
            self.assertIn(n, sap_seed_real.NEW)
            self.assertEqual(real[n], sap_seed_real.NEW[n])
        self.assertEqual(real["BRG-6205"], "SP001")
        self.assertEqual(len(set(real.values())), len(real))  # no two items share a SAP material

    def test_create_and_stock_jobs_cover_the_new_materials(self):
        mats = {c["structs_in"]["HEADDATA"]["MATERIAL"] for c in sap_seed_real.create_calls()}
        self.assertTrue({sap_seed_real.NEW[n] for n in NEW_ITEMS} <= mats)
        rows = sap_seed_real.stock_call()["tables_in"]["GOODSMVT_ITEM"]
        self.assertTrue({sap_seed_real.NEW[n] for n in NEW_ITEMS} <= {r["MATERIAL"] for r in rows})


if __name__ == "__main__":
    unittest.main(verbosity=2)
