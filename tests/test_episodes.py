"""Episodes E1-E11 (docs/SCENARIOS_LIVE.md): the catalog, the drift reconcile, real-mode scoping, the demo fault toggle, the per-episode SAP reset plan,
and every episode run end to end on the mocks through the same orchestrator path as the console.

Run:  python -I tests/test_episodes.py"""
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
from test_e2e import APIKEY, CONSOLE, Lab  # noqa: E402

from agent import align, episodes, suite  # noqa: E402
from agent.config import Config  # noqa: E402
from agent.orchestrator import AgentError  # noqa: E402
from console.live.service import snapshot  # noqa: E402


class TestCatalog(unittest.TestCase):
    def test_eleven_episodes_with_real_materials_routes_and_proof_screens(self):
        self.assertEqual([e["id"] for e in episodes.EPISODES], [f"E{i}" for i in range(1, 12)])
        with open(os.path.join(LAB, "config", "material_map.json"), encoding="utf-8") as f:
            real = json.load(f)["real_map"]
        for e in episodes.EPISODES:
            self.assertTrue(e["name"] and e["case"] and e["proof"] and e["route"].startswith("#/"), e["id"])
            self.assertTrue(e["items"] and all(i in real for i in e["items"]), e["id"])
            self.assertTrue(e["sap_transactions"] and e["movements"] is not None, e["id"])
        self.assertEqual(episodes.real_materials("E4")["SEAL-3300"], "SP005")

    def test_the_scenarios_document_has_one_row_per_episode_with_the_real_materials(self):
        doc = open(os.path.join(LAB, "docs", "SCENARIOS_LIVE.md"), encoding="utf-8").read()
        for e in episodes.EPISODES:
            row = next((l for l in doc.split("\n") if l.startswith(f"| {e['id']} ")), None)
            self.assertIsNotNone(row, e["id"])
            for item, mat in episodes.real_materials(e["id"]).items():
                if item in e["headline_items"]:
                    self.assertIn(mat, row, (e["id"], item))
            self.assertIn(e["route"], row)

class TestDriftReconcile(Lab):
    def assert_posted_drift_document(self, proposal, movement):
        live = snapshot(self.o, proposal["id"])
        chain, = live["chain"]
        posting = next(s for s in live["steps"] if s["code"] == f"SAP_{movement}")
        self.assertEqual(chain["state"], "posted")
        self.assertEqual(chain["doc"], posting["doc"]["number"])

    def test_drift_is_a_governed_reconcile_that_posts_561_and_clears_the_drift(self):
        props = self.scan()
        d = self.pick(props, "VLV-BALL-2", "reconciliation_drift")
        self.assertTrue(d["actionable"] and d["approval"]["required"] and not d["approval"]["auto_approvable"])
        self.assertEqual(d["approval"]["approver"]["name"], "Elaine Cho")
        self.assertIsNone(self.pick(props, "VLV-BALL-2"))  # no movement is proposed for a record whose systems disagree
        self.assertTrue(any("561" in x for x in d["planned_documents"]["sap"]))
        before = self.sap_cur("VLV-BALL-2", "1710", "171A")
        self.assertEqual(before, 3)
        with self.assertRaises(AgentError):
            self.o.execute(d["id"], "Elaine Cho", dry_run=False)  # not approved yet
        r = self.o.approve(d["id"], "Elaine Cho", "Cycle count confirms Maximo", execute=True, dry_run=False)
        self.assertEqual((r["status"], r["execution"]["status"]), ("executed", "completed"))
        self.assertEqual(self.sap_cur("VLV-BALL-2", "1710", "171A"), 5)
        self.assertIn("SAP_561", self.steps(r, "ok"))
        self.assertTrue(r["execution"]["reconcile"]["ok"])
        self.assert_posted_drift_document(r, "561")
        self.assertIsNone(self.pick(self.scan(), "VLV-BALL-2", "reconciliation_drift", status="proposed"))

    def test_562_removes_stock_when_sap_holds_more_than_maximo(self):
        self.sapsrv.state.d["stock"]["VLV-BALL-2|1710|171A"] = 8
        d = self.pick(self.scan(), "VLV-BALL-2", "reconciliation_drift")
        r = self.o.approve(d["id"], "Elaine Cho", "count", execute=True, dry_run=False)
        self.assertEqual(self.sap_cur("VLV-BALL-2", "1710", "171A"), 5)
        self.assertIn("SAP_562", self.steps(r, "ok"))
        self.assert_posted_drift_document(r, "562")

    def test_reconcile_failure_is_compensated(self):
        d = self.pick(self.scan(), "VLV-BALL-2", "reconciliation_drift")
        self.sapsrv.state.failures["matdoc"] = 1
        r = self.o.approve(d["id"], "Elaine Cho", "count", execute=True, dry_run=False)
        self.assertEqual(self.sap_cur("VLV-BALL-2", "1710", "171A"), 3)  # nothing was posted, nothing to undo
        self.assertEqual(r["execution"]["status"], "failed")
        self.assertIn("FAILED", self.steps(r))


