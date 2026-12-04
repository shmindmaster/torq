"""Persona workspaces: the read adapters in agent/personas and the console routes in console/personas, on the mock SAP and mock Maximo.

Run:  python -I -m pytest tests/test_personas.py -q      (or: python -I tests/test_personas.py)"""
import datetime as dt
import os
import sys
import threading
import time
import unittest
from unittest import mock

TESTS = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, TESTS)
sys.path.insert(0, os.path.dirname(TESTS))
from persona_lab import NOW, PersonaLab  # noqa: E402

from agent import clock  # noqa: E402
from agent.orchestrator import AgentError  # noqa: E402
from agent.personas import approver, controller, planner, steward, storeroom  # noqa: E402


class TestPlanner(PersonaLab):
    def setUp(self):
        self.ws = planner.workspace(self.o, "Dana Whitfield")
        self.wos = {w["wonum"]: w for w in self.ws["work_orders"]}

    def test_this_week_lists_only_work_orders_of_danas_site_sorted_by_due_date(self):
        self.assertEqual(self.ws["person"]["name"], "Dana Whitfield")
        self.assertEqual(self.ws["site"], "NASHUA")
        self.assertEqual(list(self.wos), ["WO-20418", "WO-20470", "WO-20488", "WO-20499", "WO-20431"])
        self.assertEqual([w["due_date"] for w in self.ws["work_orders"]], sorted(w["due_date"] for w in self.ws["work_orders"]))

    def test_a_work_order_carries_asset_tag_description_due_and_crew(self):
        w = self.wos["WO-20418"]
        self.assertEqual((w["asset"]["tag"], w["asset"]["description"]), ("P-207A", "Reactor Feed Pump"))
        self.assertEqual((w["crew"], w["due_date"], w["days_to_due"]), ("E&I Crew", "2026-12-04", 2))
        self.assertIn("seal", w["description"].lower())

    def test_a_wider_window_includes_later_work_orders(self):
        wide = planner.workspace(self.o, "Dana Whitfield", days=30)
        self.assertIn("WO-20500", [w["wonum"] for w in wide["work_orders"]])
        self.assertGreater(len(wide["work_orders"]), len(self.ws["work_orders"]))

    def test_reserved_part_shows_on_hand_reserved_and_available(self):
        line = self.wos["WO-20418"]["parts"][0]
        self.assertEqual(line["item"], "SEAL-3300")
        self.assertEqual((line["needed"], line["on_hand"], line["reserved"], line["available"]), (2, 0, 2, -2))
        self.assertEqual(line["storeroom"], "NASH-MAIN")
        self.assertEqual(line["place"], "Geismar Works / Main Stores")

    def test_green_when_on_hand_covers_the_reservation(self):
        self.assertEqual(self.wos["WO-20431"]["readiness"], "green")
        self.assertEqual(self.wos["WO-20431"]["parts"][0]["readiness"], "green")

    def test_amber_when_a_transfer_proposal_covers_the_gap_before_the_due_date(self):
        part = self.wos["WO-20418"]["parts"][0]
        self.assertEqual(part["readiness"], "amber")
        move = part["inbound"][0]
        self.assertEqual((move["kind"], move["state"], move["qty"]), ("transfer", "awaiting_approval", 4))
        self.assertEqual(move["approver"], "Marcus Bell")
        self.assertEqual(move["from"], "Pasadena Works / Main Stores")
        self.assertEqual(move["eta"], "2026-12-03")
        self.assertIn("2", part["reason"])  # says how many are short

    def test_red_when_the_only_cover_is_a_requisition_that_arrives_after_the_due_date(self):
        part = self.wos["WO-20470"]["parts"][0]
        self.assertEqual(part["readiness"], "red")
        req = part["inbound"][0]
        self.assertEqual((req["kind"], req["state"]), ("requisition", "awaiting_approval"))
        self.assertGreater(req["eta"], self.wos["WO-20470"]["due_date"])
        self.assertIn("lead time", part["reason"].lower())

    def test_work_order_readiness_is_the_worst_of_its_parts(self):
        order = {"green": 0, "amber": 1, "red": 2}
        for w in self.ws["work_orders"]:
            self.assertEqual(w["readiness"], max((p["readiness"] for p in w["parts"]), key=order.get))
        counts = self.ws["summary"]
        self.assertEqual(sum(counts[c] for c in ("red", "amber", "green")), len(self.wos))
        self.assertEqual(counts["red"], 1)

    def test_drill_down_says_what_the_agent_did_for_the_part(self):
        events = self.wos["WO-20418"]["parts"][0]["agent_activity"]
        self.assertEqual(events[0]["actor"], "Torq agent")
        self.assertIn("SEAL-3300", events[0]["text"])
        self.assertTrue(events[0]["proposal"].startswith("P-"))
        self.assertTrue(any("safety stock" in r or "reserved" in r for e in events for r in e.get("why", [])))

    def test_unknown_person_and_wrong_role_are_refused(self):
        with self.assertRaises(AgentError):
            planner.workspace(self.o, "Nobody Here")
        with self.assertRaises(AgentError):
            planner.workspace(self.o, "Luis Ortega")


