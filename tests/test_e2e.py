"""End-to-end tests: both mocks run in-process on ephemeral ports, the real Orchestrator code path talks to them over HTTP.

Run:  python -I lab/tests/test_e2e.py        (or: python -I -m unittest discover -s lab/tests)
"""
import copy
import importlib.util
import json
import os
import shutil
import subprocess
import sys
import tempfile
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, LAB)
import requests  # noqa: E402

from agent.config import Config  # noqa: E402
from agent.orchestrator import AgentError, Orchestrator  # noqa: E402


def load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(LAB, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


MX = load("lab_maximo_connector", "maximo_connector/server.py")
SAPM = load("lab_sap_connector", "sap_connector/server.py")
CONSOLE = load("lab_console", "console/server.py")
LOADER = load("lab_sap_loader", "sap_loader.py")
APIKEY = "test-key"


class Lab(unittest.TestCase):
    bare = False
    policy = None

    def setUp(self):
        self.tmp = tempfile.mkdtemp(prefix="lab_test_")
        data = os.path.join(self.tmp, "data")
        self.mx = MX.make_server(0, os.path.join(self.tmp, "mx.json"), data, apikey=APIKEY, reset=True)
        self.sapsrv = SAPM.make_server(0, os.path.join(self.tmp, "sap.json"), data, reset=True, bare=self.bare)
        self.servers = [self.mx, self.sapsrv]
        for s in self.servers:
            threading.Thread(target=s.serve_forever, daemon=True).start()
        self.mx_url = f"http://127.0.0.1:{self.mx.server_address[1]}"
        self.sap_url = f"http://127.0.0.1:{self.sapsrv.server_address[1]}"
        kw = {"policy": self.policy} if self.policy else {}
        self.cfg = Config(sap_base=self.sap_url, maximo_base=self.mx_url, maximo_apikey=APIKEY, runtime_dir=os.path.join(self.tmp, "rt"), **kw)
        self.o = Orchestrator(self.cfg)
        self.http = requests.Session()
        self.http.trust_env = False

    def tearDown(self):
        for s in self.servers:
            s.shutdown()
            s.server_close()
        shutil.rmtree(self.tmp, ignore_errors=True)

    # ---- helpers
    def scan(self):
        return self.o.scan("tester")["proposals"]

    @staticmethod
    def pick(props, item, type_="transfer", **kw):
        hits = [p for p in props if p["item"] == item and p["type"] == type_ and all(p.get(k) == v for k, v in kw.items())]
        return hits[0] if hits else None

    def mx_cur(self, item, sr):
        r = next(r for r in self.mx.state.d["inventory"] if r["itemnum"] == item and r["location"] == sr)
        return sum(b["curbal"] for b in r["invbalances"])

    def sap_cur(self, item, plant, sloc):
        return self.sapsrv.state.d["stock"][f"{item}|{plant}|{sloc}"]

    def inject(self, op):
        self.http.post(self.mx_url + "/_admin/fail_next", json={"op": op, "count": 1})

    def audit(self, **kw):
        return [r for r in self.o.audit.read(5000) if all(r.get(k) == v for k, v in kw.items())]

    def steps(self, p, status=None):
        return [s["step"] for s in p["execution"]["steps"] if status is None or s["status"] == status]


class TestScan(Lab):
    def test_each_hero_case_produces_the_expected_proposal(self):
        props = self.scan()
        # 1 intra-plant
        p = self.pick(props, "BRG-6205")
        self.assertEqual((p["scope"], p["from"]["storeroom"], p["to"]["storeroom"], p["qty"]), ("intra_plant", "CENTRAL", "SATELLITE", 7))
        self.assertEqual(p["evidence"]["to"]["available"], -3)
        self.assertEqual((p["from"]["plant"], p["from"]["sloc"], p["to"]["sloc"]), ("1710", "171A", "171B"))
        self.assertTrue(any("311" in d for d in p["planned_documents"]["sap"]))
        # 2 cross-plant STO, criticality A
        p = self.pick(props, "SEAL-3300")
        self.assertEqual((p["scope"], p["from"]["plant"], p["to"]["plant"], p["qty"], p["criticality"]), ("cross_plant", "1710", "1720", 4, "A"))
        self.assertTrue(p["approval"]["required"] and "CRITICAL_ITEM" in p["flags"])
        self.assertTrue(any("UB" in d for d in p["planned_documents"]["sap"]) and any("641" in d for d in p["planned_documents"]["sap"]))
        # 3 reservation trap: balance looks fine, available is short
        p = self.pick(props, "BLT-B68")
        self.assertEqual((p["evidence"]["to"]["curbal"], p["evidence"]["to"]["reserved"], p["evidence"]["to"]["available"], p["qty"]), (8, 7, 1, 3))
        # 4 excess and obsolete: redistribute, do not buy
        p = self.pick(props, "IMP-PMP-4X3")
        self.assertIn("EXCESS_OBSOLETE", p["flags"])
        self.assertEqual((p["from"]["storeroom"], p["to"]["storeroom"]), ("NASH-MAIN", "CENTRAL"))
        self.assertIsNone(self.pick(props, "IMP-PMP-4X3", "requisition"))
        self.assertIsNotNone(self.pick(props, "PLC-AI-8", "eo_review"))
        # 5 duplicate: a harmonization cluster; one governed merge proposal, survivor holds the most stock, nothing bought or moved for the retired number
        d = self.pick(props, "BRG-6310-SKF", "duplicate_item")
        self.assertEqual({i["itemnum"] for i in d["evidence"]["duplicate"]["items"]}, {"BRG-6310", "BRG-6310-SKF"})
        self.assertTrue(d["actionable"])
        self.assertTrue(d["approval"]["required"] and not d["approval"]["auto_approvable"])
        self.assertEqual(d["merge"]["retire"], ["BRG-6310"])
        self.assertIsNone(self.pick(props, "BRG-6310", "duplicate_item"))
        for it in ("BRG-6310", "BRG-6310-SKF"):
            self.assertIsNone(self.pick(props, it), it)
            self.assertIsNone(self.pick(props, it, "requisition"), it)
        # 6 network short: buy, don't move
        p = self.pick(props, "PLC-1756-IB16", "requisition")
        self.assertEqual(p["qty"], 4)
        self.assertIn("LEAD_TIME_EXCEEDS_DUE", p["flags"])
        self.assertIsNone(self.pick(props, "PLC-1756-IB16"))
        # 7 approval threshold
        p = self.pick(props, "VFD-ACS580-15")
        self.assertGreater(p["value"], 5000)
        self.assertTrue(p["approval"]["required"] and "threshold" in " ".join(p["approval"]["reasons"]))
        p = self.pick(props, "GSK-SPW-150")
        self.assertTrue(p["approval"]["auto_approvable"] and p["status"] == "auto_approvable" and p["criticality"] == "C")
        # extras
        self.assertIsNotNone(self.pick(props, "FLT-HYD-10M", "covered_by_in_transit"))
        self.assertIsNone(self.pick(props, "FLT-HYD-10M"))
        dr = self.pick(props, "VLV-BALL-2", "reconciliation_drift")
        self.assertEqual((dr["evidence"]["drift"]["maximo"], dr["evidence"]["drift"]["sap"]), (5, 3))

    def test_ranking_puts_critical_and_urgent_first(self):
        props = self.scan()
        self.assertEqual(props[0]["item"], "SEAL-3300")
        scores = [p["risk"]["score"] for p in props]
        self.assertEqual(scores, sorted(scores, reverse=True))

    def test_scan_is_read_only(self):
        before = (json.dumps(self.mx.state.d, sort_keys=True), json.dumps(self.sapsrv.state.d["stock"], sort_keys=True))
        self.scan()
        self.assertEqual(before, (json.dumps(self.mx.state.d, sort_keys=True), json.dumps(self.sapsrv.state.d["stock"], sort_keys=True)))


class TestGovernance(Lab):
    def test_dry_run_is_default_and_writes_nothing(self):
        p = self.pick(self.scan(), "SEAL-3300")
        before = copy.deepcopy(self.sapsrv.state.d["stock"])
        r = self.o.approve(p["id"], "alice", "ok", execute=True)  # dry_run defaults to True
        self.assertEqual((r["status"], r["execution"]["status"], r["execution"]["dry_run"]), ("dry_run_done", "dry_run", True))
        self.assertIn("SAP_PO_TESTRUN", self.steps(r))
        self.assertEqual(before, self.sapsrv.state.d["stock"])
        self.assertEqual((len(self.sapsrv.state.d["pos"]), len(self.mx.state.d["invuse"])), (0, 1))  # only the seeded shipment
        self.assertEqual(self.mx_cur("SEAL-3300", "CENTRAL"), 9)

    def test_execute_requires_an_approval(self):
        p = self.pick(self.scan(), "BRG-6205")
        with self.assertRaises(AgentError):
            self.o.execute(p["id"], "alice", dry_run=False)
        self.o.reject(p["id"], "alice", "not now")
        with self.assertRaises(AgentError):
            self.o.execute(p["id"], "alice", dry_run=False)

    def test_policy_cannot_auto_approve_what_needs_a_human(self):
        p = self.pick(self.scan(), "SEAL-3300")
        with self.assertRaises(AgentError):
            self.o.approve(p["id"], "policy:auto-approve", "x", execute=True, dry_run=False)

    def test_auto_run_stays_dry_run_without_execute_flag(self):
        self.scan()
        done = self.o.auto_run(execute=False)
        self.assertEqual({p["item"] for p in done}, {"GSK-SPW-150", "FLT-AIR-220"})
        self.assertTrue(all(p["status"] == "dry_run_done" for p in done))
        self.assertEqual(self.mx_cur("GSK-SPW-150", "CENTRAL"), 60)
        self.assertEqual(self.pick(self.o.proposals()["proposals"], "BRG-6205")["status"], "proposed")  # human items untouched

    def test_auto_run_with_execute_moves_both_systems(self):
        self.scan()
        done = self.o.auto_run(execute=True)
        self.assertTrue(all(p["status"] == "executed" for p in done))
        self.assertEqual((self.mx_cur("GSK-SPW-150", "CENTRAL"), self.mx_cur("GSK-SPW-150", "SATELLITE")), (43, 20))
        self.assertEqual((self.sap_cur("GSK-SPW-150", "1710", "171A"), self.sap_cur("GSK-SPW-150", "1710", "171B")), (43, 20))
        self.assertTrue(self.audit(event="decision", actor="policy:auto-approve"))


class TestExecution(Lab):
    def test_intra_plant_move_executes_in_both_systems_and_audits_every_step(self):
        p = self.pick(self.scan(), "BRG-6205")
        r = self.o.approve(p["id"], "alice", "needed for WO-10231", execute=True, dry_run=False)
        self.assertEqual((r["status"], r["execution"]["status"]), ("executed", "completed"))
        self.assertEqual((self.mx_cur("BRG-6205", "CENTRAL"), self.mx_cur("BRG-6205", "SATELLITE")), (11, 8))
        self.assertEqual((self.sap_cur("BRG-6205", "1710", "171A"), self.sap_cur("BRG-6205", "1710", "171B")), (11, 8))
        self.assertEqual(self.steps(r), ["PRECHECK", "SAP_311", "MX_INVUSE_CREATE", "MX_INVUSE_COMPLETE", "RECONCILE"])
        self.assertTrue(r["execution"]["reconcile"]["ok"])
        sap_doc = next(s for s in r["execution"]["steps"] if s["step"] == "SAP_311")
        self.assertEqual(sap_doc["doc"]["type"], "MaterialDocument 311")
        self.assertEqual((sap_doc["before"]["sap_from"], sap_doc["after"]["sap_from"], sap_doc["after"]["sap_to"]), (18, 11, 8))
        # SAP side first, then Maximo
        order = [s["step"] for s in r["execution"]["steps"]]
        self.assertLess(order.index("SAP_311"), order.index("MX_INVUSE_CREATE"))
        # audit has every step with who, when, numbers
        logged = self.audit(event="step", proposal=p["id"])
        self.assertEqual([a["step"] for a in logged], order)
        for a in logged:
            self.assertEqual(a["actor"], "alice")
            self.assertTrue(a["ts"])
        self.assertTrue(self.audit(event="decision", proposal=p["id"], decision="approve", actor="alice"))
        self.assertTrue(self.audit(event="execution_started", proposal=p["id"]) and self.audit(event="execution_finished", proposal=p["id"], status="completed"))
        self.assertTrue(self.audit(event="http", system="SAP", proposal=p["id"]) and self.audit(event="http", system="MAXIMO", proposal=p["id"]))
        inv = next(s for s in self.mx.state.d["invuse"] if s["description"].startswith("STO-AGENT"))
        self.assertEqual(inv["status"], "COMPLETE")
        self.assertTrue(inv["description"].endswith("01"))  # key + attempt number
        # a fresh scan no longer finds the shortage
        self.assertIsNone(self.pick(self.scan(), "BRG-6205", status="proposed"))

    def test_duplicate_execution_is_refused(self):
        p = self.pick(self.scan(), "BRG-6205")
        self.o.approve(p["id"], "alice", "", execute=True, dry_run=False)
        n_docs = len(self.sapsrv.state.d["matdocs"])
        with self.assertRaises(AgentError):
            self.o.execute(p["id"], "alice", dry_run=False)
        with self.assertRaises(AgentError):
            self.o.approve(p["id"], "alice", "again", execute=True, dry_run=False)
        self.assertEqual(n_docs, len(self.sapsrv.state.d["matdocs"]))
        self.assertEqual(self.o.ledger.status(p["key"]), "done")

    def test_cross_plant_sto_runs_delivery_goods_issue_and_receipt(self):
        p = self.pick(self.scan(), "SEAL-3300")
        r = self.o.approve(p["id"], "bob", "WO-20418 pump down", execute=True, dry_run=False)
        self.assertEqual(r["execution"]["status"], "completed", r["execution"]["steps"][-1])
        self.assertEqual(self.steps(r), ["PRECHECK", "SAP_PO_CREATE", "SAP_DELIVERY", "SAP_GI_641", "SAP_GR_101", "MX_INVUSE_CREATE", "MX_INVUSE_COMPLETE", "RECONCILE"])
        st = self.sapsrv.state.d
        self.assertEqual((self.sap_cur("SEAL-3300", "1710", "171A"), self.sap_cur("SEAL-3300", "1720", "172A")), (5, 4))
        self.assertEqual(st["transit"].get("SEAL-3300|1720", 0), 0)
        self.assertEqual((self.mx_cur("SEAL-3300", "CENTRAL"), self.mx_cur("SEAL-3300", "NASH-MAIN")), (5, 4))
        mvts = [i["GoodsMovementType"] for d in st["matdocs"] for i in d["items"]]
        self.assertEqual(mvts, ["641", "101"])
        po = next(iter(st["pos"].values()))
        self.assertEqual((po["DOC_TYPE"], po["items"][0]["SUPPL_PLNT"], po["items"][0]["PLANT"], po["items"][0]["gi_qty"], po["items"][0]["gr_qty"]), ("UB", "1710", "1720", 4, 4))
        invuse = [u for u in self.mx.state.d["invuse"] if u["description"].startswith("STO-AGENT")][0]
        self.assertEqual((invuse["siteid"], invuse["invuseline"][0]["tositeid"], invuse["status"]), ("BEDFORD", "NASHUA", "COMPLETE"))
        docs = {s["step"]: s["doc"]["number"] for s in r["execution"]["steps"] if s.get("doc")}
        self.assertTrue(all(docs.values()) and {"SAP_PO_CREATE", "SAP_DELIVERY", "SAP_GI_641", "SAP_GR_101", "MX_INVUSE_CREATE"} <= set(docs))
        self.assertTrue(r["execution"]["reconcile"]["ok"])

    def test_receipt_must_be_reversed_before_the_issue(self):
        p = self.pick(self.scan(), "SEAL-3300")
        r = self.o.approve(p["id"], "bob", "", execute=True, dry_run=False)
        steps = {s["step"]: s["doc"] for s in r["execution"]["steps"] if s.get("doc")}
        sap = self.o.sap
        with self.assertRaises(Exception) as cm:
            sap.reverse_goods_issue(steps["SAP_DELIVERY"]["number"], steps["SAP_GI_641"]["number"], steps["SAP_GI_641"]["year"])
        self.assertIn("reverse the goods receipt", str(cm.exception))
        sap.cancel_goods_movement(steps["SAP_GR_101"]["number"], steps["SAP_GR_101"]["year"])
        sap.reverse_goods_issue(steps["SAP_DELIVERY"]["number"], steps["SAP_GI_641"]["number"], steps["SAP_GI_641"]["year"])
        self.assertEqual((self.sap_cur("SEAL-3300", "1710", "171A"), self.sap_cur("SEAL-3300", "1720", "172A")), (9, 0))


class TestOneStep(Lab):
    policy = {**Config().policy, "sto_mode": "one_step"}

    def test_one_step_647(self):
        p = self.pick(self.scan(), "SEAL-3300")
        r = self.o.approve(p["id"], "bob", "", execute=True, dry_run=False)
        self.assertEqual(r["execution"]["status"], "completed", r["execution"]["steps"][-1])
        self.assertEqual(self.steps(r), ["PRECHECK", "SAP_PO_CREATE", "SAP_647", "MX_INVUSE_CREATE", "MX_INVUSE_COMPLETE", "RECONCILE"])
        self.assertEqual([i["GoodsMovementType"] for d in self.sapsrv.state.d["matdocs"] for i in d["items"]], ["647"])
        self.assertEqual((self.sap_cur("SEAL-3300", "1710", "171A"), self.sap_cur("SEAL-3300", "1720", "172A")), (5, 4))


class TestCompensation(Lab):
    def test_second_leg_failure_on_intra_plant_reverses_the_sap_posting(self):
        p = self.pick(self.scan(), "BRG-6205")
        self.inject("create")  # Maximo refuses the INVUSE after SAP already posted 311
        r = self.o.approve(p["id"], "alice", "", execute=True, dry_run=False)
        self.assertEqual((r["status"], r["execution"]["status"]), ("compensated", "compensated"))
        self.assertEqual(self.steps(r), ["PRECHECK", "SAP_311", "FAILED", "SAP_REVERSE_311"])
        self.assertEqual(self.steps(r, "compensated"), ["SAP_REVERSE_311"])
        self.assertEqual((self.sap_cur("BRG-6205", "1710", "171A"), self.sap_cur("BRG-6205", "1710", "171B")), (18, 1))
        self.assertEqual((self.mx_cur("BRG-6205", "CENTRAL"), self.mx_cur("BRG-6205", "SATELLITE")), (18, 1))
        docs = self.sapsrv.state.d["matdocs"]
        self.assertEqual([i["GoodsMovementType"] for d in docs for i in d["items"]], ["311", "312"])
        self.assertTrue(docs[0]["reversed_by"])
        self.assertEqual(self.o.ledger.status(p["key"]), "compensated")
        self.assertTrue(self.audit(event="step", proposal=p["id"], step="SAP_REVERSE_311", status="compensated"))
        # the failure is recoverable: approve again, second attempt succeeds with a new reference
        r2 = self.o.approve(p["id"], "alice", "retry", execute=True, dry_run=False)
        self.assertEqual(r2["execution"]["status"], "completed")
        self.assertEqual(r2["execution"]["attempt"], 2)
        self.assertEqual((self.mx_cur("BRG-6205", "CENTRAL"), self.sap_cur("BRG-6205", "1710", "171B")), (11, 8))

    def test_second_leg_failure_on_cross_plant_unwinds_receipt_then_issue_then_po(self):
        p = self.pick(self.scan(), "SEAL-3300")
        self.inject("complete")  # INVUSE is created but cannot be completed
        r = self.o.approve(p["id"], "bob", "", execute=True, dry_run=False)
        self.assertEqual(r["execution"]["status"], "compensated", r["execution"]["steps"][-3:])
        comp = self.steps(r, "compensated")
        self.assertEqual(comp, ["MX_INVUSE_CANCEL", "SAP_REVERSE_101", "SAP_REVERSE_641", "SAP_DELIVERY_NOTE", "SAP_PO_DELETE"])  # receipt before issue
        st = self.sapsrv.state.d
        self.assertEqual((self.sap_cur("SEAL-3300", "1710", "171A"), self.sap_cur("SEAL-3300", "1720", "172A")), (9, 0))
        self.assertEqual(st["transit"].get("SEAL-3300|1720", 0), 0)
        self.assertEqual([i["GoodsMovementType"] for d in st["matdocs"] for i in d["items"]], ["641", "101", "102", "642"])
        self.assertTrue(next(iter(st["pos"].values()))["items"][0]["deleted"])
        self.assertEqual((self.mx_cur("SEAL-3300", "CENTRAL"), self.mx_cur("SEAL-3300", "NASH-MAIN")), (9, 0))
        self.assertEqual([u["status"] for u in self.mx.state.d["invuse"] if u["description"].startswith("STO-AGENT")], ["CANCELLED"])
        self.assertEqual(self.o.ledger.status(p["key"]), "compensated")

    def test_stale_source_stock_is_caught_before_any_write(self):
        p = self.pick(self.scan(), "BRG-6205")
        self.sapsrv.state.d["stock"]["BRG-6205|1710|171A"] = 2.0  # someone consumed SAP stock after the scan
        r = self.o.approve(p["id"], "alice", "", execute=True, dry_run=False)
        self.assertEqual((r["execution"]["status"], r["status"]), ("failed", "failed"))
        self.assertEqual(self.steps(r), ["PRECHECK", "FAILED"])
        self.assertEqual(self.sapsrv.state.d["matdocs"], [])


class TestMockApis(Lab):
    def mxget(self, path, key=APIKEY, **params):
        return self.http.get(self.mx_url + path, headers={"apikey": key} if key else {}, params=params)

    def test_maximo_auth_filters_select_paging_and_errors(self):
        r = self.mxget("/maximo/api/os/mxapiitem", key=None)
        self.assertEqual((r.status_code, r.json()["Error"]["reasonCode"]), (401, "BMXAA7901E"))
        r = self.mxget("/maximo/api/os/mxapiinventory", **{"lean": 1, "oslc.where": 'itemnum="BRG-6205" and siteid="BEDFORD"',
                                                           "oslc.select": "itemnum,location,curbaltotal,reservedqty,avblbalance,invbalances{binnum,curbal}"})
        j = r.json()
        self.assertEqual(sorted(m["location"] for m in j["member"]), ["CENTRAL", "SATELLITE"])
        sat = next(m for m in j["member"] if m["location"] == "SATELLITE")
        self.assertEqual((sat["curbaltotal"], sat["reservedqty"], sat["avblbalance"]), (1, 4, -3))
        self.assertEqual(set(sat), {"itemnum", "location", "curbaltotal", "reservedqty", "avblbalance", "invbalances"})
        self.assertEqual(set(sat["invbalances"][0]), {"binnum", "curbal"})
        r = self.mxget("/maximo/api/os/mxapiinventory", **{"lean": 1, "oslc.where": 'location in ["SATELLITE","NASH-MAIN"] and minlevel>=3'})
        self.assertTrue(r.json()["member"] and all(m["location"] in ("SATELLITE", "NASH-MAIN") and m["minlevel"] >= 3 for m in r.json()["member"]))
        r = self.mxget("/maximo/api/os/mxapiitem", **{"lean": 1, "oslc.pageSize": 15}).json()
        self.assertEqual((len(r["member"]), r["responseInfo"]["totalCount"], "nextPage" in r["responseInfo"]), (15, 44, True))
        self.assertNotIn("spi:itemnum", r["member"][0])
        self.assertIn("spi:itemnum", self.mxget("/maximo/api/os/mxapiitem", **{"oslc.pageSize": 1}).json()["member"][0])
        wo = self.mxget("/maximo/api/os/mxapiwodetail", **{"lean": 1, "oslc.where": 'wonum="WO-20418"'}).json()["member"][0]
        self.assertEqual((wo["status"], wo["wpmaterial"][0]["itemnum"], wo["wpmaterial"][0]["itemqty"]), ("APPR", "SEAL-3300", 2))
        self.assertEqual(self.mxget("/maximo/api/os/mxapilocations", lean=1).json()["responseInfo"]["totalCount"], 3)
        r = self.mxget("/maximo/api/os/mxapiinventory", **{"oslc.where": "itemnum ~~ 3"})
        self.assertEqual((r.status_code, r.json()["Error"]["reasonCode"]), (400, "BMXAA9389E"))

    def test_maximo_invuse_lifecycle_and_validation(self):
        post = lambda body: self.http.post(self.mx_url + "/maximo/api/os/mxapiinvuse", params={"lean": 1}, headers={"apikey": APIKEY}, json=body)  # noqa: E731
        base = {"usetype": "TRANSFER", "siteid": "BEDFORD", "fromstoreloc": "CENTRAL", "invuseline": [{"itemnum": "BRG-6205", "quantity": 0, "tostoreloc": "SATELLITE"}]}
        r = post(base)
        self.assertEqual((r.status_code, r.json()["Error"]["reasonCode"]), (400, "BMXAA1787E"))
        base["invuseline"][0].update(quantity=3, itemnum="NOPE")
        self.assertEqual(post(base).json()["Error"]["reasonCode"], "BMXAA1789E")
        base["invuseline"][0].update(itemnum="BRG-6205")
        r = post(base)
        self.assertEqual((r.status_code, r.json()["status"]), (201, "ENTERED"))
        self.assertIn("/mxapiinvuse/", r.headers["Location"])
        self.assertEqual(self.mx_cur("BRG-6205", "SATELLITE"), 1)  # ENTERED moves nothing
        patch = lambda i, status: self.http.post(self.mx_url + f"/maximo/api/os/mxapiinvuse/{i}", params={"lean": 1}, headers={"apikey": APIKEY, "x-method-override": "PATCH"}, json={"status": status})  # noqa: E731
        i = r.json()["invuseid"]
        self.assertEqual(patch(i, "BOGUS").json()["Error"]["reasonCode"], "BMXAA1801E")
        self.assertEqual(patch(i, "COMPLETE").json()["status"], "COMPLETE")
        self.assertEqual((self.mx_cur("BRG-6205", "CENTRAL"), self.mx_cur("BRG-6205", "SATELLITE")), (15, 4))
        self.assertEqual(patch(i, "CANCELLED").status_code, 400)  # terminal
        # reservations protect stock: SATELLITE has 4 on hand but 4 reserved
        base["fromstoreloc"], base["invuseline"] = "SATELLITE", [{"itemnum": "BRG-6205", "quantity": 2, "fromstoreloc": "SATELLITE", "tostoreloc": "CENTRAL"}]
        j = post(base).json()
        e = patch(j["invuseid"], "COMPLETE").json()["Error"]
        self.assertEqual(e["reasonCode"], "BMXAA2217E")
        self.assertIn("available balance", e["message"])
        # shipment path: SHIPPED takes stock out, COMPLETE puts it in
        base["fromstoreloc"], base["invuseline"] = "CENTRAL", [{"itemnum": "BRG-6205", "quantity": 2, "tostoreloc": "SATELLITE"}]
        k = post(base).json()["invuseid"]
        patch(k, "SHIPPED")
        self.assertEqual((self.mx_cur("BRG-6205", "CENTRAL"), self.mx_cur("BRG-6205", "SATELLITE")), (13, 4))
        patch(k, "COMPLETE")
        self.assertEqual(self.mx_cur("BRG-6205", "SATELLITE"), 6)

    def sap_odata(self, method, path, **kw):
        return self.http.request(method, self.sap_url + path, auth=("u", "p"), **kw)

    def test_sap_odata_csrf_stock_and_negative_stock_rules(self):
        svc = "/sap/opu/odata/sap/API_MATERIAL_STOCK_SRV/A_MatlStkInAcctMod"
        self.assertEqual(self.http.get(self.sap_url + svc).status_code, 401)
        rows = self.sap_odata("GET", svc, params={"$filter": "Material eq 'SEAL-3300' and Plant eq '1710'"}).json()["d"]["results"]
        self.assertEqual({(r["StorageLocation"], r["MatlWrhsStkQtyInMatBaseUnit"], r["InventoryStockType"]) for r in rows}, {("171A", "9.000", "01"), ("171B", "1.000", "01")})
        doc = "/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV"
        body = {"GoodsMovementCode": "04", "PostingDate": "2026-12-02T00:00:00", "ReferenceDocument": "T1", "to_MaterialDocumentItem": {"results": [
            {"Material": "SEAL-3300", "Plant": "1710", "StorageLocation": "171A", "GoodsMovementType": "311", "QuantityInEntryUnit": "2", "EntryUnit": "EA",
             "IssuingOrReceivingStorageLoc": "171B"}]}}
        r = self.sap_odata("POST", doc + "/A_MaterialDocumentHeader", json=body)
        self.assertEqual((r.status_code, r.headers.get("x-csrf-token")), (403, "Required"))
        tok = self.sap_odata("GET", doc + "/", headers={"X-CSRF-Token": "Fetch"}).headers["x-csrf-token"]
        r = self.sap_odata("POST", doc + "/A_MaterialDocumentHeader", json=body, headers={"X-CSRF-Token": tok})
        self.assertEqual((r.status_code, r.json()["d"]["MaterialDocumentYear"]), (201, str(__import__("datetime").date.today().year)))
        self.assertEqual(self.sap_cur("SEAL-3300", "1710", "171B"), 3)
        body["to_MaterialDocumentItem"]["results"][0]["QuantityInEntryUnit"] = "50"
        r = self.sap_odata("POST", doc + "/A_MaterialDocumentHeader", json=body, headers={"X-CSRF-Token": tok})
        self.assertEqual((r.status_code, r.json()["error"]["code"]), (400, "M7/021"))
        self.assertEqual(self.sap_cur("SEAL-3300", "1710", "171A"), 7)  # failed posting changed nothing
        body["GoodsMovementCode"] = "05"
        self.assertEqual(self.sap_odata("POST", doc + "/A_MaterialDocumentHeader", json=body, headers={"X-CSRF-Token": tok}).json()["error"]["code"], "M7/003")

    def test_sap_bapi_validation_and_testrun(self):
        sap = self.o.sap
        args = ("SEAL-3300", 4, "1720", "172A", "1710", "REF1", "2026-12-03")
        self.assertEqual(sap.sto_test(*args)["errors"], [])
        self.assertEqual(self.sapsrv.state.d["pos"], {})  # TESTRUN creates nothing
        bad = sap.sto_params(*args)
        bad["POITEMX"][0]["SUPPL_PLNT"] = ""
        rep = sap.soap("BAPI_PO_CREATE1", bad)
        self.assertIn("supplying plant", rep.errors[0]["MESSAGE"])
        bad = sap.sto_params("SEAL-3300", 4, "1710", "171A", "1710", "REF1", "2026-12-03")
        self.assertIn("must differ", sap.soap("BAPI_PO_CREATE1", bad).errors[0]["MESSAGE"])
        with self.assertRaises(Exception):
            sap.soap("NO_SUCH_FM", {})

    def test_session_isolation_loses_an_uncommitted_po(self):
        self.sapsrv.isolated = True
        with self.assertRaises(Exception) as cm:
            self.o.sap.sto_create("SEAL-3300", 4, "1720", "172A", "1710", "REF2", "2026-12-03")
        self.assertIn("not persisted", str(cm.exception))
        self.cfg.sap_po_wrapper_fm = "Z_STO_CREATE_COMMIT"  # the documented fix: one RFC module that creates and commits
        po = self.o.sap.sto_create("SEAL-3300", 4, "1720", "172A", "1710", "REF3", "2026-12-03")
        self.assertTrue(po.startswith("45"))


class TestLoader(Lab):
    bare = True

    def test_discover_map_and_seed_on_a_bare_sap(self):
        sap = self.o.sap
        found = LOADER.discover(sap, self.cfg)
        self.assertEqual(len(found), 44)
        self.assertEqual(sum(sum(m["loc"].values()) for m in found.values()), 0)
        mapping, notes = LOADER.build_map(found, self.cfg, os.path.join(self.tmp, "data"))
        self.assertEqual(len(mapping), 44)
        self.assertEqual(mapping["SEAL-3300"]["material"], "SEAL-3300")
        rows, skipped = LOADER.plan_seed(found, self.cfg, os.path.join(self.tmp, "data"))
        self.assertEqual(skipped, [])
        dry = LOADER.post_batches(sap, rows, execute=False)
        self.assertTrue(all(d.get("would_post") for d in dry))
        self.assertEqual(sum(self.sapsrv.state.d["stock"].values()), 0)  # dry run posted nothing
        docs = LOADER.post_batches(sap, rows, execute=True)
        self.assertTrue(all(d["MaterialDocument"] for d in docs))
        with open(os.path.join(self.tmp, "data", "sap_stock.json"), encoding="utf-8") as fh:
            want = {f"{r['material']}|{r['plant']}|{r['sloc']}": r["qty"] for r in json.load(fh)}
        self.assertEqual({k: v for k, v in self.sapsrv.state.d["stock"].items()}, {k: float(v) for k, v in want.items()})
        self.assertEqual([i["GoodsMovementType"] for d in self.sapsrv.state.d["matdocs"] for i in d["items"]].count("561"), len(rows))
        rows2, _ = LOADER.plan_seed(LOADER.discover(sap, self.cfg), self.cfg, os.path.join(self.tmp, "data"))
        self.assertEqual(rows2, [])  # idempotent
        # and the agent now sees the hero imbalance in the freshly seeded SAP
        self.assertIsNotNone(self.pick(self.scan(), "BRG-6205"))

    def test_map_prefers_materials_present_in_both_plants_on_a_real_style_system(self):
        found = {"TG11": {"uom": "PC", "loc": {("1710", "171A"): 0.0, ("1720", "172A"): 0.0}},
                 "TG12": {"uom": "PC", "loc": {("1710", "171A"): 0.0}},
                 "TG13": {"uom": "PC", "loc": {("1710", "171A"): 500.0, ("1720", "172A"): 500.0}}}
        mapping, notes = LOADER.build_map(found, self.cfg, os.path.join(self.tmp, "data"))
        self.assertEqual(mapping["SEAL-3300"]["material"], "TG11")  # needs both plants, no stock above scenario
        self.assertEqual(len(mapping), 3)
        self.assertTrue(any("no free demo material" in n for n in notes))


class TestConsole(Lab):
    def test_console_api_and_ui(self):
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        base = f"http://127.0.0.1:{srv.server_address[1]}"
        get = lambda p, **kw: self.http.get(base + p, **kw)  # noqa: E731
        post = lambda p, body=None: self.http.post(base + p, json=body or {})  # noqa: E731
        self.assertIn("Torq Console", get("/").text)
        ov = get("/api/overview").json()
        self.assertEqual((len(ov["storerooms"]), len(ov["rows"])), (3, 44))
        row = next(r for r in ov["rows"] if r["itemnum"] == "BRG-6205")
        self.assertEqual((row["cells"]["SATELLITE"]["status"], row["cells"]["SATELLITE"]["available"], row["cells"]["CENTRAL"]["status"]), ("short", -3, "ok"))
        self.assertIn("DUPLICATE_ITEM", next(r for r in ov["rows"] if r["itemnum"] == "BRG-6310")["flags"])
        c = get("/api/connections").json()
        self.assertTrue(all(s["healthy"] and s["mode"] == "mock" for s in c["systems"]))
        sc = post("/api/scan").json()
        pid = next(p["id"] for p in sc["proposals"] if p["item"] == "BRG-6205" and p["type"] == "transfer")
        self.assertEqual(get(f"/api/proposals/{pid}").json()["qty"], 7)
        r = post(f"/api/proposals/{pid}/approve", {"approver": "carol", "reason": "go", "execute": True, "dry_run": False}).json()
        self.assertEqual((r["status"], r["execution"]["status"]), ("executed", "completed"))
        self.assertEqual(self.mx_cur("BRG-6205", "SATELLITE"), 8)
        ev = get("/api/audit", params={"proposal": pid}).json()["events"]
        self.assertTrue(any(e["event"] == "decision" and e["actor"] == "carol" for e in ev))
        self.assertFalse(any("request" in e for e in ev))
        self.assertEqual(post(f"/api/proposals/{pid}/execute", {"dry_run": False}).status_code, 400)
        self.assertEqual(get("/api/proposals/P-NOPE").status_code, 400)
        self.assertEqual(get("/api/policy").json()["approval_value_threshold"], 5000)

    def test_console_blocks_real_writes_unless_allowed(self):
        o = Orchestrator(Config(sap_base=self.sap_url, maximo_base=self.mx_url, maximo_apikey=APIKEY, runtime_dir=os.path.join(self.tmp, "rt2")), allow_real_execute=False)
        o.cfg.mode = lambda system: "real"  # pretend the endpoints are real
        p = self.pick(o.scan("t")["proposals"], "BRG-6205")
        with self.assertRaises(AgentError):
            o.approve(p["id"], "alice", "", execute=True, dry_run=False)
        self.assertEqual(self.mx_cur("BRG-6205", "SATELLITE"), 1)


class TestLegacyCli(Lab):
    def test_sto_agent_cli_still_works_against_the_sap_connector(self):
        env = {**os.environ, "SAP_BASE_URL": self.sap_url, "SAP_USER": "mockuser", "SAP_PASSWORD": "mockpass", "SAP_CLIENT": "100",
               "AUDIT_LOG": os.path.join(self.tmp, "a.jsonl"), "IDEMPOTENCY_LEDGER": os.path.join(self.tmp, "l.jsonl"), "NO_PROXY": "127.0.0.1"}
        base = [sys.executable, "-I", os.path.join(LAB, "sto_agent.py"), "--material", "SEAL-3300", "--source-plant", "1710", "--target-plant", "1720",
                "--source-sloc", "171A", "--target-sloc", "172A", "--threshold", "3", "--uom", "EA"]
        out = subprocess.run(base, input="reject\n", capture_output=True, text=True, env=env, cwd=self.tmp, timeout=60)
        self.assertIn("Rejected", out.stdout, out.stderr)
        out = subprocess.run(base + ["--no-dry-run"], input="approve\n", capture_output=True, text=True, env=env, cwd=self.tmp, timeout=60)
        self.assertIn('"status": "posted"', out.stdout, out.stderr)
        self.assertEqual((self.sap_cur("SEAL-3300", "1710", "171A"), self.sap_cur("SEAL-3300", "1720", "172A")), (3, 6))
        out = subprocess.run(base + ["--no-dry-run"], input="approve\n", capture_output=True, text=True, env=env, cwd=self.tmp, timeout=60)
        self.assertIn("No transfer proposed", out.stdout)  # target now above threshold
        soap = [sys.executable, "-I", os.path.join(LAB, "sto_agent.py"), "--mode", "bapi-soap", "--material", "SEAL-3300", "--source-plant", "1710", "--target-plant", "1720",
                "--source-sloc", "171A", "--target-sloc", "172A", "--threshold", "10", "--uom", "EA", "--no-dry-run"]
        out = subprocess.run(soap, input="approve\n", capture_output=True, text=True, env=env, cwd=self.tmp, timeout=60)
        self.assertIn('"status": "posted"', out.stdout, out.stdout + out.stderr)
        out = subprocess.run([sys.executable, "-I", os.path.join(LAB, "sto_agent.py"), "--maximo-mock", os.path.join(LAB, "maximo_inventory.json"), "--item", "BRG-6205",
                              "--site", "BEDFORD", "--from-storeroom", "CENTRAL", "--to-storeroom", "SATELLITE"], input="reject\n", capture_output=True, text=True,
                             env=env, cwd=self.tmp, timeout=60)
        self.assertIn("PROPOSAL", out.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