class TestRealModeScope(Lab):
    def test_real_mode_only_scans_materials_that_exist_in_the_real_map(self):
        cfg = Config(sap_base=self.sap_url, maximo_base=self.mx_url, maximo_apikey=APIKEY, runtime_dir=self.cfg.runtime_dir + "2", scope_to_map=True,
                     material_map={"SEAL-3300": "SEAL-3300", "BRG-6205": "BRG-6205"}, posting_date="2026-12-02")
        from agent.orchestrator import Orchestrator
        o = Orchestrator(cfg)
        items = {p["item"] for p in o.scan("t")["proposals"]}
        self.assertTrue(items <= {"SEAL-3300", "BRG-6205"}, items)
        self.assertIn("SEAL-3300", items)


class TestFaultToggle(Lab):
    def setUp(self):
        super().setUp()
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        self.base = f"http://127.0.0.1:{srv.server_address[1]}"

    def test_arming_a_demo_fault_compensates_the_next_execution_then_disarms(self):
        p = self.pick(self.scan(), "BRG-6204")
        r = self.http.post(self.base + "/api/demo/fault", json={"op": "complete"})
        self.assertEqual(r.status_code, 200)
        st = self.http.get(self.base + "/api/demo/fault").json()
        self.assertEqual((st["armed"]["op"], st["label"]), ("complete", "DEMO FAULT: the next Maximo INVUSE complete call fails"))
        res = self.http.post(self.base + f"/api/proposals/{p['id']}/approve", json={"approver": "Luis Ortega", "execute": True, "dry_run": False})
        self.assertEqual(res.status_code, 200, res.text)
        d = res.json()
        self.assertEqual(d["execution"]["status"], "compensated")
        self.assertIn("SAP_REVERSE_311", self.steps(d, "compensated"))
        self.assertIsNone(self.http.get(self.base + "/api/demo/fault").json()["armed"])
        self.assertTrue(self.audit(event="demo_fault_armed"))

    def test_unknown_operations_are_refused_and_a_real_maximo_is_never_touched(self):
        self.assertEqual(self.http.post(self.base + "/api/demo/fault", json={"op": "drop_database"}).status_code, 400)
        real = Config(sap_base=self.sap_url, maximo_base="https://maximo.example.invalid", maximo_apikey="x", runtime_dir=self.cfg.runtime_dir + "3")
        from agent.orchestrator import Orchestrator
        with self.assertRaises(AgentError):
            Orchestrator(real).arm_fault("complete")


class TestAlignPlan(Lab):
    def test_episode_reset_plan_lists_each_difference_and_never_posts_in_a_dry_run(self):
        self.sapsrv.state.d["stock"]["SEAL-3300|1710|171A"] = 4  # an earlier STO took 5 away
        plan = align.plan(self.cfg, self.o.sap, self.o.maximo, "E4")
        row = next(r for r in plan["diffs"] if r["item"] == "SEAL-3300" and r["sloc"] == "171A")
        self.assertEqual((row["maximo"], row["sap"], row["movement"], row["qty"]), (9, 4, "561", 5))
        self.assertTrue(all(r["item"] in episodes.get("E4")["items"] for r in plan["diffs"]))
        n = len(self.sapsrv.state.d["matdocs"])
        out = align.run(self.cfg, self.o.sap, self.o.maximo, "E4", execute=False)
        self.assertEqual(len(self.sapsrv.state.d["matdocs"]), n)
        self.assertFalse(out["executed"])
        out = align.run(self.cfg, self.o.sap, self.o.maximo, "E4", execute=True)
        self.assertEqual(self.sap_cur("SEAL-3300", "1710", "171A"), 9)
        self.assertTrue(out["executed"] and out["posted"][0]["doc"])

    def test_the_planted_drift_is_kept_for_e9_and_replanted_by_the_reset(self):
        plan = align.plan(self.cfg, self.o.sap, self.o.maximo, "E9")
        self.assertEqual(plan["diffs"], [])  # SAP 3 vs Maximo 5 is the intended state of E9
        self.sapsrv.state.d["stock"]["VLV-BALL-2|1710|171A"] = 5  # after the live reconcile
        plan = align.plan(self.cfg, self.o.sap, self.o.maximo, "E9")
        row = plan["diffs"][0]
        self.assertEqual((row["movement"], row["qty"], row["target"]), ("562", 2, 3))

    def test_stock_that_cannot_be_aligned_by_561_562_is_reported(self):
        plan = align.plan(self.cfg, self.o.sap, self.o.maximo, "E4", other_stock=lambda mat: [{"material": mat, "kind": "stock in transit", "qty": 2}] if mat == "SEAL-3300" else [])
        self.assertEqual(plan["unalignable"][0]["kind"], "stock in transit")
        self.assertIn("101", plan["unalignable"][0]["needs"])


def _episode_test(ep):
    def t(self):
        res = suite.run_episode(self.o, ep, self.http, self.mx_url, self.cfg)
        bad = [s for s in res["steps"] if not s["ok"]]
        self.assertEqual(bad, [], json.dumps(bad, default=str)[:1500])
        self.assertTrue(res["passed"])
        self.assertTrue(res["reconcile_ok"])
    return t