class TestApprovalQueue(PersonaLab):
    def setUp(self):
        self.q = approver.queue(self.o, "Marcus Bell")
        self.cards = {c["item"]: c for c in self.q["cards"]}

    def test_queue_holds_what_policy_routes_to_the_maintenance_manager(self):
        self.assertEqual(self.q["person"]["name"], "Marcus Bell")
        self.assertEqual(set(self.cards), {"SEAL-3300", "VFD-ACS580-15", "PLC-1756-OB16", "SEAL-3310", "PLC-1756-IB16"})
        for c in self.q["cards"]:
            self.assertTrue(c["critical"] or c["value"] > self.o.cfg.policy["approval_value_threshold"], c["item"])

    def test_headline_counts_waiting_and_critical(self):
        s = self.q["summary"]
        self.assertEqual((s["waiting"], s["critical"]), (5, 4))
        self.assertEqual(s["headline"], "5 approvals waiting, 4 critical")
        self.assertAlmostEqual(s["value"], sum(c["value"] for c in self.q["cards"]), places=2)

    def test_critical_cards_come_first_then_by_days_to_the_work_order(self):
        flags = [c["critical"] for c in self.q["cards"]]
        self.assertEqual(flags, sorted(flags, reverse=True))

    def test_card_names_the_asset_at_risk_with_its_work_order(self):
        c = self.cards["SEAL-3300"]
        self.assertEqual((c["asset"]["tag"], c["asset"]["description"]), ("P-207A", "Reactor Feed Pump"))
        self.assertEqual((c["asset"]["wonum"], c["asset"]["due_date"], c["asset"]["days_to_due"]), ("WO-20418", "2026-12-04", 2))
        self.assertEqual((c["value"], c["qty"], c["type"]), (2560.0, 4, "transfer"))
        self.assertEqual((c["from"], c["to"]), ("Pasadena Works / Main Stores", "Geismar Works / Main Stores"))

    def test_card_states_the_policy_rule_that_requires_the_manager(self):
        codes = {r["code"] for r in self.cards["SEAL-3300"]["rules"]}
        self.assertEqual(codes, {"CRITICALITY_A"})
        self.assertIn("Criticality A", self.cards["SEAL-3300"]["rules"][0]["text"])
        self.assertEqual({r["code"] for r in self.cards["VFD-ACS580-15"]["rules"]}, {"OVER_THRESHOLD"})
        self.assertIn("$5,000", self.cards["VFD-ACS580-15"]["rules"][0]["text"])
        self.assertEqual({r["code"] for r in self.cards["SEAL-3310"]["rules"]}, {"CRITICALITY_A", "OVER_THRESHOLD", "PURCHASE"})

    def test_card_carries_a_short_evidence_summary(self):
        ev = self.cards["SEAL-3300"]["evidence"]
        self.assertTrue(1 <= len(ev) <= 3)
        self.assertTrue(any("reserved" in line or "available" in line for line in ev))

    def test_someone_else_gets_their_own_queue(self):
        luis = approver.queue(self.o, "Luis Ortega")
        self.assertTrue(luis["cards"])
        self.assertTrue(all(c["approver"] == "Luis Ortega" and not c["escalated"] for c in luis["cards"]))
        self.assertNotIn("SEAL-3300", {c["item"] for c in luis["cards"]})


class TestApprovalDecisions(PersonaLab):
    fresh = True

    def decide(self, item, decision, comment="", type_="transfer", who="Marcus Bell"):
        p = self.proposal(item, type_)
        return approver.decide(self.o, p["id"], who, decision, comment), p["id"]

    def test_approve_with_comment_records_the_comment_and_leaves_posting_to_the_storeroom(self):
        res, pid = self.decide("SEAL-3300", "approve_with_comment", "Ship today, Geismar outage starts Friday")
        p = self.o.get(pid)
        self.assertEqual(p["status"], "approved")
        self.assertEqual((p["decisions"][-1]["who"], p["decisions"][-1]["reason"], p["decisions"][-1]["role"]), ("Marcus Bell", "Ship today, Geismar outage starts Friday", "Maintenance Manager"))
        self.assertEqual(p["execution"]["status"], "none")  # approving does not post anything
        self.assertEqual(res["next_step"], "Luis Ortega ships it from Pasadena Works.")
        self.assertNotIn(pid, [c["id"] for c in res["queue"]["cards"]])
        self.assertEqual(res["queue"]["summary"]["waiting"], 4)

    def test_reject_needs_a_reason_and_records_it(self):
        p = self.proposal("VFD-ACS580-15")
        with self.assertRaises(AgentError):
            approver.decide(self.o, p["id"], "Marcus Bell", "reject", "  ")
        self.assertEqual(self.o.get(p["id"])["status"], "proposed")
        res, pid = self.decide("VFD-ACS580-15", "reject", "Use the spare from the Unit 2 crib first")
        self.assertEqual(self.o.get(pid)["status"], "rejected")
        self.assertEqual(self.o.get(pid)["decisions"][-1]["reason"], "Use the spare from the Unit 2 crib first")

    def test_plain_approve_defaults_the_reason_and_a_comment_decision_needs_text(self):
        p = self.proposal("PLC-1756-IB16", "requisition")
        with self.assertRaises(AgentError):
            approver.decide(self.o, p["id"], "Marcus Bell", "approve_with_comment", "")
        res = approver.decide(self.o, p["id"], "Marcus Bell", "approve", "")
        self.assertEqual(self.o.get(p["id"])["decisions"][-1]["reason"], "Approved")
        self.assertEqual(res["next_step"], "Kevin Doyle releases the purchase requisition.")

    def test_a_decision_is_refused_for_a_proposal_outside_the_persons_queue(self):
        p = self.proposal("BRG-6205", "duplicate_item")
        with self.assertRaises(AgentError):
            approver.decide(self.o, p["id"], "Marcus Bell", "approve", "")
        with self.assertRaises(AgentError):
            approver.decide(self.o, "P-NOSUCH", "Marcus Bell", "approve", "")
        with self.assertRaises(AgentError):
            approver.decide(self.o, self.proposal("SEAL-3310", "requisition")["id"], "Marcus Bell", "maybe", "")


