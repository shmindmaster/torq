"""Site onboarding wizard (agent/onboarding + console/onboarding): connection tests, mapping and material suggestions, policy validation,
a dry-run first scan and Save with an audit entry. Both mocks run in-process on ephemeral ports.

Run:  python -m pytest tests/test_onboarding.py -q"""
import hashlib
import json
import os
import sys
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS)
from connector_lab import ConnectorLab  # noqa: E402

from agent.onboarding import connect, mapping, materials, policy, probe, save, scan  # noqa: E402
from agent.profile import Profile  # noqa: E402


class ConnectTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab(with_console=False).start()

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()

    def test_sap_connection_lists_the_odata_and_soap_services_found(self):
        r = connect.test_sap(self.lab.sap_url, "100", "mock", self.lab.cfg.runtime_dir, "MOCKUSER", "mock")
        self.assertTrue(r["ok"], r)
        by_name = {s["name"]: s for s in r["services"]}
        self.assertEqual(by_name["API_MATERIAL_STOCK_SRV"]["protocol"], "OData v2")
        self.assertTrue(by_name["API_MATERIAL_STOCK_SRV"]["found"])
        self.assertTrue(by_name["API_MATERIAL_DOCUMENT_SRV"]["found"])
        self.assertEqual(by_name["SOAP RFC (/sap/bc/soap/rfc)"]["protocol"], "SOAP RFC")
        self.assertTrue(by_name["SOAP RFC (/sap/bc/soap/rfc)"]["found"])
        self.assertEqual(r["mode"], "mock")
        self.assertEqual(r["client"], "100")

    def test_sap_connection_to_a_dead_port_fails_cleanly(self):
        r = connect.test_sap("http://127.0.0.1:9", "100", "mock", self.lab.cfg.runtime_dir, "MOCKUSER", "mock")
        self.assertFalse(r["ok"])
        self.assertTrue(r["error"])

    def test_mock_mode_refuses_a_remote_url(self):
        r = connect.test_sap("https://sap.example.invalid:44300", "100", "mock", self.lab.cfg.runtime_dir)
        self.assertFalse(r["ok"])
        self.assertIn("loopback", r["error"])

    def test_real_mode_without_credentials_names_the_variables_and_sends_nothing(self):
        env = {k: v for k, v in os.environ.items() if k not in ("SAP_USER", "SAP_PASSWORD")}
        with mock.patch.dict(os.environ, env, clear=True):
            r = connect.test_sap("https://sap.example.invalid:44300", "100", "real", self.lab.cfg.runtime_dir)
        self.assertFalse(r["ok"])
        self.assertIn("SAP_PASSWORD", r["error"])

    def test_unknown_mode_is_rejected(self):
        r = connect.test_sap(self.lab.sap_url, "100", "staging", self.lab.cfg.runtime_dir)
        self.assertFalse(r["ok"])
        self.assertIn("mode", r["error"])

    def test_maximo_connection_lists_sites_and_storerooms(self):
        r = connect.test_maximo(self.lab.mx_url, self.lab.cfg.runtime_dir, apikey="mock-lab-apikey-4H9K")
        self.assertTrue(r["ok"], r)
        self.assertEqual(r["sites"], ["BEDFORD", "NASHUA"])
        self.assertEqual([(s["site"], s["storeroom"]) for s in r["storerooms"]],
                         [("BEDFORD", "CENTRAL"), ("BEDFORD", "SATELLITE"), ("NASHUA", "NASH-MAIN")])
        self.assertGreater(r["counts"]["items"], 30)

    def test_maximo_wrong_key_is_reported_without_echoing_the_key(self):
        r = connect.test_maximo(self.lab.mx_url, self.lab.cfg.runtime_dir, apikey="wrong-key-SECRET-1234")
        self.assertFalse(r["ok"])
        self.assertNotIn("SECRET", str(r))


class MappingTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab(with_console=False).start()
        cls.sap, cls.mx = probe.clients(cls.lab.cfg)
        cls.profile = Profile()

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()

    def suggest(self, current=None):
        locs = mapping.sap_locations(self.sap)
        rooms = mapping.maximo_storerooms(self.mx)
        return mapping.suggest(rooms, locs, self.profile, current or [], self.lab.cfg.material)

    def test_discovers_sap_plants_and_storage_locations_with_their_materials(self):
        locs = mapping.sap_locations(self.sap)
        self.assertEqual(sorted(locs), [("1710", "171A"), ("1710", "171B"), ("1720", "172A")])
        self.assertIn("SEAL-3300", locs[("1710", "171A")])

    def test_discovers_maximo_storerooms_with_their_items(self):
        rooms = {(r["site"], r["storeroom"]): r for r in mapping.maximo_storerooms(self.mx)}
        self.assertEqual(sorted(rooms), [("BEDFORD", "CENTRAL"), ("BEDFORD", "SATELLITE"), ("NASHUA", "NASH-MAIN")])
        self.assertIn("SEAL-3300", rooms[("BEDFORD", "CENTRAL")]["items"])

    def test_suggests_the_right_storage_location_for_each_storeroom_with_a_confidence(self):
        rows = {r["storeroom"]: r for r in self.suggest()}
        self.assertEqual((rows["CENTRAL"]["suggestion"]["plant"], rows["CENTRAL"]["suggestion"]["sloc"]), ("1710", "171A"))
        self.assertEqual((rows["SATELLITE"]["suggestion"]["plant"], rows["SATELLITE"]["suggestion"]["sloc"]), ("1710", "171B"))
        self.assertEqual((rows["NASH-MAIN"]["suggestion"]["plant"], rows["NASH-MAIN"]["suggestion"]["sloc"]), ("1720", "172A"))
        for r in rows.values():
            self.assertGreaterEqual(r["suggestion"]["confidence"], 0.8)
            self.assertEqual(r["suggestion"]["level"], "high")

    def test_every_suggestion_explains_its_signals(self):
        row = next(r for r in self.suggest() if r["storeroom"] == "SATELLITE")
        signals = {s["signal"] for s in row["suggestion"]["signals"]}
        self.assertEqual(signals, {"site", "name", "stock"})

    def test_a_storage_location_is_suggested_once(self):
        slocs = [(r["suggestion"]["plant"], r["suggestion"]["sloc"]) for r in self.suggest() if r["suggestion"]]
        self.assertEqual(len(slocs), len(set(slocs)))

    def test_marks_rows_that_already_match_the_configured_mapping(self):
        rows = {r["storeroom"]: r for r in self.suggest(self.lab.cfg.storerooms)}
        self.assertTrue(all(r["status"] == "configured" for r in rows.values()))

    def test_without_site_hints_the_confidence_is_lower_and_never_certain(self):
        class Bare:
            plants = {}
        rows = mapping.suggest(mapping.maximo_storerooms(self.mx), mapping.sap_locations(self.sap), Bare(), [], self.lab.cfg.material)
        for r in rows:
            if r["suggestion"]:
                self.assertLess(r["suggestion"]["confidence"], 0.6)
                self.assertNotEqual(r["suggestion"]["level"], "high")

    def test_a_storeroom_with_no_plausible_location_stays_unmatched(self):
        rooms = [{"site": "DALLAS", "storeroom": "ZZZ-VAULT", "items": {"NOPE-1"}}]
        rows = mapping.suggest(rooms, {("1710", "171A"): {"SEAL-3300"}}, self.profile, [], self.lab.cfg.material)
        self.assertIsNone(rows[0]["suggestion"])
        self.assertEqual(rows[0]["status"], "unmatched")