class TestEpisodesOnTheMocks(Lab):
    pass


for _e in episodes.EPISODES:
    setattr(TestEpisodesOnTheMocks, f"test_{_e['id'].lower()}_{re.sub(r'[^a-z0-9]+', '_', _e['name'].lower()).strip('_')}", _episode_test(_e))


class TestBatch(Lab):
    def test_the_suite_runs_all_episodes_and_reports_a_pass_fail_grid(self):
        grid = suite.run_all(self.o, self.http, self.mx_url, self.cfg, ids=["E3", "E8"])
        self.assertEqual([r["id"] for r in grid["episodes"]], ["E3", "E8"])
        self.assertEqual((grid["passed"], grid["failed"]), (2, 0))
        r = grid["episodes"][0]
        self.assertTrue({"id", "name", "passed", "steps", "documents", "reconcile_ok", "seconds"} <= set(r))
        self.assertTrue(all({"name", "expected", "actual", "ok"} <= set(s) for s in r["steps"]))

    def test_a_failing_expectation_shows_expected_and_actual(self):
        ep = {"id": "EX", "name": "bad", "steps": [{"op": "run", "item": "BLT-B68", "type": "transfer", "actor": "Luis Ortega", "comment": "x", "expect": {"status": "rejected"}}]}
        res = suite.run_episode(self.o, ep, self.http, self.mx_url, self.cfg)
        self.assertFalse(res["passed"])
        self.assertEqual((res["steps"][0]["expected"], res["steps"][0]["actual"]), ({"status": "rejected"}, {"status": "executed"}))

    def test_real_mode_precheck_posts_nothing(self):
        grid = suite.precheck(self.o, ids=["E4", "E6"])
        self.assertEqual(len(grid["episodes"]), 2)
        self.assertEqual(len(self.sapsrv.state.d["matdocs"]), 0)
        self.assertTrue(all(r["dry_run"] for r in grid["episodes"]))


class TestEpisodeRoutes(Lab):
    def setUp(self):
        super().setUp()
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        self.base = f"http://127.0.0.1:{srv.server_address[1]}"

    def test_picker_lists_every_episode_with_its_open_proposals_and_approver(self):
        self.scan()
        d = self.http.get(self.base + "/api/episodes").json()
        self.assertEqual([e["id"] for e in d["episodes"]], [f"E{i}" for i in range(1, 12)])
        e4 = next(e for e in d["episodes"] if e["id"] == "E4")
        self.assertEqual(e4["materials"], {"SEAL-3300": "SP005"})
        self.assertTrue(e4["ready"])
        self.assertEqual((e4["proposals"][0]["item"], e4["proposals"][0]["approver"]["name"]), ("SEAL-3300", "Marcus Bell"))
        e9 = next(e for e in d["episodes"] if e["id"] == "E9")
        self.assertEqual(e9["proposals"][0]["type"], "reconciliation_drift")

    def test_batch_test_route_runs_selected_episodes_and_precheck_posts_nothing(self):
        r = self.http.post(self.base + "/api/suite/run", json={"ids": ["E8"]}).json()
        self.assertEqual((r["passed"], r["failed"]), (1, 0))
        n = len(self.sapsrv.state.d["matdocs"])
        c = self.http.post(self.base + "/api/suite/precheck", json={"ids": ["E6"]}).json()
        self.assertEqual(len(c["episodes"]), 1)
        self.assertEqual(len(self.sapsrv.state.d["matdocs"]), n)

    def test_e11_reset_uses_its_own_impeller_direction_and_leaves_e5_intact(self):
        for episode, plants in (("E11", ("1710", "1720")), ("E5", ("1720", "1710"))):
            with self.subTest(episode=episode):
                reset = self.http.post(self.base + f"/api/episodes/{episode}/reset", json={})
                self.assertEqual(reset.status_code, 200, reset.text)
                prop = self.pick(self.o.proposals()["proposals"], "IMP-PMP-4X3", "transfer")
                self.assertEqual((prop["from"]["plant"], prop["to"]["plant"]), plants)
                self.assertEqual(align.plan(self.cfg, self.o.sap, self.o.maximo, episode)["diffs"], [])

    def test_cli_suite_prints_the_grid(self):
        import subprocess
        env = {**os.environ, "SAP_BASE_URL": self.sap_url, "MAXIMO_BASE_URL": self.mx_url, "MAXIMO_APIKEY": APIKEY, "LAB_RUNTIME": os.path.join(self.cfg.runtime_dir, "cli")}
        out = subprocess.run([sys.executable, "-I", os.path.join(LAB, "agent", "cli.py"), "suite", "--ids", "E8"], capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(out.returncode, 0, out.stdout + out.stderr)
        self.assertIn("E8", out.stdout)
        self.assertIn("PASS", out.stdout)
        self.assertIn("1 passed, 0 failed", out.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
