"""Operator assistant: the read-only tools, against both mocks in-process. Every tool is typed, read-only and cites the records it used.

Run:  python -I -m pytest tests/test_assistant_tools.py -q
"""
import datetime as dt
import hashlib
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from assistant_lab import AssistantCase  # noqa: E402

from agent.assistant import models  # noqa: E402
from agent.assistant.toolbox import Toolbox  # noqa: E402
from agent.assistant.tools import Tools  # noqa: E402


def sha(path):
    return hashlib.sha256(open(path, "rb").read()).hexdigest() if os.path.exists(path) else None


class TestFindProposals(AssistantCase):
    def setUp(self):
        self.t = Tools(self.o)

    def ids(self, res):
        return {r.id for r in res.rows}

    def test_waiting_means_a_human_decision_is_outstanding(self):
        res = self.t.find_proposals(status="waiting")
        self.assertIsInstance(res, models.ProposalList)
        self.assertTrue(res.rows)
        self.assertTrue(all(r.status in ("proposed", "auto_approvable") and r.actionable for r in res.rows))
        self.assertIn(self.lab.open_req["id"], self.ids(res))
        self.assertNotIn(self.lab.sto["id"], self.ids(res))        # executed
        self.assertNotIn(self.lab.rejected["id"], self.ids(res))   # rejected

    def test_each_row_names_the_approver_the_roles_say_should_decide(self):
        rows = {r.id: r for r in self.t.find_proposals(status="waiting").rows}
        self.assertEqual(rows[self.lab.open_req["id"]].approver, "Kevin Doyle")      # requisitions go to the buyer
        self.assertEqual(rows[self.lab.open_merge["id"]].approver, "Tom Brennan")    # merges go to the data steward

    def test_plant_filter_matches_source_or_destination_plant(self):
        geismar = self.ids(self.t.find_proposals(plant="1720"))
        self.assertIn(self.lab.sto["id"], geismar)                 # Pasadena -> Geismar STO
        self.assertIn(self.lab.open_req["id"], geismar)            # requisition into Geismar
        self.assertNotIn(self.lab.t311["id"], geismar)             # inside Pasadena only

    def test_criticality_type_and_status_filters_combine(self):
        res = self.t.find_proposals(criticality="A", type="transfer", status="executed")
        self.assertEqual(self.ids(res), {self.lab.sto["id"]})
        res = self.t.find_proposals(type="requisition", status="open")
        self.assertTrue(res.rows and all(r.type == "requisition" for r in res.rows))

    def test_approver_and_decider_filters(self):
        luis = self.t.find_proposals(approver="Luis Ortega", status="waiting")
        self.assertTrue(luis.rows and all(r.approver == "Luis Ortega" and r.status in ("proposed", "auto_approvable") for r in luis.rows))
        self.assertEqual(self.t.find_proposals(approver="Marcus Bell", status="waiting").total, 0)   # his two decisions are made
        decided = self.t.find_proposals(decided_by="Marcus Bell")
        self.assertEqual(self.ids(decided), {self.lab.sto["id"], self.lab.rejected["id"]})

    def test_since_filters_on_the_date_of_the_last_decision_or_creation(self):
        tomorrow = str(dt.date.today() + dt.timedelta(days=1))
        self.assertEqual(self.t.find_proposals(status="executed", since=tomorrow).total, 0)
        self.assertGreaterEqual(self.t.find_proposals(status="executed", since=str(dt.date.today() - dt.timedelta(days=1))).total, 2)

    def test_free_text_query_matches_item_and_description(self):
        res = self.t.find_proposals(query="seals")
        self.assertTrue(res.rows and all("SEAL" in r.item for r in res.rows))

    def test_rows_are_ordered_by_risk_and_cite_their_proposals(self):
        res = self.t.find_proposals(status="waiting")
        scores = [r.risk_score for r in res.rows]
        self.assertEqual(scores, sorted(scores, reverse=True))
        self.assertEqual({c.id for c in res.citations if c.kind == "proposal"}, self.ids(res))
        self.assertTrue(all(c.href == f"/#/proposal/{c.id}" for c in res.citations if c.kind == "proposal"))

    def test_limit_caps_the_rows_but_not_the_total(self):
        res = self.t.find_proposals(limit=2)
        self.assertEqual(len(res.rows), 2)
        self.assertGreater(res.total, 2)