class MaterialTests(unittest.TestCase):
    ITEMS = [{"itemnum": "BRG-6205", "description": "bearing"}, {"itemnum": "SEAL-3300", "description": "seal"},
             {"itemnum": "GSK 150", "description": "gasket"}, {"itemnum": "ODD-1", "description": "no match"},
             {"itemnum": "NEW-7", "description": "imported"}]
    SAP = {"BRG-6205", "SEAL-3300", "GSK-150", "M-0007"}

    def test_auto_match_by_exact_and_normalized_number_with_a_match_rate_report(self):
        r = materials.match(self.ITEMS, self.SAP, {})
        by = {x["item"]: x for x in r["rows"]}
        self.assertEqual((by["BRG-6205"]["method"], by["BRG-6205"]["confidence"]), ("exact", 1.0))
        self.assertEqual((by["GSK 150"]["method"], by["GSK 150"]["material"]), ("normalized", "GSK-150"))
        self.assertEqual(by["ODD-1"]["method"], "none")
        self.assertEqual(r["summary"]["total"], 5)
        self.assertEqual(r["summary"]["matched"], 3)
        self.assertAlmostEqual(r["summary"]["match_rate"], 0.6)
        self.assertEqual(r["summary"]["by_method"], {"exact": 2, "normalized": 1, "none": 2})
        self.assertEqual([u["item"] for u in r["unmatched"]], ["ODD-1", "NEW-7"])

    def test_configured_entries_are_kept_when_the_material_exists(self):
        r = materials.match(self.ITEMS, self.SAP, {"ODD-1": "M-0007"})
        row = next(x for x in r["rows"] if x["item"] == "ODD-1")
        self.assertEqual((row["method"], row["material"]), ("configured", "M-0007"))

    def test_a_configured_material_missing_in_sap_is_flagged_not_trusted(self):
        r = materials.match(self.ITEMS, self.SAP, {"ODD-1": "M-9999"})
        row = next(x for x in r["rows"] if x["item"] == "ODD-1")
        self.assertEqual(row["method"], "none")
        self.assertIn("M-9999", row["note"])

    def test_import_rows_override_and_are_validated_against_sap(self):
        rows, errors = materials.parse_import("itemnum,matnr\nNEW-7,M-0007\nODD-1,M-8888\n,M-1\nBROKEN\n")
        self.assertEqual(rows, {"NEW-7": "M-0007", "ODD-1": "M-8888"})
        self.assertEqual(len(errors), 2)
        r = materials.match(self.ITEMS, self.SAP, {}, imported=rows)
        by = {x["item"]: x for x in r["rows"]}
        self.assertEqual((by["NEW-7"]["method"], by["NEW-7"]["material"]), ("import", "M-0007"))
        self.assertEqual(by["ODD-1"]["method"], "none")
        self.assertIn("M-8888", by["ODD-1"]["note"])

    def test_the_resulting_map_lists_only_items_that_differ_from_identity(self):
        r = materials.match(self.ITEMS, self.SAP, {}, imported={"NEW-7": "M-0007"})
        self.assertEqual(r["material_map"], {"GSK 150": "GSK-150", "NEW-7": "M-0007"})


class PolicyTests(unittest.TestCase):
    CURRENT = {"approval_value_threshold": 5000, "always_approve_criticality": ["A"], "eo_idle_months": 18, "sto_mode": "two_step",
               "auto_approve": {"enabled": True, "criticality": ["C"], "max_value": 500, "types": ["transfer"], "scopes": ["intra_plant"]},
               "requisition_requires_approval": True, "reconcile_tolerance": 0, "risk_weights": {"A": 3},
               "harmonize": {"merge_min": 0.9, "block_min": 0.75, "warn_text_min": 0.5}}

    def test_merges_valid_changes_and_lists_them(self):
        r = policy.validate(self.CURRENT, {"approval_value_threshold": 7500, "auto_approve": {"max_value": 250}, "eo_idle_months": 12}, Profile())
        self.assertEqual(r["errors"], [])
        self.assertEqual(r["policy"]["approval_value_threshold"], 7500)
        self.assertEqual(r["policy"]["auto_approve"], {"enabled": True, "criticality": ["C"], "max_value": 250, "types": ["transfer"], "scopes": ["intra_plant"]})
        self.assertEqual(r["policy"]["risk_weights"], {"A": 3})
        self.assertEqual({c["key"] for c in r["changes"]}, {"approval_value_threshold", "auto_approve.max_value", "eo_idle_months"})

    def test_rejects_bad_values_and_keeps_the_current_policy(self):
        r = policy.validate(self.CURRENT, {"approval_value_threshold": -1, "eo_idle_months": "soon", "sto_mode": "three_step",
                                           "always_approve_criticality": ["Z"], "harmonize": {"merge_min": 0.5, "block_min": 0.8}}, Profile())
        keys = {e["key"] for e in r["errors"]}
        self.assertEqual(keys, {"approval_value_threshold", "eo_idle_months", "sto_mode", "always_approve_criticality", "harmonize.merge_min"})
        self.assertEqual(r["policy"], self.CURRENT)

    def test_unknown_settings_are_refused(self):
        r = policy.validate(self.CURRENT, {"risk_weights": {"A": 9}, "make_everything_auto": True}, Profile())
        self.assertEqual({e["key"] for e in r["errors"]}, {"risk_weights", "make_everything_auto"})

    def test_approvers_come_from_the_customer_profile(self):
        r = policy.validate(self.CURRENT, {}, Profile())
        by = {a["category"]: a for a in r["approvers"]}
        self.assertEqual(by["critical"]["person"], "Marcus Bell")
        self.assertEqual(by["merge"]["person"], "Tom Brennan")
        self.assertEqual(by["requisition"]["person"], "Kevin Doyle")
        self.assertEqual(by["default"]["title"], "Storeroom Lead")


