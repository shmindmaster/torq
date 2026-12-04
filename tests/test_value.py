"""R3: the Value record counts only executed and reconciled outcomes in four categories, side by side with what was recommended.

Run:  python -I tests/test_value.py"""
import os
import sys
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS)
sys.path.insert(0, os.path.dirname(TESTS))
from test_e2e import CONSOLE, Lab  # noqa: E402

from agent import value  # noqa: E402


def prop(pid, typ, status, val, crit="B", flags=(), ok=True, **kw):
    p = {"id": pid, "type": typ, "status": status, "value": val, "item": "I-" + pid, "qty": 2, "criticality": crit, "flags": list(flags), "actionable": True,
         "execution": {"status": "completed" if status == "executed" else status, "reconcile": {"ok": ok}}}
    p.update(kw)
    return p


class TestValueMath(unittest.TestCase):
    def test_only_executed_and_reconciled_proposals_count_as_executed(self):
        v = value.compute([
            prop("a", "transfer", "executed", 100.0),
            prop("b", "transfer", "executed", 50.0, ok=False),       # posted but reconciliation failed: not an outcome
            prop("c", "transfer", "proposed", 70.0),
            prop("d", "transfer", "rejected", 30.0),
            prop("e", "transfer", "compensated", 20.0)])
        pa = v["categories"]["purchases_avoided"]
        self.assertEqual((pa["executed"]["count"], pa["executed"]["value"]), (1, 100.0))
        self.assertEqual(pa["recommended"]["count"], 5)
        self.assertEqual(pa["recommended"]["value"], 270.0)
        self.assertEqual(pa["rejected"]["count"], 1)
        self.assertEqual([x["id"] for x in pa["proposals"] if x["counted"]], ["a"])

    def test_each_proposal_lands_in_exactly_one_category(self):
        v = value.compute([
            prop("m", "duplicate_item", "executed", 161.0, merge_valuation={"value_consolidated": 160.0}),
            prop("w", "transfer", "executed", 300.0, flags=["EXCESS_OBSOLETE"]),
            prop("c", "transfer", "executed", 900.0, crit="A", flags=["CRITICAL_ITEM"]),
            prop("p", "transfer", "executed", 40.0),
            prop("r", "requisition", "executed", 999.0),   # a purchase is not value
            prop("x", "rebook", "executed", 5.0)])
        c = v["categories"]
        self.assertEqual(c["duplicate_value_consolidated"]["executed"]["value"], 160.0)  # the recorded consolidated value, not the proposal estimate
        self.assertEqual(c["working_capital_released"]["executed"]["value"], 300.0)
        self.assertEqual(c["critical_stockouts_prevented"]["executed"], {"count": 1, "value": 900.0})
        self.assertEqual(c["purchases_avoided"]["executed"], {"count": 1, "value": 40.0})
        self.assertEqual(v["totals"]["executed"]["count"], 4)
        self.assertEqual(v["totals"]["executed"]["value"], 160.0 + 300.0 + 900.0 + 40.0)
        ids = [x["id"] for k in c.values() for x in k["proposals"]]
        self.assertEqual(sorted(ids), sorted(set(ids)))
        self.assertNotIn("r", ids)

    def test_every_number_links_to_its_proposal_and_audit_entries(self):
        v = value.compute([prop("a", "transfer", "executed", 10.0)])
        row = v["categories"]["purchases_avoided"]["proposals"][0]
        self.assertEqual((row["proposal_link"], row["audit_link"]), ("#/proposal/a", "#/audit/a"))

    def test_empty_inventory_of_outcomes_is_zero_not_missing(self):
        v = value.compute([])
        self.assertEqual(v["totals"], {"recommended": {"count": 0, "value": 0.0}, "executed": {"count": 0, "value": 0.0}})
        self.assertEqual(set(v["categories"]), {"purchases_avoided", "working_capital_released", "duplicate_value_consolidated", "critical_stockouts_prevented"})


class TestValueEndToEnd(Lab):
    def test_value_follows_executions_and_does_not_count_dry_runs_or_rejections(self):
        props = self.scan()
        v0 = self.o.value()
        self.assertEqual(v0["totals"]["executed"], {"count": 0, "value": 0.0})
        self.assertGreater(v0["totals"]["recommended"]["count"], 3)
        seal = self.pick(props, "SEAL-3300")
        self.o.approve(seal["id"], "bob", "", execute=True, dry_run=True)
        self.assertEqual(self.o.value()["totals"]["executed"]["count"], 0)
        self.o.approve(seal["id"], "bob", "", execute=True, dry_run=False)
        merge = self.pick(props, "BRG-6205", "duplicate_item")
        self.o.approve(merge["id"], "tom", "same part", execute=True, dry_run=False)
        rej = self.pick(props, "BLT-B68")
        self.o.reject(rej["id"], "alice", "hold")
        v = self.o.value()
        c = v["categories"]
        self.assertEqual(c["critical_stockouts_prevented"]["executed"]["count"], 1)
        self.assertEqual(c["duplicate_value_consolidated"]["executed"], {"count": 1, "value": 161.0})
        self.assertEqual(c["purchases_avoided"]["rejected"]["count"], 1)
        self.assertEqual(v["totals"]["executed"]["count"], 2)
        # recommended is what the agent proposed; executed is a subset of it
        for k in c.values():
            self.assertLessEqual(k["executed"]["value"], k["recommended"]["value"] + 1e-9)

    def test_console_route(self):
        srv = CONSOLE.make_server(0, self.o)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        self.servers.append(srv)
        self.scan()
        d = self.http.get(f"http://127.0.0.1:{srv.server_address[1]}/api/value").json()
        self.assertIn("categories", d)
        self.assertIn("basis", d)
        self.assertEqual(self.http.get(f"http://127.0.0.1:{srv.server_address[1]}/api/kpis").status_code, 200)  # the dataset KPIs stay


if __name__ == "__main__":
    unittest.main(verbosity=2)