class TestStoreroomPickList(PersonaLab):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        for item in ("CON-3P-40A", "BRG-6205"):  # one STO delivery (cross-plant) and one storage-location transfer (same plant), both approved
            cls.o.approve(cls.find(item)["id"], "Luis Ortega", "ok")

    def setUp(self):
        self.ws = storeroom.workspace(self.o, "Luis Ortega")
        self.lines = {l["item"]: l for l in self.ws["pick_list"]}

    def test_pick_list_is_outbound_from_this_plant_only_and_pending_approval_is_read_only(self):
        self.assertEqual(self.ws["person"]["name"], "Luis Ortega")
        self.assertEqual(self.ws["plant"], "1710")
        for l in self.ws["pick_list"]:
            self.assertEqual(l["from_plant"], "1710")
        self.assertEqual(self.lines["CON-3P-40A"]["status"], "approved")
        self.assertTrue(self.lines["CON-3P-40A"]["can_confirm"])
        waiting = self.lines["BLT-B68"]
        self.assertEqual(waiting["status"], "proposed")
        self.assertFalse(waiting["can_confirm"])
        self.assertIn("Awaiting approval", waiting["status_text"])

    def test_line_has_bin_quantity_and_where_it_goes(self):
        l = self.lines["CON-3P-40A"]
        self.assertEqual((l["qty"], l["uom"], l["storeroom"]), (4, "EA", "CENTRAL"))
        self.assertTrue(l["bin"].startswith("C-"))
        self.assertEqual((l["from_place"], l["to_place"]), ("Pasadena Works / Main Stores", "Geismar Works / Main Stores"))
        self.assertEqual(l["mode"], "sto_delivery")
        self.assertEqual(self.lines["BRG-6205"]["mode"], "transfer_311")

    def test_delivery_number_is_not_invented_before_the_shipment_is_confirmed(self):
        self.assertIsNone(self.lines["CON-3P-40A"]["delivery"])
        self.assertIn("confirm", self.lines["CON-3P-40A"]["delivery_note"].lower())
        self.assertEqual(self.lines["BRG-6205"]["delivery_note"], "No delivery: a storage-location transfer posts a 311 document.")
        self.assertEqual(self.lines["CON-3P-40A"]["documents"], [])

    def test_ready_lines_sort_before_lines_waiting_for_approval(self):
        order = [l["status"] for l in self.ws["pick_list"]]
        self.assertLess(order.index("approved"), order.index("proposed"))
        self.assertEqual(self.ws["summary"]["ready"], 2)

    def test_inbound_receipts_expected_at_this_plant(self):
        rows = {(r["kind"], r["item"]): r for r in self.ws["inbound"]}
        shipped = rows[("transfer_in_transit", "FLT-HYD-10M")]
        self.assertEqual((shipped["qty"], shipped["eta"], shipped["reference"]), (6, "2026-12-03", "TR-9001"))
        self.assertEqual(shipped["to_place"], "Pasadena Works / Unit 2 Satellite Crib")
        self.assertEqual(shipped["system"], "MAXIMO")
        planned = rows[("transfer_planned", "IMP-PMP-4X3")]  # Geismar to Pasadena, still to be approved
        self.assertEqual(planned["state"], "awaiting_approval")
        self.assertTrue(all(r["to_plant"] == "1710" for r in self.ws["inbound"]))


class TestStoreroomConfirm(PersonaLab):
    fresh = True

    def test_confirm_posts_the_sto_chain_and_prints_the_existing_documents(self):
        p = self.proposal("SEAL-3300")
        self.o.approve(p["id"], "Marcus Bell", "Ship today")
        res = storeroom.confirm(self.o, p["id"], "Luis Ortega")
        self.assertEqual(res["status"], "executed")
        line = next(l for l in res["workspace"]["pick_list"] if l["proposal"] == p["id"])
        self.assertFalse(line["can_confirm"])
        self.assertRegex(line["sto"], r"^45\d{8}$")
        self.assertRegex(line["delivery"], r"^80\d{6}$")
        self.assertTrue(line["gi_641"])
        self.assertEqual([d["name"] for d in line["documents"]], ["delivery_note", "label"])
        self.assertTrue(all(d["url"].startswith(f"/api/docs/{p['id']}/") for d in line["documents"]))
        self.assertEqual(self.o.get(p["id"])["execution"]["reconcile"]["ok"], True)
        self.assertEqual(self.o.get(p["id"])["execution"]["steps"][0]["step"], "PRECHECK")
        self.assertIn("Luis Ortega", [r["actor"] for r in self.o.audit.read(1000, p["id"], "execution_started")])

    def test_confirm_is_read_only_when_the_step_is_not_pending(self):
        p = self.proposal("BLT-B68")  # still waiting for approval
        with self.assertRaises(AgentError) as e:
            storeroom.confirm(self.o, p["id"], "Luis Ortega")
        self.assertIn("approval", str(e.exception))
        self.assertEqual(self.o.get(p["id"])["execution"]["status"], "none")
        done = self.proposal("BRG-6205")
        self.o.approve(done["id"], "Luis Ortega", "ok")
        storeroom.confirm(self.o, done["id"], "Luis Ortega")
        with self.assertRaises(AgentError) as e:
            storeroom.confirm(self.o, done["id"], "Luis Ortega")  # a second click must not post again
        self.assertIn("executed", str(e.exception))
        self.assertEqual(self.o.get(done["id"])["execution"]["attempt"], 1)

    def test_confirm_is_refused_for_another_plants_transfer_and_for_other_roles(self):
        p = self.proposal("IMP-PMP-4X3")  # ships from Geismar, not Pasadena
        self.o.approve(p["id"], "Luis Ortega", "ok")
        with self.assertRaises(AgentError):
            storeroom.confirm(self.o, p["id"], "Luis Ortega")
        with self.assertRaises(AgentError):
            storeroom.confirm(self.o, p["id"], "Dana Whitfield")


