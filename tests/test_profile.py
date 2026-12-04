"""The fictional customer (data/customer_profile.json) is the single source for the synthetic data, notifications, delivery documents,
the audit trail and the console. No real company or person appears.

Run:  python -I tests/test_profile.py"""
import datetime as dt
import json
import os
import re
import sys
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, TESTS)
sys.path.insert(0, LAB)
sys.path.insert(0, os.path.join(LAB, "data"))
import generate  # noqa: E402
import test_fulfilment as TF  # noqa: E402
from test_e2e import CONSOLE  # noqa: E402

from agent.profile import Profile  # noqa: E402

PEOPLE = {"Dana Whitfield": "Maintenance Planner", "Luis Ortega": "Storeroom Lead", "Priya Raman": "Reliability Engineer", "Marcus Bell": "Maintenance Manager",
          "Elaine Cho": "Plant Controller", "Tom Brennan": "Master Data Steward", "Kevin Doyle": "Buyer"}
ASSETS = {"P-207A", "R-3", "D-110", "CV-14", "K-301", "AG-12"}


class TestProfile(unittest.TestCase):
    def setUp(self):
        self.pf = Profile()

    def test_customer_plants_and_storage_locations_match_the_sap_mapping(self):
        self.assertEqual(self.pf.customer["name"], "Ostrander Specialty Chemicals, Inc.")
        self.assertEqual((self.pf.plant_name("1710"), self.pf.plant_name("1720")), ("Pasadena Works", "Geismar Works"))
        self.assertEqual((self.pf.sloc_name("1710", "171A"), self.pf.sloc_name("1710", "171B"), self.pf.sloc_name("1720", "172A")),
                         ("Main Stores", "Unit 2 Satellite Crib", "Main Stores"))
        with open(os.path.join(LAB, "config", "mapping.json"), encoding="utf-8") as f:
            for s in json.load(f)["storerooms"]:
                self.assertIn(s["sloc"], self.pf.plants[s["plant"]]["slocs"], s)
                self.assertEqual(self.pf.plants[s["plant"]]["site"], s["site"])

    def test_seven_people_with_roles_titles_and_fictional_emails(self):
        self.assertEqual({p["name"]: p["title"] for p in self.pf.people}, PEOPLE)
        for p in self.pf.people:
            self.assertTrue(self.pf.email(p).endswith("@ostrander-chem.example"), p)
        self.assertEqual(self.pf.who("marcus")["name"], "Marcus Bell")
        self.assertIsNone(self.pf.who("policy:auto-approve"))

    def test_approver_follows_the_rules_in_the_brief(self):
        a = lambda **k: self.pf.approver_for(k)["name"]  # noqa: E731
        self.assertEqual(a(type="transfer", criticality="A", value=100), "Marcus Bell")
        self.assertEqual(a(type="transfer", criticality="B", value=9600), "Marcus Bell")
        self.assertEqual(a(type="duplicate_item", criticality="B", value=161), "Tom Brennan")
        self.assertEqual(a(type="requisition", criticality="B", value=100), "Kevin Doyle")
        self.assertEqual(a(type="transfer", criticality="B", value=66, **{"from": {"site": "BEDFORD"}}), "Luis Ortega")