def sha(path):
    with open(path, "rb") as f:
        return hashlib.sha256(f.read()).hexdigest()


class FirstScanTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab(with_console=False).start()

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()

    def run_scan(self, **draft):
        return scan.first_scan(self.lab.orch, draft)

    def test_dry_run_reports_duplicates_shortages_eo_and_drift_with_projected_value(self):
        r = self.run_scan()
        f = r["findings"]
        self.assertGreaterEqual(f["duplicates"]["clusters"], 1)
        self.assertGreaterEqual(f["duplicates"]["duplicate_items"], 1)
        self.assertGreaterEqual(f["shortages"]["short_positions"], 3)
        self.assertGreaterEqual(f["eo"]["items"], 1)
        self.assertGreater(f["eo"]["value"], 0)
        self.assertEqual(f["drift"]["items"], 1)
        v = r["projected_value"]
        self.assertGreater(v["total"], 0)
        self.assertEqual(round(sum(c["value"] for c in v["categories"]), 2), v["total"])
        self.assertTrue(r["dry_run"])

    def test_writes_no_proposal_and_no_proposal_audit_entries(self):
        before = len(self.lab.orch.store.load())
        self.run_scan()
        self.assertEqual(len(self.lab.orch.store.load()), before)
        self.assertEqual([r for r in self.lab.orch.audit.read(100000) if r["event"] == "proposal_created"], [])
        self.assertEqual(self.lab.orch.audit.read(100000, event="onboarding_first_scan")[-1]["dry_run"], True)

    def test_the_draft_policy_is_what_the_scan_applies(self):
        base = self.run_scan()["findings"]["eo"]["items"]
        wider = self.run_scan(policy={"eo_idle_months": 1})["findings"]["eo"]["items"]
        self.assertGreater(wider, base)

    def test_an_invalid_draft_policy_is_refused(self):
        with self.assertRaises(scan.DraftError):
            self.run_scan(policy={"approval_value_threshold": -5})