class TestStewardCluster(PersonaLab):
    def setUp(self):
        self.wb = steward.workbench(self.o, "Tom Brennan")
        self.cluster = next(c for c in self.wb["clusters"] if c["survivor"] == "BRG-6205")
        self.d = steward.cluster_detail(self.o, self.cluster["id"])
        self.members = {m["itemnum"]: m for m in self.d["members"]}

    def test_workbench_lists_the_duplicate_cluster_with_its_merge_proposal(self):
        self.assertEqual(self.wb["person"]["name"], "Tom Brennan")
        self.assertEqual(self.cluster["survivor"], "BRG-6205")
        self.assertEqual(self.cluster["retire"], ["BRG-6205-B", "BRG-6205-FAG", "BRG-6205-NSK"])
        self.assertEqual(self.cluster["proposal_status"], "proposed")
        self.assertEqual(self.wb["summary"]["clusters"], 2)  # the 6205 family and the 6310 pair
        self.assertEqual(len(self.wb["clusters"]), 2)

    def test_side_by_side_members_with_roles(self):
        self.assertEqual(list(self.members), ["BRG-6205", "BRG-6205-B", "BRG-6205-FAG", "BRG-6205-NSK", "BRG-6205-GEN"])
        self.assertEqual([m["role"] for m in self.members.values()], ["survivor", "duplicate", "duplicate", "duplicate", "review"])
        self.assertEqual(self.d["survivor"], self.d["default_survivor"])

    def test_attribute_comparison_flags_the_rows_that_differ(self):
        rows = {r["key"]: r for r in self.d["attributes"]}
        self.assertEqual(rows["designation"]["differs"], False)  # all four are a 6205
        self.assertTrue(rows["normalized_mpn"]["differs"])
        self.assertEqual(rows["normalized_mpn"]["values"]["BRG-6205"], "62052RS1")
        self.assertEqual(rows["normalized_mpn"]["values"]["BRG-6205-B"], "62052RS1")
        self.assertEqual(rows["canonical_manufacturer"]["values"]["BRG-6205-B"], "SKF")  # "S.K.F." as entered
        self.assertEqual(rows["manufacturer"]["values"]["BRG-6205-B"], "S.K.F.")

    def test_interchange_and_normalization_evidence_per_duplicate(self):
        kinds = {m: {e["type"] for e in v["evidence"]} for m, v in self.members.items()}
        self.assertIn("normalized_mpn", kinds["BRG-6205-B"])
        self.assertIn("interchange", kinds["BRG-6205-FAG"])
        self.assertEqual(self.members["BRG-6205"]["evidence"], [])
        self.assertIn("interchange group", " ".join(e["detail"] for e in self.members["BRG-6205-FAG"]["evidence"]))

    def test_stock_value_open_documents_and_reservations_per_member(self):
        surv = self.members["BRG-6205"]
        self.assertEqual((surv["on_hand"], surv["value"]), (25, 355.0))
        sat = next(s for s in surv["stock"] if s["storeroom"] == "SATELLITE")
        self.assertEqual((sat["qty"], sat["reserved"], sat["place"]), (1, 4, "Pasadena Works / Unit 2 Satellite Crib"))
        self.assertEqual(sat["reservations"][0]["wonum"], "WO-10231")
        self.assertTrue(any(d["kind"] == "Stock transfer" and d["status"] == "proposed" for d in surv["open_documents"]))
        self.assertEqual(self.d["totals"], {"on_hand": 36, "value": 516.0})

    def test_choosing_another_survivor_previews_the_merge_for_that_choice(self):
        alt = steward.cluster_detail(self.o, self.cluster["id"], survivor="BRG-6205-FAG")
        self.assertEqual(alt["survivor"], "BRG-6205-FAG")
        # FAG has inventory records at CENTRAL and NASH-MAIN only: the members holding stock at SATELLITE cannot be merged into it yet
        self.assertEqual(alt["plan"]["retire"], ["BRG-6205-B"])
        self.assertEqual({x["itemnum"] for x in alt["plan"]["left_out"]}, {"BRG-6205", "BRG-6205-NSK"})
        self.assertIn("holds stock at SATELLITE, where BRG-6205-FAG has no inventory record", alt["plan"]["left_out"][0]["reason"])
        self.assertTrue(all(l["to_item"] == "BRG-6205-FAG" for l in alt["plan"]["lines"]))
        self.assertEqual(alt["plan"]["value_moved"], round(sum(l["value"] for l in alt["plan"]["lines"]), 2))
        self.assertEqual({m["itemnum"]: m["role"] for m in alt["members"]}["BRG-6205"], "duplicate")

    def test_only_confirmed_members_can_survive(self):
        with self.assertRaises(AgentError):
            steward.cluster_detail(self.o, self.cluster["id"], survivor="BRG-6205-GEN")  # review-only
        with self.assertRaises(AgentError):
            steward.cluster_detail(self.o, self.cluster["id"], survivor="SEAL-3300")
        with self.assertRaises(AgentError):
            steward.cluster_detail(self.o, "C-00000000")