class TestGenerator(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.d = generate.build(dt.date(2026, 12, 2))
        cls.d2 = generate.build(dt.date(2026, 12, 2))

    def test_deterministic(self):
        self.assertEqual(json.dumps(self.d, sort_keys=True), json.dumps(self.d2, sort_keys=True))

    def test_every_work_order_has_a_profile_asset_text_priority_crew_and_a_due_date(self):
        tags = set(Profile().assets)
        self.assertTrue(ASSETS <= {w["asset"] for w in self.d["workorders"]})
        for w in self.d["workorders"]:
            self.assertIn(w["asset"], tags, w)
            self.assertTrue(w["description"].startswith(w["asset"]), w)
            self.assertTrue(w["crew"] and w["priority"] in (1, 2, 3) and w["due_date"] >= "2026-12-02", w)
        wo = next(w for w in self.d["workorders"] if w["wonum"] == "WO-20418")
        self.assertEqual(wo["description"], "P-207A mechanical seal leak, replace seal, planned outage Thu")
        self.assertEqual(wo["site"], "NASHUA")

    def test_no_generic_asset_ids_or_placeholder_cities_remain(self):
        blob = json.dumps(self.d)
        self.assertNotRegex(blob, r"AST-\d|\bPMP-\d{3}|Baton Rouge|FAN-032|CNV-0")

    def test_dataset_supports_a_working_week_of_proposals(self):
        self.assertEqual(len(self.d["items"]), 44)  # unchanged item master
        self.assertGreaterEqual(len(self.d["workorders"]), 30)


class TestConsumers(TF.FulfilmentCase):
    def test_notifications_are_addressed_by_name_and_role(self):
        r = self.run_sto()
        n = {x["role"]: x for x in r["execution"]["notifications"]}
        self.assertIn("Luis Ortega", n["origin_warehouse"]["to"])
        self.assertIn("Storeroom Lead", n["origin_warehouse"]["to"])
        self.assertIn("luis.ortega@ostrander-chem.example", n["origin_warehouse"]["to"])
        self.assertIn("Dana Whitfield", n["destination_planner"]["to"])
        self.assertIn("Priya Raman", n["maintenance_requester"]["to"])
        self.assertTrue(n["origin_warehouse"]["body"].startswith("Hello Luis,"))
        self.assertIn("Pasadena Works", n["origin_warehouse"]["body"])
        self.assertIn("Geismar Works", n["destination_planner"]["body"])
        self.assertNotRegex(json.dumps(n), r"lab\.invalid|Houston Works")

    def test_controller_is_copied_when_valuation_changes_between_plants(self):
        self.cfg.mapping["valuation_factor"] = {"1720": 1.1}
        r = self.run_sto()
        self.assertIn("Elaine Cho", json.dumps(r["execution"]["notifications"]))
        self.assertTrue(any("price difference" in x["body"].lower() for x in r["execution"]["notifications"]))

    def test_delivery_note_and_label_carry_plant_names_and_addresses(self):
        r = self.run_sto()
        d = os.path.join(self.cfg.runtime_dir, "docs", r["id"])
        for f in ("delivery_note.html", "label.html"):
            html = open(os.path.join(d, f), encoding="utf-8").read()
            for needle in ("Pasadena Works", "Geismar Works", "2200 Bayway Industrial Drive", "8800 River Road Industrial Parkway", "Ostrander Specialty Chemicals"):
                self.assertIn(needle, html, (f, needle))

    def test_decisions_record_the_approvers_role_and_the_audit_carries_it(self):
        p = self.pick(self.scan(), "SEAL-3300")
        self.o.approve(p["id"], "Marcus Bell", "Approved, outage window Thu 06:00", execute=True, dry_run=False)
        dec = self.o.get(p["id"])["decisions"][-1]
        self.assertEqual((dec["who"], dec["role"]), ("Marcus Bell", "Maintenance Manager"))
        ev = self.audit(event="decision", proposal=p["id"])[0]
        self.assertEqual(ev["role"], "Maintenance Manager")

    def test_proposal_names_the_expected_approver_from_the_roles(self):
        props = self.scan()
        self.assertEqual(self.pick(props, "SEAL-3300")["approval"]["approver"]["name"], "Marcus Bell")
        self.assertEqual(self.pick(props, "BRG-6205", "duplicate_item")["approval"]["approver"]["name"], "Tom Brennan")
        self.assertEqual(self.pick(props, "PLC-1756-IB16", "requisition")["approval"]["approver"]["name"], "Kevin Doyle")
        self.assertEqual(self.pick(props, "VFD-ACS580-15")["approval"]["approver"]["role"], "maintenance_manager")


class TestConsoleProfile(TF.FulfilmentCase):
    def test_profile_route_and_overview_use_display_names(self):
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        d = self.http.get(base + "/api/profile").json()
        self.assertEqual(d["customer"]["name"], "Ostrander Specialty Chemicals, Inc.")
        self.assertEqual(len(d["people"]), 7)
        self.assertTrue(all(p["email"].endswith("@ostrander-chem.example") for p in d["people"]))
        ov = self.http.get(base + "/api/overview").json()
        names = {s["storeroom"]: s["label"] for s in ov["storerooms"]}
        self.assertEqual(names, {"CENTRAL": "Pasadena Works / Main Stores", "SATELLITE": "Pasadena Works / Unit 2 Satellite Crib", "NASH-MAIN": "Geismar Works / Main Stores"})
        page = self.http.get(base + "/").text
        self.assertNotRegex(page, r"Baton Rouge|Houston Works")


if __name__ == "__main__":
    unittest.main(verbosity=2)
