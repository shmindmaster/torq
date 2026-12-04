"""Exceptions review: everything the agent could not simply move, grouped by why, each linked to its evidence.

Run:  python -I tests/test_exceptions.py"""
import os
import sys
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, TESTS)
sys.path.insert(0, LAB)
from test_e2e import CONSOLE, Lab  # noqa: E402


class TestExceptions(Lab):
    def groups(self):
        return {g["reason"]: g for g in self.o.exceptions()["groups"]}

    def test_open_exceptions_are_grouped_by_reason(self):
        self.scan()
        g = self.groups()
        self.assertTrue({"drift", "lead_time", "no_surplus", "eo_no_home", "covered_in_transit"} <= set(g), sorted(g))
        self.assertEqual({i["item"] for i in g["eo_no_home"]["items"]}, {"BRG-22210", "IMP-PMP-3X2", "PLC-AI-8", "VLV-GATE-3"})
        self.assertEqual({i["item"] for i in g["covered_in_transit"]["items"]}, {"FLT-HYD-10M"})
        self.assertEqual({i["item"] for i in g["lead_time"]["items"]}, {"PLC-1756-OB16", "SEAL-3310", "PLC-1756-IB16", "MTR-10HP-1800"})
        for grp in g.values():
            self.assertEqual(grp["count"], len(grp["items"]))
            self.assertTrue(grp["title"] and grp["explain"])
        self.assertTrue(all(i["why"] for grp in g.values() for i in grp["items"]))

    def test_each_item_links_to_its_evidence_and_appears_once(self):
        self.scan()
        ex = self.o.exceptions()
        ids = [i["id"] for g in ex["groups"] for i in g["items"]]
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(ex["total"], len(ids))
        for g in ex["groups"]:
            for i in g["items"]:
                hrefs = [e["href"] for e in i["evidence"]]
                self.assertIn(f"#/proposal/{i['id']}", hrefs)
                self.assertIn(f"#/audit/{i['id']}", hrefs)
        drift = self.groups()["drift"]["items"][0]
        self.assertTrue(any("Maximo" in f and "SAP" in f for f in drift["facts"]), drift["facts"])
        lt = next(i for i in self.groups()["lead_time"]["items"] if i["item"] == "SEAL-3310")
        self.assertIn("lead time", lt["why"].lower())
        self.assertTrue(any("WO-10473" in f for f in lt["facts"]), lt["facts"])

    def test_a_plain_transfer_is_not_an_exception(self):
        self.scan()
        items = {i["item"] for g in self.o.exceptions()["groups"] for i in g["items"] if i["type"] == "transfer"}
        self.assertNotIn("SEAL-3300", items)

    def test_a_human_rejection_shows_who_and_why(self):
        p = self.pick(self.scan(), "SEAL-3300")
        self.o.reject(p["id"], "Marcus Bell", "Outage cancelled, keep the seals at Pasadena")
        item = next(i for i in self.groups()["rejected"]["items"] if i["id"] == p["id"])
        self.assertIn("Outage cancelled", item["why"])
        self.assertIn("Marcus Bell", item["why"])

    def test_a_failed_execution_shows_the_failing_step_and_leaves_the_open_groups(self):
        p = self.pick(self.scan(), "BRG-6204")
        self.inject("complete")
        r = self.o.approve(p["id"], "Luis Ortega", "x", execute=True, dry_run=False)
        self.assertEqual(r["execution"]["status"], "compensated")
        item = next(i for i in self.groups()["execution_failed"]["items"] if i["id"] == p["id"])
        self.assertIn("compensated", item["why"])
        self.assertTrue(any(e["href"] == f"#/execution/{p['id']}" for e in item["evidence"]))

    def test_route(self):
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        self.scan()
        d = self.http.get(f"http://127.0.0.1:{srv.server_address[1]}/api/exceptions").json()
        self.assertTrue(d["groups"] and d["total"] >= 10)


if __name__ == "__main__":
    unittest.main(verbosity=2)