class TestExplainProposal(AssistantCase):
    def setUp(self):
        self.t = Tools(self.o)

    def test_open_requisition_names_the_policy_rules_and_who_it_waits_on(self):
        e = self.t.explain_proposal(self.lab.open_req["id"])
        self.assertIsInstance(e, models.ProposalExplanation)
        self.assertEqual(e.waiting_on["name"], "Kevin Doyle")
        self.assertEqual(e.waiting_on["title"], "Buyer")
        codes = {r.code for r in e.rules}
        self.assertIn("requisition_commits_money", codes)
        self.assertIn("criticality_a", codes)
        self.assertIn("waiting on Kevin Doyle", e.state)
        self.assertTrue(e.why and e.work_orders)
        self.assertIn(self.lab.open_req["id"], {c.id for c in e.citations})

    def test_value_over_threshold_is_its_own_rule(self):
        vfd = self.lab.rejected
        e = self.t.explain_proposal(vfd["id"])
        self.assertIn("value_over_threshold", {r.code for r in e.rules})
        self.assertIsNone(e.waiting_on)                            # already rejected
        self.assertIn("rejected by Marcus Bell", e.state)
        self.assertEqual(e.decisions[-1]["reason"], "Too expensive: use the spare drive in the crib")

    def test_executed_proposal_says_who_approved_it_and_when(self):
        e = self.t.explain_proposal(self.lab.sto["id"])
        self.assertIn("executed", e.state)
        self.assertIn("Marcus Bell", e.state)
        self.assertEqual(e.decisions[0]["who"], "Marcus Bell")
        self.assertEqual(e.decisions[0]["decision"], "approve")

    def test_merge_always_needs_the_steward(self):
        e = self.t.explain_proposal(self.lab.open_merge["id"])
        self.assertIn("merge_requires_human", {r.code for r in e.rules})
        self.assertEqual(e.waiting_on["name"], "Tom Brennan")

    def test_the_stored_approval_verdict_and_the_rules_agree(self):
        for p in self.o.proposals()["proposals"]:
            e = self.t.explain_proposal(p["id"])
            human = {r.code for r in e.rules} - {"auto_approvable", "informational"}
            if p["approval"]["required"]:
                self.assertTrue(human, p["id"])
            else:
                self.assertFalse(human, p["id"])

    def test_other_proposals_for_the_same_item_are_listed(self):
        e = self.t.explain_proposal(self.lab.sto["id"])
        self.assertTrue(any(o.type == "rebook" for o in e.others) or e.others == [])

    def test_unknown_proposal_is_a_clear_error(self):
        with self.assertRaises(models.ToolError) as cm:
            self.t.explain_proposal("P-DEADBEEF")
        self.assertIn("P-DEADBEEF", str(cm.exception))


class TestLookupMaterial(AssistantCase):
    def setUp(self):
        self.t = Tools(self.o)

    def test_item_shows_sap_and_maximo_stock_by_plant_and_storage_location(self):
        r = self.t.lookup_material(itemnum="BRG-6205")
        m = r.matches[0]
        self.assertEqual((m.itemnum, m.sap_material), ("BRG-6205", "BRG-6205"))
        places = {(s.storeroom, s.plant, s.sloc) for s in m.stock}
        self.assertIn(("CENTRAL", "1710", "171A"), places)
        self.assertIn(("SATELLITE", "1710", "171B"), places)
        central = next(s for s in m.stock if s.storeroom == "CENTRAL")
        self.assertEqual(central.place, "Pasadena Works / Main Stores")
        self.assertIsNotNone(central.sap_qty)
        self.assertEqual(central.available, central.on_hand - central.reserved)

    def test_open_reservations_come_from_active_work_orders(self):
        m = self.t.lookup_material(itemnum="BLT-B68").matches[0]
        self.assertEqual({r.wonum for r in m.reservations}, {"WO-10305", "WO-10306"})
        self.assertEqual({r.asset for r in m.reservations}, {"CV-14", "CV-15"})
        sat = next(s for s in m.stock if s.storeroom == "SATELLITE")
        self.assertEqual((sat.on_hand, sat.reserved, sat.available), (8, 7, 1))

    def test_plant_filter_limits_the_stock_rows(self):
        m = self.t.lookup_material(itemnum="SEAL-3300", plant="1720").matches[0]
        self.assertEqual({s.plant for s in m.stock}, {"1720"})

    def test_duplicates_focus_returns_the_whole_cluster_with_interchange_evidence(self):
        r = self.t.lookup_material(query="6205 bearings", focus="duplicates")
        self.assertEqual(len(r.clusters), 1)
        c = r.clusters[0]
        self.assertEqual(c.survivor, "BRG-6205")
        self.assertEqual({m.itemnum for m in c.members}, {"BRG-6205", "BRG-6205-B", "BRG-6205-FAG", "BRG-6205-NSK", "BRG-6205-GEN"})
        self.assertEqual(next(m for m in c.members if m.itemnum == "BRG-6205-GEN").role, "review")
        self.assertTrue(any("interchange" in s for s in c.interchange))
        self.assertTrue(c.proposal and c.proposal_status)
        self.assertIn(c.proposal, {x.id for x in r.citations if x.kind == "proposal"})

    def test_query_matches_by_part_number_and_category_word(self):
        r = self.t.lookup_material(query="SKF 6205")
        self.assertEqual({m.itemnum for m in r.matches}, {"BRG-6205", "BRG-6205-B"})
        seals = self.t.lookup_material(query="seals").matches
        self.assertTrue(seals and all("SEAL" in m.itemnum for m in seals))

    def test_asset_tag_resolves_through_work_orders_and_descriptions(self):
        r = self.t.lookup_material(asset="P-207A")
        self.assertEqual(r.matches[0].itemnum, "SEAL-3300")        # WO-20418 and the item description both name the pump
        r = self.t.lookup_material(asset="P-207A", query="seal")
        self.assertEqual([m.itemnum for m in r.matches], ["SEAL-3300"])

    def test_an_item_in_a_cluster_knows_its_survivor(self):
        m = self.t.lookup_material(itemnum="BRG-6205-FAG").matches[0]
        self.assertEqual(m.cluster_role, "duplicate")
        self.assertTrue(m.cluster)

    def test_no_match_is_an_error_not_an_empty_guess(self):
        with self.assertRaises(models.ToolError):
            self.t.lookup_material(query="quantum flux capacitor")
        with self.assertRaises(models.ToolError):
            self.t.lookup_material(itemnum="NOPE-1")

    def test_items_cite_themselves(self):
        r = self.t.lookup_material(itemnum="BRG-6205")
        self.assertIn("BRG-6205", {c.id for c in r.citations if c.kind == "item"})


