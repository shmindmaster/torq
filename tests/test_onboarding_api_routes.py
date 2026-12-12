"""JSON contract of the routes the separate product UI calls: /api/onboarding/..., /api/eam/... and /api/live/... Each route is called over HTTP and its
top-level keys and the keys of its first list item are checked, so the README's API table cannot drift from the code.

Run:  python -m pytest tests/test_onboarding_api_routes.py -q"""
import os
import sys
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS)
from connector_lab import ConnectorLab  # noqa: E402


class ApiContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.lab = ConnectorLab().start()
        cls.lab.console.config_dir = cls.lab.config_dir
        props = cls.lab.scan()
        cls.sto = next(p for p in props if p["item"] == "SEAL-3300" and p["type"] == "transfer")
        cls.lab.orch.approve(cls.sto["id"], "Marcus Bell", "test", execute=True, dry_run=False)
        cls.conn = {"sap": {"base_url": cls.lab.sap_url, "client": "100", "mode": "mock"}, "maximo": {"base_url": cls.lab.mx_url}}
        cls.invuse = next(s["doc"]["number"] for s in cls.lab.orch.get(cls.sto["id"])["execution"]["steps"] if s["step"] == "MX_INVUSE_CREATE")

    @classmethod
    def tearDownClass(cls):
        cls.lab.stop()

    def check(self, response, keys, list_key=None, item_keys=()):
        self.assertEqual(response.status_code, 200, response.text)
        self.assertIn("application/json", response.headers["Content-Type"])
        body = response.json()
        self.assertLessEqual(set(keys), set(body), f"missing {set(keys) - set(body)}")
        if list_key:
            self.assertTrue(body[list_key], f"{list_key} is empty")
            self.assertLessEqual(set(item_keys), set(body[list_key][0]), f"missing {set(item_keys) - set(body[list_key][0])}")
        return body

    # ---- onboarding
    def test_onboarding_state(self):
        self.check(self.lab.get("/api/onboarding/state"), ["connections", "storerooms", "policy", "approvers", "people", "customer", "last_saved"], "approvers", ["category", "role", "person", "title", "email"])

    def test_onboarding_test_sap(self):
        self.check(self.lab.post("/api/onboarding/test-sap", self.conn["sap"]), ["system", "ok", "mode", "client", "latency_ms", "services", "error"], "services", ["name", "protocol", "path", "found", "status", "note"])

    def test_onboarding_test_maximo(self):
        self.check(self.lab.post("/api/onboarding/test-maximo", self.conn["maximo"]), ["system", "ok", "sites", "storerooms", "counts"], "storerooms", ["site", "storeroom", "description", "status"])

    def test_onboarding_mapping_suggest(self):
        b = self.check(self.lab.post("/api/onboarding/mapping/suggest", {"connections": self.conn}), ["rows", "locations"], "rows", ["site", "storeroom", "items", "current", "suggestion", "alternatives", "status"])
        self.assertLessEqual({"plant", "sloc", "confidence", "level", "signals"}, set(b["rows"][0]["suggestion"]))
        self.assertLessEqual({"plant", "sloc", "label", "materials"}, set(b["locations"][0]))

    def test_onboarding_materials_match(self):
        self.check(self.lab.post("/api/onboarding/materials/match", {"connections": self.conn}), ["rows", "unmatched", "summary", "material_map", "full_map", "import_errors"], "rows", ["item", "material", "method", "confidence", "note"])

    def test_onboarding_policy_validate(self):
        self.check(self.lab.post("/api/onboarding/policy/validate", {"policy": {"eo_idle_months": 12}}), ["policy", "errors", "changes", "approvers"], "changes", ["key", "before", "after"])

    def test_onboarding_first_scan(self):
        b = self.check(self.lab.post("/api/onboarding/first-scan", {"connections": self.conn}), ["dry_run", "as_of", "findings", "projected_value", "proposals", "top"], "top", ["item", "type", "summary", "risk"])
        self.assertEqual(set(b["findings"]), {"duplicates", "shortages", "eo", "drift"})
        self.assertLessEqual({"categories", "total", "requisition_spend", "basis"}, set(b["projected_value"]))

    # ---- EAM
    def test_eam_work_order(self):
        b = self.check(self.lab.get("/api/eam/workorder/WO-20418"), ["kind", "wonum", "site", "status", "asset", "status_history", "materials", "materials_summary", "proposals"], "materials",
                       ["item", "storeroom", "qty_required", "on_hand", "reserved", "available", "coverage", "shortfall"])
        self.assertLessEqual({"status", "label", "source", "current"}, set(b["status_history"][0]))

    def test_eam_inventory(self):
        b = self.check(self.lab.get("/api/eam/inventory/SEAL-3300"), ["kind", "itemnum", "status", "status_label", "duplicate", "survivor_of", "storerooms", "totals"], "storerooms",
                       ["site", "storeroom", "curbal", "reserved", "available", "in_transit", "bins"])
        self.assertLessEqual({"binnum", "curbal"}, set(b["storerooms"][0]["bins"][0]))

    def test_eam_invuse(self):
        b = self.check(self.lab.get(f"/api/eam/invuse/{self.invuse}"), ["kind", "invusenum", "status", "lines", "sap_documents", "xblnr", "proposal"], "sap_documents", ["system", "type", "number", "year", "step", "status", "reversal"])
        self.assertLessEqual({"from_storeroom", "to_storeroom", "item", "qty"}, set(b["lines"][0]))

    def test_eam_asset(self):
        self.check(self.lab.get("/api/eam/asset/P-207A"), ["kind", "num", "criticality", "work_orders", "spare_parts"], "spare_parts", ["item", "work_orders", "qty_required", "available_site", "available_network"])

    def test_eam_links(self):
        self.check(self.lab.get(f"/api/eam/links/{self.sto['id']}"), ["proposal", "links"], "links", ["kind", "label", "href", "system"])

    def test_eam_not_found_is_json_404(self):
        r = self.lab.get("/api/eam/workorder/WO-NOPE")
        self.assertEqual(r.status_code, 404)
        self.assertIn("error", r.json())

    # ---- live
    def test_live_list(self):
        self.check(self.lab.get("/api/live"), ["proposals"], "proposals", ["id", "item", "type", "status", "run_state"])

    def test_live_snapshot_steps_carry_status_system_documents_and_timestamps(self):
        b = self.check(self.lab.get(f"/api/live/{self.sto['id']}"), ["proposal", "run", "steps", "stock", "chain", "can_run", "modes", "polling"], "steps",
                       ["n", "code", "label", "system", "status", "phase", "doc", "ts", "calls", "latency_ms", "detail"])
        self.assertLessEqual({"state", "dry_run", "xblnr", "started_at", "finished_at", "error"}, set(b["run"]))
        self.assertLessEqual({"system", "item", "location", "label", "before", "now", "delta"}, set(b["stock"][0]))
        self.assertLessEqual({"id", "label", "system", "state", "doc", "reversal"}, set(b["chain"][0]))
        self.assertEqual(set(b["polling"]), {"interval_ms", "done"})
        self.assertEqual([s["n"] for s in b["steps"]], list(range(1, len(b["steps"]) + 1)))

    def test_live_run_and_inject_responses(self):
        props = self.lab.scan()
        other = next(p for p in props if p["type"] == "transfer" and p["status"] == "proposed")
        inj = self.lab.post(f"/api/live/{other['id']}/inject", {"system": "sap", "op": "pgi"}).json()
        self.assertEqual(inj, {"ok": True, "system": "sap", "op": "pgi"})
        r = self.lab.post(f"/api/live/{other['id']}/run", {"approver": "Marcus Bell", "dry_run": True})
        self.assertEqual(r.status_code, 202)
        self.assertEqual(set(r.json()), {"started", "poll"})
        err = self.lab.post(f"/api/live/{other['id']}/run", {"approver": "", "dry_run": True})
        self.assertEqual(err.status_code, 400)
        self.assertIn("error", err.json())


if __name__ == "__main__":
    unittest.main(verbosity=2)