class TestStewardMerge(PersonaLab):
    fresh = True

    def cluster_id(self):
        return next(c["id"] for c in steward.workbench(self.o)["clusters"] if c["survivor"] == "BRG-6205")

    def test_submitting_the_default_survivor_marks_the_existing_proposal_submitted(self):
        existing = self.proposal("BRG-6205", "duplicate_item")
        res = steward.submit_merge(self.o, self.cluster_id(), "BRG-6205", "Tom Brennan", "Same SKF 6205 under four numbers")
        self.assertEqual(res["proposal"], existing["id"])
        p = self.o.get(existing["id"])
        self.assertEqual(p["status"], "proposed")  # submitted, still to be approved
        sub = [d for d in p["decisions"] if d["decision"] == "submitted"]
        self.assertEqual((sub[0]["who"], sub[0]["role"], sub[0]["reason"]), ("Tom Brennan", "Master Data Steward", "Same SKF 6205 under four numbers"))
        self.assertTrue(self.o.audit.read(100, existing["id"], "merge_submitted"))
        again = steward.submit_merge(self.o, self.cluster_id(), "BRG-6205", "Tom Brennan")
        self.assertTrue(again["already_submitted"])
        self.assertEqual(len([d for d in self.o.get(existing["id"])["decisions"] if d["decision"] == "submitted"]), 1)

    def test_a_different_survivor_becomes_a_normal_proposal_and_supersedes_the_old_one(self):
        old = self.proposal("BRG-6205", "duplicate_item")
        res = steward.submit_merge(self.o, self.cluster_id(), "BRG-6205-FAG", "Tom Brennan", "FAG is what Geismar buys")
        self.assertNotEqual(res["proposal"], old["id"])
        new = self.o.get(res["proposal"])
        self.assertEqual((new["type"], new["status"], new["merge"]["survivor"], new["item"]), ("duplicate_item", "proposed", "BRG-6205-FAG", "BRG-6205-FAG"))
        self.assertEqual(new["merge"]["retire"], ["BRG-6205-B"])
        self.assertTrue(any("BRG-6205-NSK" in w for w in new["reasons"]))  # the left-out members are explained
        self.assertEqual(new["approval"]["approver"]["name"], "Tom Brennan")
        self.assertTrue(new["approval"]["required"])
        self.assertTrue(new["planned_documents"]["sap"])
        self.assertEqual(self.o.get(old["id"])["status"], "rejected")
        self.assertIn("Superseded", self.o.get(old["id"])["decisions"][-1]["reason"])
        # the existing flow takes it from here: a dry run of the 309 postings validates it
        done = self.o.approve(new["id"], "Tom Brennan", "approved", execute=True, dry_run=True)
        self.assertEqual(done["status"], "dry_run_done")

    def test_a_submitted_proposal_survives_the_next_scan(self):
        res = steward.submit_merge(self.o, self.cluster_id(), "BRG-6205-FAG", "Tom Brennan")
        self.o.scan("agent-nightly")
        self.assertEqual(self.o.get(res["proposal"])["status"], "proposed")

    def test_only_the_steward_role_submits_and_bad_choices_are_refused(self):
        with self.assertRaises(AgentError):
            steward.submit_merge(self.o, self.cluster_id(), "BRG-6205", "Dana Whitfield")
        with self.assertRaises(AgentError):
            steward.submit_merge(self.o, self.cluster_id(), "BRG-6205-GEN", "Tom Brennan")


class TestNewMaterialRequest(PersonaLab):
    def test_gate_blocks_a_duplicate_and_names_the_existing_material(self):
        r = steward.check_material(self.o, {"description": "Ball bearing 6205 2RS", "manufacturer": "SKF", "mpn": "6205-2RSH"})
        self.assertEqual(r["decision"], "block")
        self.assertEqual(r["use_instead"], "BRG-6205")
        self.assertEqual(r["matches"][0]["itemnum"], "BRG-6205")
        self.assertIn("Use existing material BRG-6205", r["reasons"][-1])

    def test_gate_warns_on_similar_text_and_allows_the_unrelated(self):
        w = steward.check_material(self.o, {"description": "SEAL MECH JC T21 1.75 PUMP"})
        self.assertEqual((w["decision"], w["matches"][0]["itemnum"]), ("warn", "SEAL-3300"))
        a = steward.check_material(self.o, {"description": "Hydraulic hose 1/2in 3000psi", "manufacturer": "Gates", "mpn": "G2-8"})
        self.assertEqual((a["decision"], a["matches"]), ("allow", []))

    def test_checking_while_typing_writes_no_audit_row(self):
        before = len(self.o.audit.read(100000, event="material_check"))
        steward.check_material(self.o, {"description": "Ball bearing 6205 2RS", "manufacturer": "SKF", "mpn": "6205-2RSH"})
        self.assertEqual(len(self.o.audit.read(100000, event="material_check")), before)
        with self.assertRaises(AgentError):
            steward.check_material(self.o, {"description": "  "})

    def test_a_blocked_request_is_not_submitted_a_warned_one_goes_to_review_a_clear_one_is_cleared(self):
        blocked = steward.request_material(self.o, {"description": "Ball bearing 6205 2RS", "manufacturer": "SKF", "mpn": "6205-2RSH"}, "Priya Raman")
        self.assertEqual((blocked["submitted"], blocked["decision"], blocked["use_instead"]), (False, "block", "BRG-6205"))
        warned = steward.request_material(self.o, {"description": "SEAL MECH JC T21 1.75 PUMP"}, "Priya Raman")
        self.assertEqual((warned["submitted"], warned["state"]), (True, "steward_review"))
        clear = steward.request_material(self.o, {"description": "Hydraulic hose 1/2in 3000psi", "manufacturer": "Gates", "mpn": "G2-8"}, "Priya Raman")
        self.assertEqual((clear["submitted"], clear["state"]), (True, "cleared"))
        rows = {r["request"]: r for r in steward.workbench(self.o)["requests"]}
        self.assertEqual(set(rows), {warned["request"], clear["request"]})
        self.assertEqual((rows[warned["request"]]["requester"], rows[warned["request"]]["state"]), ("Priya Raman", "steward_review"))