class TestTraceExecution(AssistantCase):
    def setUp(self):
        self.t = Tools(self.o)

    def test_sto_trace_lists_every_sap_and_maximo_document_with_its_system(self):
        tr = self.t.trace_execution(proposal_id=self.lab.sto["id"]).traces[0]
        by_type = {d.type: d for d in tr.documents}
        self.assertEqual(tr.status, "completed")
        self.assertEqual(by_type["PurchaseOrder UB"].system, "SAP")
        self.assertEqual(by_type["MaterialDocument 641"].system, "SAP")
        self.assertEqual(by_type["MaterialDocument 101"].system, "SAP")
        self.assertEqual(by_type["INVUSE"].system, "MAXIMO")
        self.assertTrue(by_type["MaterialDocument 641"].number.isdigit())
        self.assertTrue(tr.reconcile["ok"])
        self.assertIn("reconcil", tr.message.lower())

    def test_audit_entries_carry_stable_ids_and_cite_the_decision(self):
        tr = self.t.trace_execution(proposal_id=self.lab.sto["id"]).traces[0]
        events = {a.event for a in tr.audit}
        self.assertTrue({"decision", "execution_started", "execution_finished"} <= events)
        self.assertTrue(all(a.id.startswith("AUD-") for a in tr.audit))
        again = self.t.trace_execution(proposal_id=self.lab.sto["id"]).traces[0]
        self.assertEqual([a.id for a in tr.audit], [a.id for a in again.audit])
        self.assertTrue(any("Marcus Bell" in a.summary for a in tr.audit if a.event == "decision"))
        self.assertIn("audit", {c.kind for c in tr.citations})
        self.assertIn("sap_doc", {c.kind for c in tr.citations})
        self.assertIn("maximo_doc", {c.kind for c in tr.citations})

    def test_311_trace_for_an_intra_plant_move(self):
        tr = self.t.trace_execution(proposal_id=self.lab.t311["id"]).traces[0]
        self.assertTrue(any(d.type.startswith("MaterialDocument 311") or "311" in d.type for d in tr.documents))

    def test_trace_by_asset_finds_the_seal_that_was_posted(self):
        res = self.t.trace_execution(asset="P-207A")
        self.assertEqual(res.traces[0].proposal.item, "SEAL-3300")
        self.assertEqual(res.traces[0].status, "completed")

    def test_trace_by_item_skips_proposals_that_never_ran(self):
        res = self.t.trace_execution(item="SEAL-3300")
        self.assertTrue(all(t.status != "none" for t in res.traces))

    def test_a_proposal_that_never_ran_says_so_instead_of_inventing_documents(self):
        tr = self.t.trace_execution(proposal_id=self.lab.open_req["id"]).traces[0]
        self.assertEqual((tr.status, tr.documents), ("none", []))
        self.assertIn("not been executed", tr.message)

    def test_nothing_found_is_a_clear_error(self):
        with self.assertRaises(models.ToolError):
            self.t.trace_execution(proposal_id="P-DEADBEEF")
        with self.assertRaises(models.ToolError):
            self.t.trace_execution()