class SaveTests(unittest.TestCase):
    def setUp(self):
        self.lab = ConnectorLab(with_console=False).start()
        self.dir = self.lab.config_dir
        self.paths = {n: os.path.join(self.dir, n) for n in ("mapping.json", "policy.json", "material_map.json")}

    def tearDown(self):
        self.lab.stop()

    def draft(self, **over):
        d = {"connections": {"sap": {"base_url": self.lab.sap_url, "client": "100", "mode": "mock"}, "maximo": {"base_url": self.lab.mx_url}},
             "mapping": [dict(s) for s in self.lab.cfg.storerooms], "policy": {"approval_value_threshold": 7500},
             "material_map": {"BRG-6205": "BRG-6205", "GSK 150": "GSK-150"}, "match_rate": 0.97}
        d.update(over)
        return d

    def test_nothing_is_written_until_save(self):
        before = {n: sha(p) for n, p in self.paths.items()}
        scan.first_scan(self.lab.orch, self.draft())
        self.assertEqual({n: sha(p) for n, p in self.paths.items()}, before)
        self.assertFalse(os.path.exists(os.path.join(self.dir, "site_onboarding.json")))

    def test_save_writes_the_config_files_and_one_audit_entry_with_hashes(self):
        old_mapping_sha = sha(self.paths["mapping.json"])
        rec = save.save(self.lab.orch, self.dir, self.draft(), "Tom Brennan", confirm_policy=True)
        with open(self.paths["policy.json"], encoding="utf-8") as f:
            self.assertEqual(json.load(f)["approval_value_threshold"], 7500)
        with open(self.paths["material_map.json"], encoding="utf-8") as f:
            mm = json.load(f)
        self.assertEqual(mm["map"], {"GSK 150": "GSK-150"})
        self.assertEqual(mm["real_map"]["BRG-6205"], "SP001")
        with open(os.path.join(self.dir, "site_onboarding.json"), encoding="utf-8") as f:
            site = json.load(f)
        self.assertEqual(site["saved_by"], "Tom Brennan")
        self.assertEqual(site["sap"], {"base_url": self.lab.sap_url, "client": "100", "mode": "mock"})
        rows = self.lab.orch.audit.read(100000, event="onboarding_saved")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]["actor"], "Tom Brennan")
        self.assertEqual(rows[0]["files"]["policy.json"]["after"], sha(self.paths["policy.json"]))
        self.assertEqual(rows[0]["files"]["mapping.json"]["before"], old_mapping_sha)
        self.assertEqual(rec["audit"]["event"], "onboarding_saved")
        self.assertNotIn("apikey", json.dumps(rows[0]).lower())

    def test_save_applies_the_policy_to_the_running_agent(self):
        save.save(self.lab.orch, self.dir, self.draft(), "Tom Brennan", confirm_policy=True)
        self.assertEqual(self.lab.orch.cfg.policy["approval_value_threshold"], 7500)

    def test_save_applies_a_new_mapping_to_the_running_agent(self):
        mapping_rows = [dict(s) for s in self.lab.cfg.storerooms]
        mapping_rows[0]["sloc"] = "171C"
        save.save(self.lab.orch, self.dir, self.draft(mapping=mapping_rows), "Tom Brennan", confirm_policy=True)
        self.assertEqual(self.lab.orch.cfg.loc("CENTRAL")["sloc"], "171C")
        with open(self.paths["mapping.json"], encoding="utf-8") as f:
            saved = json.load(f)
        self.assertEqual(saved["company_code"], "1710")
        self.assertEqual(saved["storerooms"][0]["sloc"], "171C")

    def test_an_invalid_draft_writes_nothing_and_audits_nothing(self):
        before = {n: sha(p) for n, p in self.paths.items()}
        for bad in (self.draft(policy={"sto_mode": "teleport"}),
                    self.draft(mapping=[{"site": "BEDFORD", "storeroom": "CENTRAL", "plant": "1710", "sloc": "171A"},
                                        {"site": "BEDFORD", "storeroom": "SATELLITE", "plant": "1710", "sloc": "171A"}]),
                    self.draft(mapping=[{"site": "BEDFORD", "storeroom": "", "plant": "1710", "sloc": "171A"}]),
                    self.draft(mapping=[])):
            with self.assertRaises(save.DraftError):
                save.save(self.lab.orch, self.dir, bad, "Tom Brennan", confirm_policy=True)
        self.assertEqual({n: sha(p) for n, p in self.paths.items()}, before)
        self.assertEqual(self.lab.orch.audit.read(100000, event="onboarding_saved"), [])

    def test_save_requires_a_named_person(self):
        with self.assertRaises(save.DraftError):
            save.save(self.lab.orch, self.dir, self.draft(), "  ")


class OnboardingConsoleTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab().start()
        cls.lab.console.config_dir = cls.lab.config_dir
        cls.conn = {"sap": {"base_url": cls.lab.sap_url, "client": "100", "mode": "mock"}, "maximo": {"base_url": cls.lab.mx_url}}

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()

    def test_the_page_names_the_six_steps(self):
        r = self.lab.get("/onboarding")
        self.assertEqual(r.status_code, 200)
        for step in ("Connect SAP", "Connect Maximo", "Map plants and storerooms", "Map materials", "Set policy", "First scan"):
            self.assertIn(step, r.text)

    def test_the_main_console_links_to_the_wizard(self):
        self.assertIn('href="/onboarding"', self.lab.get("/").text)
        self.assertIn('href="/onboarding"', self.lab.get("/interfaces").text)

    def test_state_shows_current_connections_policy_people_and_no_saved_record(self):
        d = self.lab.get("/api/onboarding/state").json()
        self.assertEqual(d["connections"]["sap"]["mode"], "mock")
        self.assertEqual(d["connections"]["maximo"]["base_url"], self.lab.mx_url)
        self.assertEqual(d["policy"]["approval_value_threshold"], 5000)
        self.assertEqual(d["approvers"][0]["category"], "critical")
        self.assertIn("Tom Brennan", [p["name"] for p in d["people"]])
        self.assertEqual(len(d["storerooms"]), 3)
        self.assertNotIn(self.lab.cfg.maximo_apikey, json.dumps(d))

    def test_test_sap_and_test_maximo_over_http(self):
        r = self.lab.post("/api/onboarding/test-sap", self.conn["sap"]).json()
        self.assertTrue(r["ok"])
        self.assertEqual(len(r["services"]), 3)
        r = self.lab.post("/api/onboarding/test-maximo", self.conn["maximo"]).json()
        self.assertTrue(r["ok"])
        self.assertEqual(r["sites"], ["BEDFORD", "NASHUA"])
        self.assertNotIn(self.lab.cfg.maximo_apikey, json.dumps(r))

    def test_mapping_suggestions_over_http(self):
        r = self.lab.post("/api/onboarding/mapping/suggest", {"connections": self.conn}).json()
        self.assertEqual({x["storeroom"]: x["suggestion"]["sloc"] for x in r["rows"]}, {"CENTRAL": "171A", "SATELLITE": "171B", "NASH-MAIN": "172A"})
        self.assertEqual({(l["plant"], l["sloc"]) for l in r["locations"]}, {("1710", "171A"), ("1710", "171B"), ("1720", "172A")})
        self.assertEqual(next(l for l in r["locations"] if l["sloc"] == "171B")["label"], "Pasadena Works / Unit 2 Satellite Crib")

    def test_material_matching_over_http_with_an_import(self):
        r = self.lab.post("/api/onboarding/materials/match", {"connections": self.conn, "import": "itemnum,matnr\nNOT-AN-ITEM,BRG-6205\nBRG-6205"}).json()
        self.assertGreaterEqual(r["summary"]["match_rate"], 0.95)
        self.assertEqual(len(r["import_errors"]), 2)
        self.assertTrue(any("NOT-AN-ITEM" in e and "not a Maximo item" in e for e in r["import_errors"]))

    def test_policy_validation_over_http_reports_errors_by_key(self):
        r = self.lab.post("/api/onboarding/policy/validate", {"policy": {"eo_idle_months": 0}}).json()
        self.assertEqual([e["key"] for e in r["errors"]], ["eo_idle_months"])
        ok = self.lab.post("/api/onboarding/policy/validate", {"policy": {"eo_idle_months": 12}}).json()
        self.assertEqual(ok["changes"], [{"key": "eo_idle_months", "before": 18, "after": 12}])

    def test_invalid_drafts_are_400_with_a_message(self):
        r = self.lab.post("/api/onboarding/first-scan", {"policy": {"sto_mode": "teleport"}})
        self.assertEqual(r.status_code, 400)
        self.assertIn("sto_mode", r.json()["error"])


class OnboardingSaveHttpTests(unittest.TestCase):
    """Save changes the running policy, so it gets its own agent."""

    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab().start()
        cls.lab.console.config_dir = cls.lab.config_dir
        cls.conn = {"sap": {"base_url": cls.lab.sap_url, "client": "100", "mode": "mock"}, "maximo": {"base_url": cls.lab.mx_url}}

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()

    def test_first_scan_then_save_over_http(self):
        draft = {"connections": self.conn, "policy": {"approval_value_threshold": 6000}}
        scan_res = self.lab.post("/api/onboarding/first-scan", draft).json()
        self.assertTrue(scan_res["dry_run"])
        self.assertGreater(scan_res["projected_value"]["total"], 0)
        bad = self.lab.post("/api/onboarding/save", {**draft, "approver": ""})
        self.assertEqual(bad.status_code, 400)
        done = self.lab.post("/api/onboarding/save", {**draft, "approver": "Tom Brennan", "confirm_policy": True})
        self.assertEqual(done.status_code, 200)
        self.assertEqual(done.json()["saved_by"], "Tom Brennan")
        state = self.lab.get("/api/onboarding/state").json()
        self.assertEqual(state["last_saved"]["saved_by"], "Tom Brennan")
        self.assertEqual(state["policy"]["approval_value_threshold"], 6000)


if __name__ == "__main__":
    unittest.main(verbosity=2)