class TestController(PersonaLab):
    """Three real postings on the mocks: an STO (Pasadena to Geismar), a 311 inside Pasadena, and a 309 merge; plus an STO executed in November."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.ids = {}
        for when, item, type_, who in ((NOW - dt.timedelta(days=12), "COUP-GRID-1060", "transfer", "Luis Ortega"), (NOW, "SEAL-3300", "transfer", "Marcus Bell"),
                                       (NOW, "BRG-6205", "transfer", "Luis Ortega"), (NOW, "BRG-6310-SKF", "duplicate_item", "Tom Brennan")):
            clock.freeze(when)
            p = cls.find(item, type_)
            cls.o.approve(p["id"], who, "approved", execute=True, dry_run=False)
            cls.ids[item] = p["id"]
        clock.freeze(NOW)

    def setUp(self):
        self.v = controller.view(self.o, "Elaine Cho")
        self.moves = {m["item"]: m for m in self.v["moves"]}

    def test_month_to_date_lists_the_moves_executed_this_month(self):
        self.assertEqual(self.v["person"]["name"], "Elaine Cho")
        self.assertEqual((self.v["period"]["key"], self.v["period"]["from"], self.v["period"]["to"]), ("mtd", "2026-12-01", "2026-12-02"))
        self.assertEqual(self.v["period"]["label"], "December 2026, month to date")
        self.assertEqual(set(self.moves), {"SEAL-3300", "BRG-6205", "BRG-6310-SKF"})  # the November STO is outside the month
        last30 = controller.view(self.o, "Elaine Cho", "last30")
        self.assertIn("COUP-GRID-1060", {m["item"] for m in last30["moves"]})

    def test_valuation_per_move_is_quantity_times_price_with_the_price_difference(self):
        m = self.moves["SEAL-3300"]
        v = m["valuation"]
        self.assertEqual((m["qty"], v["unit_price_from"]), (4, 640.0))
        self.assertAlmostEqual(v["value_out"], round(4 * v["unit_price_from"], 2), places=2)
        self.assertAlmostEqual(v["value_in"], round(4 * v["unit_price_to"], 2), places=2)
        self.assertAlmostEqual(v["price_difference"], round(v["value_in"] - v["value_out"], 2), places=2)
        self.assertTrue(v["source"])
        self.assertEqual((m["from_place"], m["to_place"]), ("Pasadena Works / Main Stores", "Geismar Works / Main Stores"))

    def test_each_move_links_to_its_sap_material_documents(self):
        sto = self.moves["SEAL-3300"]
        types = {d["type"]: d["number"] for d in sto["sap_docs"]}
        self.assertEqual(set(types), {"PurchaseOrder UB", "OutboundDelivery", "MaterialDocument 641", "MaterialDocument 101"})
        self.assertTrue(all(d["system"] == "SAP" for d in sto["sap_docs"]))
        self.assertEqual([d["type"] for d in self.moves["BRG-6205"]["sap_docs"]], ["MaterialDocument 311"])
        self.assertTrue(sto["maximo_docs"][0]["number"].startswith("T"))
        merge = self.moves["BRG-6310-SKF"]
        self.assertEqual({d["type"] for d in merge["sap_docs"]}, {"MaterialDocument 309"})
        self.assertEqual(sto["links"], {"proposal": f"#/proposal/{self.ids['SEAL-3300']}", "audit": f"#/audit/{self.ids['SEAL-3300']}"})
        self.assertEqual(sto["executed_by"], "Marcus Bell")

    def test_value_released_and_avoided_count_only_reconciled_outcomes_in_the_period(self):
        k = self.v["kpis"]
        merge_value = self.o.get(self.ids["BRG-6310-SKF"])["merge_valuation"]["value_consolidated"]
        self.assertEqual(k["released"]["value"], merge_value)  # consolidated duplicate stock
        self.assertEqual(k["released"]["count"], 1)
        seal, brg = self.o.get(self.ids["SEAL-3300"]), self.o.get(self.ids["BRG-6205"])
        self.assertEqual(k["avoided"]["value"], round(seal["value"] + brg["value"], 2))  # critical stockout prevented + purchase avoided
        self.assertEqual(k["avoided"]["count"], 2)
        self.assertEqual(k["moves"], 3)
        wide = controller.view(self.o, "Elaine Cho", "last30")["kpis"]
        self.assertGreater(wide["avoided"]["value"], k["avoided"]["value"])

    def test_categories_follow_the_value_record(self):
        cats = {c["key"]: c for c in self.v["categories"]}
        self.assertEqual(cats["critical_stockouts_prevented"]["executed"]["count"], 1)
        self.assertEqual(cats["purchases_avoided"]["executed"]["count"], 1)
        self.assertEqual(cats["duplicate_value_consolidated"]["executed"]["count"], 1)
        self.assertEqual(self.moves["SEAL-3300"]["category"], "critical_stockouts_prevented")
        self.assertTrue(all(m["counted"] for m in self.v["moves"]))

    def test_merge_valuation_reports_value_moved_onto_the_survivor(self):
        v = self.moves["BRG-6310-SKF"]["valuation"]
        self.assertAlmostEqual(v["price_difference"], round(v["value_in"] - v["value_out"], 2), places=2)
        self.assertGreater(v["value_out"], 0)

    def test_only_the_controller_role_and_known_periods(self):
        with self.assertRaises(AgentError):
            controller.view(self.o, "Dana Whitfield")
        with self.assertRaises(AgentError):
            controller.view(self.o, "Elaine Cho", "next-century")


class TestRoutesRead(PersonaLab):
    serve_console = True

    def json(self, path, **params):
        r = self.get(path, **params)
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def test_directory_lists_the_five_people_with_a_workspace(self):
        people = {p["name"]: p for p in self.json("/api/personas")["personas"]}
        self.assertEqual(list(people), ["Dana Whitfield", "Luis Ortega", "Marcus Bell", "Elaine Cho", "Tom Brennan"])
        self.assertEqual((people["Marcus Bell"]["role"], people["Marcus Bell"]["place"]), ("maintenance_manager", "Pasadena Works"))

    def test_planner_defaults_to_dana_and_takes_a_window(self):
        d = self.json("/api/personas/planner")
        self.assertEqual((d["person"]["name"], d["summary"]["red"], d["summary"]["work_orders"]), ("Dana Whitfield", 1, 5))
        self.assertGreater(len(self.json("/api/personas/planner", days=30)["work_orders"]), 5)
        self.assertEqual(self.get("/api/personas/planner", days="x").status_code, 400)

    def test_approver_queue_headline(self):
        d = self.json("/api/personas/approver")
        self.assertEqual(d["summary"]["headline"], "5 approvals waiting, 4 critical")
        self.assertEqual(self.json("/api/personas/approver", person="mbell")["person"]["id"], "mbell")

    def test_storeroom_steward_and_controller_read_routes(self):
        self.assertEqual(self.json("/api/personas/storeroom")["person"]["name"], "Luis Ortega")
        wb = self.json("/api/personas/steward")
        cid = next(c["id"] for c in wb["clusters"] if c["survivor"] == "BRG-6205")
        d = self.json(f"/api/personas/steward/cluster/{cid}", survivor="BRG-6205-FAG")
        self.assertEqual((d["survivor"], d["plan"]["retire"]), ("BRG-6205-FAG", ["BRG-6205-B"]))
        self.assertEqual(self.json("/api/personas/controller", period="last30")["period"]["key"], "last30")

    def test_errors_are_json_400_and_unknown_routes_404(self):
        for path in ("/api/personas/storeroom?person=Dana%20Whitfield", "/api/personas/controller?period=never", "/api/personas/steward/cluster/C-00000000"):
            r = self.get(path)
            self.assertEqual(r.status_code, 400, path)
            self.assertIn("error", r.json())
        self.assertEqual(self.get("/api/personas/nothing").status_code, 404)


class TestRoutesActions(PersonaLab):
    serve_console = True
    fresh = True

    def test_approver_decides_by_post_and_the_queue_shrinks(self):
        pid = self.proposal("SEAL-3300")["id"]
        r = self.post(f"/api/personas/approver/{pid}/decide", {"person": "Marcus Bell", "decision": "approve_with_comment", "comment": "Ship today"})
        self.assertEqual(r.status_code, 200, r.text)
        body = r.json()
        self.assertEqual((body["status"], body["next_step"], body["queue"]["summary"]["waiting"]), ("approved", "Luis Ortega ships it from Pasadena Works.", 4))
        bad = self.post(f"/api/personas/approver/{pid}/decide", {"person": "Marcus Bell", "decision": "reject", "comment": ""})
        self.assertEqual(bad.status_code, 400)  # already decided, no longer in the queue
        vfd = self.proposal("VFD-ACS580-15")["id"]
        self.assertEqual(self.post(f"/api/personas/approver/{vfd}/decide", {"decision": "reject"}).status_code, 400)  # a rejection needs a reason
        self.assertEqual(self.post(f"/api/personas/approver/{vfd}/decide", {"decision": "reject", "comment": "Use the crib spare"}).json()["status"], "rejected")

    def test_storeroom_confirms_by_post_once(self):
        pid = self.proposal("SEAL-3300")["id"]
        self.o.approve(pid, "Marcus Bell", "ok")
        r = self.post(f"/api/personas/storeroom/{pid}/confirm", {"person": "Luis Ortega"})
        self.assertEqual(r.status_code, 200, r.text)
        line = next(l for l in r.json()["workspace"]["pick_list"] if l["proposal"] == pid)
        self.assertTrue(line["delivery"] and line["documents"])
        again = self.post(f"/api/personas/storeroom/{pid}/confirm", {})
        self.assertEqual(again.status_code, 400)
        self.assertIn("read-only", again.json()["error"])
        doc = self.get(line["documents"][0]["url"])
        self.assertEqual(doc.status_code, 200)  # the existing delivery note, served by the existing route

    def test_steward_check_merge_and_request_by_post(self):
        chk = self.post("/api/personas/steward/check", {"description": "Ball bearing 6205 2RS", "manufacturer": "SKF", "mpn": "6205-2RSH"}).json()
        self.assertEqual((chk["decision"], chk["use_instead"]), ("block", "BRG-6205"))
        self.assertEqual(self.post("/api/personas/steward/check", {"description": ""}).status_code, 400)
        cid = next(c["id"] for c in self.get("/api/personas/steward").json()["clusters"] if c["survivor"] == "BRG-6205")
        m = self.post("/api/personas/steward/merge", {"cluster": cid, "survivor": "BRG-6205-FAG", "person": "Tom Brennan", "note": "FAG is what Geismar buys"})
        self.assertEqual(m.status_code, 200, m.text)
        self.assertEqual((m.json()["survivor"], m.json()["status"], m.json()["approver"]), ("BRG-6205-FAG", "proposed", "Tom Brennan"))
        self.assertEqual(self.o.get(m.json()["proposal"])["merge"]["survivor"], "BRG-6205-FAG")
        req = self.post("/api/personas/steward/request", {"description": "SEAL MECH JC T21 1.75 PUMP"}).json()
        self.assertEqual((req["submitted"], req["state"]), (True, "steward_review"))
        blocked = self.post("/api/personas/steward/request", {"description": "Ball bearing 6205 2RS", "manufacturer": "SKF", "mpn": "6205-2RSH", "person": "Priya Raman"}).json()
        self.assertFalse(blocked["submitted"])

    def test_malformed_body_and_unknown_post_route(self):
        r = self.http.post(self.base + "/api/personas/steward/check", data="not json", timeout=30)
        self.assertEqual(r.status_code, 400)
        self.assertEqual(self.post("/api/personas/nothing", {}).status_code, 404)


class TestRouteInputHardening(PersonaLab):
    """Bad input is a 400 with {"error": ...}, never a 500, and nothing malformed reaches the audit log."""
    serve_console = True

    POSTS = ("/api/personas/approver/P-X/decide", "/api/personas/storeroom/P-X/confirm", "/api/personas/steward/merge", "/api/personas/steward/check", "/api/personas/steward/request")

    def raw(self, path, data):
        return self.http.post(self.base + path, data=data, headers={"Content-Type": "application/json"}, timeout=30)

    def assert400(self, r, where=""):
        self.assertEqual(r.status_code, 400, f"{where}: {r.status_code} {r.text[:200]}")
        self.assertIn("error", r.json())

    def test_a_body_that_is_not_a_json_object_is_a_400_on_every_post_route(self):
        for path in self.POSTS:
            for body in ("[1]", '"str"', "5", "null", "true"):
                self.assert400(self.raw(path, body), f"{path} {body}")

    def test_non_string_fields_are_a_400(self):
        pid = self.proposal("SEAL-3300")["id"]
        cid = next(c["id"] for c in self.get("/api/personas/steward").json()["clusters"] if c["survivor"] == "BRG-6205")
        cases = [(f"/api/personas/approver/{pid}/decide", {"decision": "approve", "comment": 5}), (f"/api/personas/approver/{pid}/decide", {"decision": "approve", "comment": ["x"]}),
                 (f"/api/personas/approver/{pid}/decide", {"decision": ["approve"]}), (f"/api/personas/approver/{pid}/decide", {"decision": "approve", "person": 7}),
                 ("/api/personas/steward/merge", {"cluster": cid, "survivor": 5}), ("/api/personas/steward/merge", {"cluster": cid, "survivor": ["BRG-6205"]}),
                 ("/api/personas/steward/merge", {"cluster": cid, "survivor": "BRG-6205", "note": {"a": 1}}), ("/api/personas/steward/merge", {"cluster": 5}),
                 ("/api/personas/steward/check", {"description": 5}), ("/api/personas/steward/check", {"description": "bearing", "manufacturer": {"a": 1}}),
                 ("/api/personas/steward/check", {"description": "bearing", "mpn": [1]}), ("/api/personas/steward/check", {}),
                 ("/api/personas/steward/request", {"description": "Hydraulic hose 1/2in 3000psi", "manufacturer": 9}), ("/api/personas/steward/request", {"description": ["x"]}),
                 ("/api/personas/steward/request", {"description": "Hydraulic hose 1/2in 3000psi", "person": 3}),
                 (f"/api/personas/storeroom/{pid}/confirm", {"person": ["Luis Ortega"]})]
        for path, body in cases:
            self.assert400(self.post(path, body), f"{path} {body}")
        self.assertEqual(self.o.audit.read(100000, event="material_request"), [])
        self.assertEqual(self.o.get(pid)["decisions"], [])

    def test_null_optional_fields_are_treated_as_absent(self):
        r = self.post("/api/personas/steward/check", {"description": "Hydraulic hose 1/2in 3000psi", "manufacturer": None, "mpn": None})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["decision"], "allow")

    def test_planner_days_are_clamped_to_1_to_90_and_must_be_integers(self):
        self.assertEqual(self.get("/api/personas/planner", days="0").json()["days"], 1)
        self.assertEqual(self.get("/api/personas/planner", days="-5").json()["days"], 1)
        self.assertEqual(self.get("/api/personas/planner", days="1000").json()["days"], 90)
        self.assertEqual(self.get("/api/personas/planner", days="30").json()["days"], 30)
        for bad in ("2.5", "x", "1e2", "0x10"):
            self.assert400(self.get("/api/personas/planner", days=bad), bad)


class TestDecisionsAreSerialized(PersonaLab):
    """The precondition and the orchestrator call run under one lock, so two clicks at once cannot both pass the check."""
    fresh = True

    def race(self, fn, n=6):
        out, errs = [], []

        def run():
            try:
                out.append(fn())
            except AgentError as e:
                errs.append(str(e))
        threads = [threading.Thread(target=run) for _ in range(n)]
        for t in threads:
            t.start()
        for t in threads:
            t.join(30)
        return out, errs

    def slow(self, name):
        real = getattr(self.o, name)

        def wrapper(*a, **kw):
            time.sleep(0.05)  # widens the window between the precondition check and the write
            return real(*a, **kw)
        return mock.patch.object(self.o, name, wrapper)

    def test_two_managers_approving_at_once_record_one_decision(self):
        pid = self.proposal("SEAL-3300")["id"]
        with self.slow("approve"):
            out, errs = self.race(lambda: approver.decide(self.o, pid, "Marcus Bell", "approve", ""))
        self.assertEqual((len(out), len(errs)), (1, 5))
        self.assertEqual(len(self.o.get(pid)["decisions"]), 1)

    def test_two_confirmations_at_once_post_once(self):
        pid = self.proposal("BRG-6205")["id"]
        self.o.approve(pid, "Luis Ortega", "ok")
        with self.slow("execute"):
            out, errs = self.race(lambda: storeroom.confirm(self.o, pid, "Luis Ortega"), 4)
        self.assertEqual((len(out), len(errs)), (1, 3))
        self.assertEqual(self.o.get(pid)["execution"]["attempt"], 1)
        self.assertEqual(len([r for r in self.o.audit.read(1000, pid, "execution_started")]), 1)


if __name__ == "__main__":
    unittest.main()