class TestValueRecord(AssistantCase):
    def setUp(self):
        self.t = Tools(self.o)

    def test_executed_value_counts_only_reconciled_executions_and_is_split_by_category(self):
        v = self.t.value_record()
        self.assertIsInstance(v, models.ValueSummary)
        crit = next(c for c in v.categories if c.key == "critical_stockouts_prevented")
        self.assertEqual((crit.executed_count, crit.executed_value), (1, self.lab.sto["value"]))
        self.assertGreater(v.recommended_value, v.executed_value)
        self.assertEqual(v.moved_count, 2)                          # the STO and the 311 moved stock instead of buying
        self.assertAlmostEqual(v.moved_instead_of_bought, self.lab.sto["value"] + self.lab.t311["value"], places=2)

    def test_plant_filter_uses_the_receiving_plant(self):
        v = self.t.value_record(plant="1720")
        self.assertEqual(v.plant_name, "Geismar Works")
        self.assertEqual(v.moved_count, 1)
        self.assertEqual(v.moved_instead_of_bought, self.lab.sto["value"])
        v = self.t.value_record(plant="1710")
        self.assertEqual(v.moved_instead_of_bought, self.lab.t311["value"])

    def test_the_window_applies_to_when_the_execution_finished(self):
        old = self.t.value_record(since=str(dt.date.today() + dt.timedelta(days=1)))
        self.assertEqual((old.moved_count, old.executed_value), (0, 0.0))
        new = self.t.value_record(since=str(dt.date.today()), until=str(dt.date.today()))
        self.assertEqual(new.moved_count, 2)

    def test_every_outcome_links_to_its_proposal(self):
        v = self.t.value_record()
        self.assertEqual({o["id"] for o in v.outcomes}, {self.lab.sto["id"], self.lab.t311["id"]})
        self.assertEqual({c.id for c in v.citations if c.kind == "proposal"}, {self.lab.sto["id"], self.lab.t311["id"]})
        self.assertIn("value", {c.kind for c in v.citations})


class TestConnectionHealth(AssistantCase):
    def test_reports_both_systems_with_mode_and_latency(self):
        h = Tools(self.o).connection_health()
        self.assertEqual([s.name for s in h.systems], ["SAP S/4HANA", "IBM Maximo Manage"])
        self.assertTrue(all(s.healthy and s.mode == "mock" for s in h.systems))
        self.assertTrue(all(isinstance(s.latency_ms, int) for s in h.systems))
        self.assertEqual({c.kind for c in h.citations}, {"system"})


class TestReadOnly(AssistantCase):
    def test_no_tool_changes_proposals_the_ledger_or_business_audit_events(self):
        rt = self.o.cfg.runtime_dir
        before = {n: sha(os.path.join(rt, n)) for n in ("proposals.json", "ledger.jsonl")}
        events = [r for r in self.o.audit.read(10 ** 7) if r["event"] != "http"]
        t = Tools(self.o)
        t.find_proposals(status="waiting")
        t.explain_proposal(self.lab.open_req["id"])
        t.lookup_material(itemnum="BRG-6205")
        t.lookup_material(query="6205", focus="duplicates")
        t.trace_execution(proposal_id=self.lab.sto["id"])
        t.value_record()
        t.connection_health()
        self.assertEqual(before, {n: sha(os.path.join(rt, n)) for n in before})
        self.assertEqual(events, [r for r in self.o.audit.read(10 ** 7) if r["event"] != "http"])


class TestToolboxArguments(AssistantCase):
    def run_tool(self, name, **args):
        return Toolbox(self.o).run(name, args)

    def test_a_list_or_dict_where_text_is_expected_is_bad_args_not_a_crash(self):
        for bad in (["waiting", "approved"], {"a": 1}, 7, True):
            out = self.run_tool("find_proposals", status=bad)
            self.assertEqual(out.error_code, "bad_args", repr(bad))
            self.assertIn("status", out.error)
            self.assertIsNone(out.result)

    def test_enum_arguments_must_be_one_of_the_listed_values(self):
        out = self.run_tool("find_proposals", criticality="Z")
        self.assertEqual(out.error_code, "bad_args")
        self.assertIn("criticality", out.error)

    def test_other_tools_check_types_too(self):
        self.assertEqual(self.run_tool("explain_proposal", proposal_id=["P-1"]).error_code, "bad_args")
        self.assertEqual(self.run_tool("lookup_material", itemnum={"x": 1}).error_code, "bad_args")
        self.assertEqual(self.run_tool("value_record", since=20261201).error_code, "bad_args")

    def test_well_formed_arguments_still_run(self):
        out = self.run_tool("find_proposals", status="waiting")
        self.assertIsNone(out.error)
        self.assertTrue(out.result.rows)


if __name__ == "__main__":
    unittest.main()
