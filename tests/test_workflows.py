"""Workflow builder and simulator: declarative workflow model, validator, layout, read-only simulator, replay and the /workflows console routes.
Mock systems only, in-process on ephemeral ports; nothing here contacts a real SAP or Maximo.

Run:  python -I -m pytest tests/test_workflows.py -q
"""
import copy
import hashlib
import json
import importlib.util
import os
import shutil
import sys
import threading
import unittest

TESTS = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(TESTS)
sys.path.insert(0, LAB)

import tempfile

from agent.workflows import catalog, layout, model, validator  # noqa: E402

ROLES = {"maintenance_planner", "storeroom_lead", "maintenance_manager", "master_data_steward", "buyer", "plant_controller", "reliability_engineer"}


def node(nid, ntype, **kw):
    return {"id": nid, "type": ntype, "label": kw.pop("label", nid), **kw}


def edge(a, b, cond="always"):
    return {"from": a, "to": b, "condition": cond}


def minimal():
    """trigger -> detect -> approval -> SAP 311 -> reconcile, with the 311 compensation wired from the failure edge."""
    return {
        "id": "mini", "name": "Mini", "description": "test", "applies_to": {"types": ["transfer"]},
        "nodes": [node("t", "trigger", kind="manual"), node("d", "detect", rule="shortage_net_of_reservations"),
                  node("ap", "approval", role="maintenance_manager", sla_hours=8),
                  node("a", "action", action="sap_311"), node("r", "reconcile", systems=["SAP"]),
                  node("c", "compensation", compensates="a", mode="automatic"), node("n", "notify", mode="draft", to_role="buyer", template="execution_failed")],
        "edges": [edge("t", "d"), edge("d", "ap", "match"), edge("ap", "a", "approved"), edge("a", "r", "success"), edge("a", "c", "failure"),
                  edge("r", "n", "match"), edge("r", "c", "mismatch"), edge("c", "n")],
    }


def codes(result, level="errors"):
    return sorted((e["code"], e.get("node")) for e in result[level])


class ValidatorTests(unittest.TestCase):
    def check(self, wf):
        return validator.validate(wf, roles=ROLES)

    def test_minimal_workflow_is_valid(self):
        r = self.check(minimal())
        self.assertTrue(r["valid"], r["errors"])
        self.assertEqual(r["errors"], [])

    def test_action_without_compensation_node_is_an_error_naming_the_action(self):
        wf = minimal()
        wf["nodes"] = [n for n in wf["nodes"] if n["id"] != "c"]
        wf["edges"] = [e for e in wf["edges"] if "c" not in (e["from"], e["to"])]
        r = self.check(wf)
        self.assertFalse(r["valid"])
        self.assertIn(("action_without_compensation", "a"), codes(r))

    def test_compensation_must_be_reachable_from_a_failure_or_mismatch_edge(self):
        wf = minimal()
        wf["edges"] = [e for e in wf["edges"] if e["condition"] not in ("failure", "mismatch")]
        r = self.check(wf)
        self.assertIn(("compensation_not_wired", "c"), codes(r))

    def test_action_needs_a_failure_edge(self):
        wf = minimal()
        wf["edges"] = [e for e in wf["edges"] if not (e["from"] == "a" and e["condition"] == "failure")]
        r = self.check(wf)
        self.assertIn(("action_without_failure_edge", "a"), codes(r))

    def test_write_reachable_without_approval_or_policy_gate_is_an_error(self):
        wf = minimal()
        wf["edges"] = [e for e in wf["edges"] if e["to"] != "ap" and e["from"] != "ap"] + [edge("d", "a", "match")]
        r = self.check(wf)
        self.assertIn(("write_before_approval", "a"), codes(r))

    def test_policy_gate_is_an_accepted_guard_for_a_write(self):
        wf = minimal()
        wf["nodes"].append(node("g", "gate", kind="auto_approve"))
        wf["edges"] = [e for e in wf["edges"] if e["to"] != "ap" and e["from"] != "ap"] + [edge("d", "g", "match"), edge("g", "a", "pass")]
        r = self.check(wf)
        self.assertTrue(r["valid"], r["errors"])

    def test_routing_gate_is_not_a_guard(self):
        wf = minimal()
        wf["nodes"].append(node("g", "gate", kind="scope", scope="intra_plant"))
        wf["edges"] = [e for e in wf["edges"] if e["to"] != "ap" and e["from"] != "ap"] + [edge("d", "g", "match"), edge("g", "a", "pass")]
        self.assertIn(("write_before_approval", "a"), codes(self.check(wf)))

    def test_value_gate_alone_authorises_with_a_warning_that_names_the_gate(self):
        wf = minimal()
        wf["nodes"].append(node("g", "gate", kind="value_threshold"))
        wf["edges"] = [e for e in wf["edges"] if e["to"] != "ap" and e["from"] != "ap"] + [edge("d", "g", "match"), edge("g", "a", "pass")]
        r = self.check(wf)
        self.assertTrue(r["valid"], r["errors"])
        self.assertIn(("write_without_human_or_auto_approve", "a"), codes(r, "warnings"))

    def test_cycle_without_exit_is_an_error_listing_its_nodes(self):
        wf = minimal()
        wf["nodes"] += [node("x", "gate", kind="flag", flag="DRIFT"), node("y", "gate", kind="flag", flag="DRIFT")]
        wf["edges"] += [edge("d", "x", "no_match"), edge("x", "y", "pass"), edge("y", "x", "pass")]
        r = self.check(wf)
        err = [e for e in r["errors"] if e["code"] == "cycle_without_exit"]
        self.assertEqual(len(err), 1)
        self.assertEqual(sorted(err[0]["nodes"]), ["x", "y"])

    def test_cycle_with_an_exit_is_allowed(self):
        wf = minimal()
        wf["nodes"] += [node("x", "gate", kind="flag", flag="DRIFT"), node("y", "gate", kind="flag", flag="DRIFT")]
        wf["edges"] += [edge("d", "x", "no_match"), edge("x", "y", "pass"), edge("y", "x", "pass"), edge("y", "n", "fail")]
        self.assertFalse([e for e in self.check(wf)["errors"] if e["code"] == "cycle_without_exit"])

    def test_structural_errors_name_the_node(self):
        wf = minimal()
        wf["nodes"].append(node("a", "gate", kind="flag", flag="X"))       # duplicate id
        wf["nodes"].append(node("z", "teleporter"))                        # unknown type
        wf["edges"].append(edge("d", "ghost", "match"))                    # unknown target
        wf["edges"].append(edge("ap", "n", "maybe"))                       # condition not valid for an approval
        r = self.check(wf)
        found = codes(r)
        self.assertIn(("duplicate_node_id", "a"), found)
        self.assertIn(("unknown_node_type", "z"), found)
        self.assertIn(("edge_unknown_node", "d"), found)
        self.assertIn(("invalid_edge_condition", "ap"), found)

    def test_node_parameters_are_checked(self):
        wf = minimal()
        wf["nodes"][2].update(role="chief_wizard", sla_hours=0)
        wf["nodes"][3]["action"] = "sap_999"
        wf["nodes"][6]["mode"] = "send"
        found = codes(self.check(wf))
        self.assertIn(("unknown_role", "ap"), found)
        self.assertIn(("invalid_sla_hours", "ap"), found)
        self.assertIn(("unknown_action", "a"), found)
        self.assertIn(("notify_must_be_draft", "n"), found)

    def test_workflow_needs_a_trigger_and_has_no_trigger_with_incoming_edges(self):
        wf = minimal()
        wf["nodes"] = wf["nodes"][1:]
        wf["edges"] = [e for e in wf["edges"] if e["from"] != "t"]
        self.assertIn("no_trigger", [e["code"] for e in self.check(wf)["errors"]])

    def test_unreachable_node_is_a_warning(self):
        wf = minimal()
        wf["nodes"].append(node("island", "notify", mode="draft", to_role="buyer", template="execution_failed"))
        self.assertIn(("unreachable_node", "island"), codes(self.check(wf), "warnings"))

    def test_compensation_must_point_at_an_action(self):
        wf = minimal()
        wf["nodes"][5]["compensates"] = "r"
        self.assertIn(("compensation_target_not_action", "c"), codes(self.check(wf)))


def two_actions():
    """ap -> a1 -> a2 -> reconcile, unwinding in reverse: a2 fails -> c2 -> c1, a1 fails -> c1, mismatch -> c2 -> c1."""
    return {
        "id": "two", "name": "Two", "description": "t", "applies_to": {"types": ["transfer"]},
        "nodes": [node("t", "trigger", kind="manual"), node("d", "detect", rule="shortage_net_of_reservations"), node("ap", "approval", role="maintenance_manager", sla_hours=8),
                  node("a1", "action", action="sap_311"), node("a2", "action", action="maximo_transfer"), node("r", "reconcile", systems=["SAP", "MAXIMO"]),
                  node("c1", "compensation", compensates="a1", mode="automatic"), node("c2", "compensation", compensates="a2", mode="automatic"),
                  node("n", "notify", mode="draft", to_role="buyer", template="execution_failed")],
        "edges": [edge("t", "d"), edge("d", "ap", "match"), edge("ap", "a1", "approved"), edge("a1", "a2", "success"), edge("a1", "c1", "failure"), edge("a2", "r", "success"),
                  edge("a2", "c2", "failure"), edge("r", "n", "match"), edge("r", "c2", "mismatch"), edge("c2", "c1"), edge("c1", "n")],
    }


class GuardPolarityTests(unittest.TestCase):
    def check(self, wf):
        return validator.validate(wf, roles=ROLES)

    def test_a_write_after_a_rejection_is_an_error(self):
        wf = minimal()
        wf["edges"].append(edge("ap", "a", "rejected"))
        self.assertIn(("write_before_approval", "a"), codes(self.check(wf)))

    def test_a_write_on_the_fail_edge_of_a_policy_gate_is_an_error(self):
        wf = minimal()
        wf["nodes"].append(node("g", "gate", kind="auto_approve"))
        wf["edges"] = [e for e in wf["edges"] if e["to"] != "ap" and e["from"] != "ap"] + [edge("d", "g", "match"), edge("g", "a", "pass"), edge("g", "a", "fail")]
        self.assertIn(("write_before_approval", "a"), codes(self.check(wf)))

    def test_a_pass_edge_to_the_write_and_a_fail_edge_to_an_approval_stays_valid(self):
        wf = minimal()
        wf["nodes"].append(node("g", "gate", kind="auto_approve"))
        wf["edges"] = [e for e in wf["edges"] if e["to"] != "ap" and e["from"] != "ap"] + [edge("d", "g", "match"), edge("g", "a", "pass"), edge("g", "ap", "fail"), edge("ap", "a", "approved")]
        self.assertTrue(self.check(wf)["valid"])


class UnwindCoverageTests(unittest.TestCase):
    def check(self, wf):
        return validator.validate(wf, roles=ROLES)

    def test_a_workflow_that_unwinds_in_reverse_is_valid(self):
        r = self.check(two_actions())
        self.assertTrue(r["valid"], r["errors"])

    def test_a_failure_that_skips_an_earlier_completed_write_is_an_error_naming_it(self):
        wf = two_actions()
        wf["edges"] = [e for e in wf["edges"] if not (e["from"] == "c2" and e["to"] == "c1")]
        r = self.check(wf)
        err = [e for e in r["errors"] if e["code"] == "unwind_incomplete"]
        self.assertIn("a2", [e["node"] for e in err])
        self.assertIn("a1", next(e for e in err if e["node"] == "a2")["missing"])

    def test_a_reconcile_mismatch_must_also_unwind_every_completed_write(self):
        wf = two_actions()
        wf["edges"] = [e for e in wf["edges"] if not (e["from"] == "r" and e["condition"] == "mismatch")] + [edge("r", "c1", "mismatch")]
        err = next(e for e in self.check(wf)["errors"] if e["code"] == "unwind_incomplete")
        self.assertEqual((err["node"], err["missing"]), ("r", ["a2"]))
        wf["edges"] = [e for e in wf["edges"] if not (e["from"] == "r" and e["condition"] == "mismatch")] + [edge("r", "n", "mismatch")]
        self.assertIn(("unwind_incomplete", "r"), codes(self.check(wf)))

    def test_a_reconcile_after_writes_with_no_mismatch_edge_is_an_error(self):
        wf = two_actions()
        wf["edges"] = [e for e in wf["edges"] if not (e["from"] == "r" and e["condition"] == "mismatch")]
        err = [e for e in self.check(wf)["errors"] if e["code"] == "unwind_incomplete" and e["node"] == "r"]
        self.assertEqual(len(err), 1)
        self.assertEqual(err[0]["missing"], ["a1", "a2"])

    def test_a_reconcile_before_any_write_needs_no_mismatch_edge(self):
        wf = two_actions()
        wf["nodes"].append(node("r0", "reconcile", systems=["SAP"]))
        wf["edges"] = [e for e in wf["edges"] if e["from"] != "ap"] + [edge("ap", "r0", "approved"), edge("r0", "a1", "match")]
        self.assertFalse([e for e in self.check(wf)["errors"] if e["node"] == "r0"])

    def test_a_compensation_reached_after_a_rejection_has_its_own_code(self):
        wf = minimal()
        wf["edges"].append(edge("ap", "c", "rejected"))
        found = codes(self.check(wf))
        self.assertIn(("compensation_without_write", "c"), found)
        self.assertNotIn(("write_before_approval", "c"), found)

    def test_a_failure_edge_that_goes_straight_to_a_notify_reverses_nothing(self):
        wf = minimal()
        wf["edges"] = [e for e in wf["edges"] if not (e["from"] == "a" and e["condition"] == "failure")] + [edge("a", "n", "failure")]
        self.assertIn(("unwind_incomplete", "a"), codes(self.check(wf)))


class ShapeTests(unittest.TestCase):
    def check(self, wf):
        return validator.validate(wf, roles=ROLES)

    def test_wrong_typed_fields_are_errors_not_exceptions(self):
        wf = minimal()
        wf["nodes"][2]["role"] = ["maintenance_manager"]
        wf["nodes"][3]["action"] = {"x": 1}
        wf["nodes"][1]["rule"] = ["a"]
        wf["nodes"][0]["kind"] = ["manual"]
        wf["nodes"][5]["compensates"] = ["a"]
        wf["edges"].append({"from": ["d"], "to": "a", "condition": "match"})
        wf["edges"].append({"from": "d", "to": {"z": 1}, "condition": ["match"]})
        r = self.check(wf)
        self.assertFalse(r["valid"])
        self.assertTrue(all(isinstance(e["code"], str) for e in r["errors"]))

    def test_node_ids_must_be_strings(self):
        wf = minimal()
        wf["nodes"].append({"id": ["x"], "type": "gate"})
        wf["nodes"].append("not a node")
        self.assertIn("malformed_node", [e["code"] for e in self.check(wf)["errors"]])

    def test_priority_and_applies_to_shapes(self):
        for field, value in (("priority", "high"), ("priority", True), ("priority", 1.5), ("applies_to", "transfer"), ("applies_to", {"types": "transfer"}),
                             ("applies_to", {"types": [1]}), ("applies_to", {"colours": ["red"]}), ("applies_to", ["transfer"])):
            wf = minimal()
            wf[field] = value
            r = self.check(wf)
            self.assertFalse(r["valid"], (field, value))
            self.assertIn("invalid_" + field, [e["code"] for e in r["errors"]], (field, value))

    def test_numeric_gate_and_detect_parameters_are_checked(self):
        wf = minimal()
        wf["nodes"].append(node("g", "gate", kind="value_threshold", threshold="lots"))
        wf["nodes"].append(node("g2", "gate", kind="criticality", levels="A"))
        wf["nodes"][1]["min_confidence"] = "high"
        found = codes(self.check(wf))
        self.assertIn(("invalid_parameter", "g"), found)
        self.assertIn(("invalid_parameter", "g2"), found)
        self.assertIn(("invalid_parameter", "d"), found)

    def test_notify_status_must_be_planned_or_implemented(self):
        wf = minimal()
        wf["nodes"][6]["status"] = "done"
        self.assertIn(("invalid_notify_status", "n"), codes(self.check(wf)))

    def test_non_dict_workflows_are_malformed(self):
        for wf in (None, [], "x", 5):
            self.assertFalse(self.check(wf)["valid"])


class LayoutTests(unittest.TestCase):
    def test_every_node_is_placed_and_forward_edges_point_down(self):
        wf = minimal()
        lay = layout.layout(wf)
        self.assertEqual(set(lay["nodes"]), {n["id"] for n in wf["nodes"]})
        for e in wf["edges"]:
            if e["condition"] in ("mismatch",):  # still forward in this graph
                pass
            a, b = lay["nodes"][e["from"]], lay["nodes"][e["to"]]
            self.assertLess(a["y"], b["y"], f"{e['from']} -> {e['to']} should flow down")

    def test_nodes_never_overlap(self):
        lay = layout.layout(minimal())
        boxes = list(lay["nodes"].values())
        for i, a in enumerate(boxes):
            for b in boxes[i + 1:]:
                apart = a["x"] + a["w"] <= b["x"] or b["x"] + b["w"] <= a["x"] or a["y"] + a["h"] <= b["y"] or b["y"] + b["h"] <= a["y"]
                self.assertTrue(apart, f"{a} overlaps {b}")

    def test_cycles_do_not_break_the_layout_and_every_edge_has_a_path(self):
        wf = minimal()
        wf["edges"].append(edge("n", "t"))
        lay = layout.layout(wf)
        self.assertEqual(len(lay["edges"]), len(wf["edges"]))
        for e in lay["edges"]:
            self.assertTrue(e["d"].startswith("M"))
        self.assertGreater(lay["width"], 0)
        self.assertGreater(lay["height"], 0)

    def test_layout_is_deterministic(self):
        self.assertEqual(layout.layout(minimal()), layout.layout(minimal()))


class StoreTests(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.mkdtemp(prefix="wf_store_")
        self.store = model.WorkflowStore(self.dir, roles=ROLES)

    def write(self, wf, name=None):
        with open(os.path.join(self.dir, (name or wf["id"]) + ".json"), "w", encoding="utf-8") as f:
            json.dump(wf, f)

    def test_loads_every_json_file_sorted_by_priority_then_id(self):
        a, b = minimal(), minimal()
        a["id"], b["id"] = "bravo", "alpha"
        a["priority"] = 1
        self.write(a)
        self.write(b)
        self.assertEqual([w["id"] for w in self.store.all()], ["bravo", "alpha"])

    def test_save_validates_and_refuses_an_invalid_workflow(self):
        bad = minimal()
        bad["edges"] = [e for e in bad["edges"] if e["to"] != "ap" and e["from"] != "ap"] + [edge("d", "a", "match")]
        with self.assertRaises(model.WorkflowError) as cm:
            self.store.save(bad)
        self.assertIn("write_before_approval", str(cm.exception))
        self.assertEqual(os.listdir(self.dir), [])

    def test_save_round_trips_a_valid_workflow(self):
        self.store.save(minimal())
        self.assertEqual(self.store.get("mini")["name"], "Mini")

    def test_ids_are_restricted_so_they_cannot_escape_the_folder(self):
        wf = minimal()
        wf["id"] = "../evil"
        with self.assertRaises(model.WorkflowError):
            self.store.save(wf)
        with self.assertRaises(model.WorkflowError):
            self.store.get(r"..\evil")

    def test_unknown_workflow_raises(self):
        with self.assertRaises(model.WorkflowError):
            self.store.get("nope")

    def test_a_bad_file_on_disk_is_skipped_with_a_problem_not_fatal(self):
        self.write(minimal())
        with open(os.path.join(self.dir, "broken.json"), "w") as f:
            f.write("{not json")
        with open(os.path.join(self.dir, "listy.json"), "w") as f:
            f.write("[1, 2]")
        bad = minimal()
        bad["id"], bad["priority"] = "badprio", "high"
        self.write(bad)
        mismatch = minimal()
        mismatch["id"] = "other_name"
        self.write(mismatch, "wrong_file")
        flows = self.store.all()
        self.assertEqual([w["id"] for w in flows], ["mini"])
        self.assertEqual(sorted(p["file"] for p in self.store.problems), ["badprio.json", "broken.json", "listy.json", "wrong_file.json"])
        self.assertTrue(all(p["error"] for p in self.store.problems))

    def test_ids_use_fullmatch_and_refuse_windows_device_names(self):
        for bad in ("mini\n", "con", "nul", "prn", "aux", "com1", "com9", "lpt1", "lpt9", "Con", "mini.json"):
            wf = minimal()
            wf["id"] = bad
            with self.assertRaises(model.WorkflowError, msg=bad):
                self.store.save(wf)
        self.assertEqual(os.listdir(self.dir), [])

    def test_a_failed_write_leaves_no_temp_file_and_never_uses_a_fixed_temp_name(self):
        stale = os.path.join(self.dir, "mini.json.tmp")
        with open(stale, "w") as f:
            f.write("stale")
        real = os.replace
        os.replace = lambda *a: (_ for _ in ()).throw(OSError("disk full"))
        try:
            with self.assertRaises(OSError):
                self.store.save(minimal())
        finally:
            os.replace = real
        self.assertEqual(sorted(os.listdir(self.dir)), ["mini.json.tmp"])
        self.assertEqual(open(stale).read(), "stale")
        self.store.save(minimal())
        self.assertEqual(self.store.get("mini")["id"], "mini")

    def test_selector_matches_type_scope_and_flags(self):
        sel = {"types": ["transfer"], "scopes": ["intra_plant"], "flags_none": ["EXCESS_OBSOLETE"]}
        self.assertTrue(model.matches(sel, {"type": "transfer", "scope": "intra_plant", "flags": []}))
        self.assertFalse(model.matches(sel, {"type": "transfer", "scope": "cross_plant", "flags": []}))
        self.assertFalse(model.matches(sel, {"type": "transfer", "scope": "intra_plant", "flags": ["EXCESS_OBSOLETE"]}))
        self.assertFalse(model.matches(sel, {"type": "requisition", "scope": None, "flags": []}))
        self.assertTrue(model.matches({"types": ["transfer"], "flags_any": ["EXCESS_OBSOLETE"]}, {"type": "transfer", "scope": "x", "flags": ["EXCESS_OBSOLETE"]}))

    def test_route_picks_the_first_matching_workflow(self):
        a, b = minimal(), minimal()
        a["id"], a["applies_to"] = "special", {"types": ["transfer"], "flags_any": ["CRITICAL_ITEM"]}
        b["id"] = "general"
        flow = model.route([a, b], {"type": "transfer", "scope": "intra_plant", "flags": ["CRITICAL_ITEM"]})
        self.assertEqual(flow["id"], "special")
        self.assertEqual(model.route([a, b], {"type": "transfer", "scope": "intra_plant", "flags": []})["id"], "general")
        self.assertIsNone(model.route([a, b], {"type": "eo_review", "scope": None, "flags": []}))


class ShippedWorkflowTests(unittest.TestCase):
    """The six workflows in config/workflows describe what the agent really does (README, Execution detail)."""
    IDS = ["intra_plant_transfer", "cross_plant_sto", "buy_not_move_requisition", "duplicate_merge", "eo_redeploy", "drift_block", "rebook_311"]

    @classmethod
    def setUpClass(cls):
        from agent.profile import Profile
        cls.roles = {p["role"] for p in Profile().people}
        cls.store = model.WorkflowStore(roles=cls.roles)
        cls.flows = {w["id"]: w for w in cls.store.all()}

    def test_the_six_workflows_ship(self):
        self.assertEqual(sorted(self.flows), sorted(self.IDS))

    def test_each_one_validates_with_no_errors_and_no_warnings(self):
        for wid, wf in self.flows.items():
            r = validator.validate(wf, self.roles)
            self.assertEqual((r["errors"], r["warnings"]), ([], []), wid)

    def actions(self, wid):
        return [n["action"] for n in self.flows[wid]["nodes"] if n["type"] == "action"]

    def test_workflows_use_the_real_actions(self):
        self.assertEqual(self.actions("intra_plant_transfer"), ["sap_311", "maximo_transfer"])
        self.assertEqual(self.actions("cross_plant_sto"), ["sap_sto", "maximo_transfer"])
        self.assertEqual(self.actions("buy_not_move_requisition"), ["sap_pr"])
        self.assertEqual(self.actions("duplicate_merge"), ["sap_309", "maximo_adjust", "maximo_item_status"])
        self.assertEqual(sorted(self.actions("eo_redeploy")), ["maximo_transfer", "sap_311", "sap_sto"])
        self.assertEqual(self.actions("drift_block"), [])
        self.assertEqual(self.actions("rebook_311"), ["sap_311"])

    def test_notify_nodes_say_whether_the_agent_really_drafts_them(self):
        """Only the post-transfer mails exist in agent/fulfilment.py; every other draft is planned and says so in its node metadata."""
        seen = set()
        for wf in self.flows.values():
            for n in wf["nodes"]:
                if n["type"] == "notify":
                    self.assertEqual(n.get("status"), catalog.NOTIFY_STATUS[n["template"]], f"{wf['id']}.{n['id']}")
                    seen.add(n["status"])
        self.assertEqual(seen, {"implemented", "planned"})
        self.assertEqual(catalog.NOTIFY_STATUS["transfer_completed"], "implemented")

    def test_every_node_type_is_used_somewhere(self):
        used = {n["type"] for w in self.flows.values() for n in w["nodes"]}
        self.assertEqual(used, set(catalog.NODE_TYPES))

    def test_all_three_trigger_kinds_are_used(self):
        kinds = {n["kind"] for w in self.flows.values() for n in w["nodes"] if n["type"] == "trigger"}
        self.assertEqual(kinds, set(catalog.TRIGGER_KINDS))

    def test_approval_roles_come_from_the_customer_profile(self):
        roles = {n["role"] for w in self.flows.values() for n in w["nodes"] if n["type"] == "approval"}
        self.assertTrue(roles <= self.roles)
        self.assertTrue({"maintenance_manager", "storeroom_lead", "buyer", "master_data_steward"} <= roles)

    def test_selectors_never_overlap(self):
        samples = [{"type": t, "scope": s, "flags": f} for t in ("transfer", "requisition", "duplicate_item", "eo_review", "reconciliation_drift", "rebook")
                   for s in ("intra_plant", "cross_plant", None) for f in ([], ["EXCESS_OBSOLETE"], ["DRIFT"], ["NO_SURPLUS_IN_NETWORK"])]
        for p in samples:
            hits = [w["id"] for w in self.flows.values() if model.matches(w.get("applies_to"), p)]
            self.assertLessEqual(len(hits), 1, f"{p} matches {hits}")

    def test_every_workflow_lays_out(self):
        for wid, wf in self.flows.items():
            lay = layout.layout(wf)
            self.assertEqual(len(lay["nodes"]), len(wf["nodes"]), wid)


# ------------------------------------------------------------------------------------------------------------------------------ simulator
def proposal(**kw):
    """A stored proposal, trimmed to the fields the simulator reads (same shape as agent/analysis.py produces)."""
    base = {"id": "P-TEST0001", "type": "transfer", "scope": "intra_plant", "actionable": True, "status": "proposed", "item": "BRG-6205", "description": "Bearing 6205-2RS",
            "criticality": "C", "uom": "EA", "qty": 2, "unit_cost": 60.0, "value": 120.0, "flags": [],
            "from": {"site": "BEDFORD", "storeroom": "BDF-MAIN", "plant": "1710", "sloc": "0001"},
            "to": {"site": "BEDFORD", "storeroom": "BDF-CRIB", "plant": "1710", "sloc": "0002"},
            "risk": {"score": 3.3, "level": "low", "days_to_due": 3, "wonum": "WO-1001"},
            "evidence": {"to": {"curbal": 1, "reserved": 0, "available": 1, "in_transit": 0, "sstock": 3, "minlevel": 4, "maxlevel": 10, "sap_qty": 1, "storeroom": "BDF-CRIB", "site": "BEDFORD"},
                         "from": {"curbal": 9, "reserved": 0, "available": 9, "in_transit": 0, "sstock": 2, "minlevel": 3, "maxlevel": 12, "sap_qty": 9, "storeroom": "BDF-MAIN", "site": "BEDFORD"},
                         "trigger": "below_safety_stock", "duplicate": None, "eo": None, "drift": None},
            "merge": None, "decisions": [], "execution": {"status": "none", "steps": []}}
    base.update(kw)
    return base


def cross(**kw):
    return proposal(scope="cross_plant", to={"site": "NASHUA", "storeroom": "NSH-MAIN", "plant": "1720", "sloc": "0001"}, **kw)


def requisition_p(**kw):
    return proposal(type="requisition", scope=None, **{"from": None, "flags": ["NO_SURPLUS_IN_NETWORK"], "criticality": "B", "value": 800.0, **kw})


def merge_p(**kw):
    lines = [{"from_item": "BRG-6310", "to_item": "BRG-6310-SKF", "qty": 4, "plant": "1710", "sloc": "0001", "storeroom": "BDF-MAIN"}]
    return proposal(type="duplicate_item", scope="item_merge", flags=["DUPLICATE_ITEM"], criticality="B", value=400.0, **{"from": None, "to": None},
                    merge={"cluster": "C-1", "survivor": "BRG-6310-SKF", "retire": ["BRG-6310"], "lines": lines, "confidence": 0.95, "review": []},
                    evidence={"to": None, "from": None, "duplicate": {"cluster": "C-1", "confidence": 0.95}, "eo": None, "drift": None}, **kw)


def rebook_p(**kw):
    base = {"type": "rebook", "scope": "intra_plant", "flags": ["REBOOK"], "parent": "P-PARENT",
            "from": {"site": "NASHUA", "storeroom": "NSH-MAIN", "plant": "1720", "sloc": "0001"}, "to": {"site": "NASHUA", "storeroom": "NSH-CRIB", "plant": "1720", "sloc": "0002"},
            "evidence": {"to": None, "from": {"curbal": 2}, "duplicate": None, "eo": None, "drift": None}}
    return proposal(**{**base, **kw})


def drift_p(**kw):
    return proposal(type="reconciliation_drift", scope=None, actionable=False, status="blocked", flags=["DRIFT"], value=0.0, **{"from": None},
                    evidence={"to": None, "from": None, "drift": {"maximo": 5, "in_transit": 0, "sap": 3, "delta": -2}, "eo": None, "duplicate": None}, **kw)


def eo_review_p(**kw):
    return proposal(type="eo_review", scope=None, actionable=False, status="info", flags=["EXCESS_OBSOLETE"], **{"from": None},
                    evidence={"to": {"curbal": 6}, "from": None, "eo": {"idle_months": 26, "on_hand": 6, "value": 300.0, "last_issue": "2024-09-01"}, "drift": None, "duplicate": None}, **kw)


class SimulatorBase(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        from agent.profile import Profile
        from agent.config import load_json
        cls.profile = Profile()
        cls.policy = load_json(os.path.join(LAB, "config", "policy.json"))
        cls.flows = model.WorkflowStore(roles={p["role"] for p in cls.profile.people}).all()

    def run_one(self, p, flow_id=None, policy=None, **kw):
        from agent.workflows import simulator
        flows = [w for w in self.flows if w["id"] == flow_id] if flow_id else self.flows
        out = simulator.simulate(flows, [p], policy or self.policy, self.profile, **kw)
        self.assertEqual(len(out["results"]), 1, out)
        return out["results"][0]

    @staticmethod
    def path(r):
        return r["path"]


class SimulatorPathTests(SimulatorBase):
    def test_low_value_c_item_in_one_plant_auto_approves_and_never_reaches_a_person(self):
        r = self.run_one(proposal())
        self.assertEqual(r["workflow"], "intra_plant_transfer")
        self.assertEqual(r["path"], ["trg_scan", "det_shortage", "gate_value", "gate_critical", "gate_auto", "act_sap", "act_maximo", "recon", "notify_done"])
        self.assertEqual(r["outcome"]["result"], "executed_auto")
        self.assertEqual(r["outcome"]["approvers"], [])
        self.assertEqual(r["outcome"]["writes"], ["act_sap", "act_maximo"])

    def test_every_step_carries_evidence_and_a_summary(self):
        r = self.run_one(proposal())
        for st in r["steps"]:
            self.assertTrue(st["evidence"], st["node"])
            self.assertTrue(st["summary"], st["node"])
        gate = next(s for s in r["steps"] if s["node"] == "gate_value")
        self.assertEqual((gate["condition"], gate["evidence"]["value"], gate["evidence"]["threshold"]), ("pass", 120.0, 5000))
        det = next(s for s in r["steps"] if s["node"] == "det_shortage")
        self.assertEqual((det["evidence"]["curbal"], det["evidence"]["reserved"], det["evidence"]["available"], det["evidence"]["sstock"]), (1, 0, 1, 3))

    def test_value_above_threshold_routes_to_the_maintenance_manager_by_name_and_sla(self):
        r = self.run_one(proposal(value=9000.0))
        self.assertEqual(r["path"][2:5], ["gate_value", "approve_manager", "act_sap"])
        self.assertEqual(r["outcome"]["result"], "executed_after_approval")
        ap = next(s for s in r["steps"] if s["node"] == "approve_manager")
        self.assertEqual((ap["evidence"]["role"], ap["evidence"]["person"], ap["evidence"]["sla_hours"]), ("maintenance_manager", "Marcus Bell", 8))
        self.assertEqual(r["outcome"]["approvers"], ["maintenance_manager"])

    def test_criticality_a_always_needs_the_manager(self):
        r = self.run_one(proposal(criticality="A"))
        self.assertIn("approve_manager", r["path"])
        self.assertEqual([s["condition"] for s in r["steps"] if s["node"] == "gate_critical"], ["fail"])

    def test_b_item_falls_through_the_auto_approve_gate_to_the_storeroom_lead(self):
        r = self.run_one(proposal(criticality="B", value=300.0))
        self.assertEqual(r["path"][4:7], ["gate_auto", "approve_lead", "act_sap"])
        self.assertEqual(r["outcome"]["approvers"], ["storeroom_lead"])

    def test_the_simulated_governance_agrees_with_the_agents_own_govern_function(self):
        from agent.analysis import govern
        cases = [proposal(), proposal(value=9000.0), proposal(criticality="A"), proposal(criticality="B", value=300.0), proposal(value=501.0), cross(),
                 requisition_p(), merge_p(), proposal(criticality="C", value=5000.0), proposal(criticality="C", value=5001.0)]
        for p in cases:
            g = govern(p, self.policy)
            r = self.run_one(p)
            needs_human = bool(r["outcome"]["approvers"])
            self.assertEqual(needs_human, g["required"], f"{p['type']} {p['criticality']} {p['value']}: path {r['path']}")

    def test_approvals_can_be_assumed_rejected(self):
        r = self.run_one(proposal(value=9000.0), approvals="reject")
        self.assertEqual(r["outcome"]["result"], "rejected")
        self.assertEqual(r["outcome"]["writes"], [])
        self.assertEqual(r["path"][-1], "notify_rejected")

    def test_recorded_mode_stops_at_an_undecided_approval(self):
        r = self.run_one(proposal(value=9000.0), approvals="recorded")
        self.assertEqual(r["outcome"]["result"], "awaiting_approval")
        self.assertEqual(r["path"][-1], "approve_manager")

    def test_recorded_mode_follows_the_last_recorded_decision(self):
        yes = proposal(value=9000.0, decisions=[{"who": "Marcus Bell", "decision": "approve", "reason": "ok"}])
        no = proposal(value=9000.0, decisions=[{"who": "Marcus Bell", "decision": "reject", "reason": "no"}])
        self.assertEqual(self.run_one(yes, approvals="recorded")["outcome"]["result"], "executed_after_approval")
        self.assertEqual(self.run_one(no, approvals="recorded")["outcome"]["result"], "rejected")

    def test_cross_plant_follows_the_sto_workflow(self):
        r = self.run_one(cross())
        self.assertEqual(r["workflow"], "cross_plant_sto")
        act = next(s for s in r["steps"] if s["node"] == "act_sap")
        self.assertEqual(act["evidence"]["action"], "sap_sto")
        self.assertTrue(any("641" in line for line in act["evidence"]["plan"]))
        self.assertEqual(r["outcome"]["result"], "executed_after_approval")  # auto-approve is intra-plant only

    def test_sto_plan_follows_the_policy_sto_mode(self):
        pol = copy.deepcopy(self.policy)
        pol["sto_mode"] = "one_step"
        act = next(s for s in self.run_one(cross(), policy=pol)["steps"] if s["node"] == "act_sap")
        self.assertTrue(any("647" in line for line in act["evidence"]["plan"]))
        self.assertFalse(any("641" in line for line in act["evidence"]["plan"]))

    def test_requisition_goes_to_the_buyer(self):
        r = self.run_one(requisition_p())
        self.assertEqual(r["workflow"], "buy_not_move_requisition")
        self.assertEqual(r["outcome"]["approvers"], ["buyer"])
        self.assertEqual(r["outcome"]["writes"], ["act_pr"])

    def test_merge_always_needs_the_data_steward_and_runs_three_writes_in_order(self):
        r = self.run_one(merge_p())
        self.assertEqual(r["outcome"]["approvers"], ["master_data_steward"])
        self.assertEqual(r["outcome"]["writes"], ["act_309", "act_adjust", "act_item"])
        self.assertEqual(next(s for s in r["steps"] if s["node"] == "approve_steward")["evidence"]["person"], "Tom Brennan")

    def test_e_and_o_transfer_picks_311_or_sto_by_scope(self):
        a = self.run_one(proposal(flags=["EXCESS_OBSOLETE"]))
        b = self.run_one(cross(flags=["EXCESS_OBSOLETE"]))
        self.assertEqual((a["workflow"], a["outcome"]["writes"]), ("eo_redeploy", ["act_311", "act_maximo"]))
        self.assertEqual((b["workflow"], b["outcome"]["writes"]), ("eo_redeploy", ["act_sto", "act_maximo"]))

    def test_e_and_o_with_no_demand_only_drafts_a_review_note(self):
        r = self.run_one(eo_review_p())
        self.assertEqual(r["workflow"], "eo_redeploy")
        self.assertEqual(r["outcome"]["result"], "no_write")
        self.assertEqual(r["path"][-1], "notify_review")

    def test_drift_blocks_every_write_and_drafts_notices(self):
        r = self.run_one(drift_p())
        self.assertEqual((r["workflow"], r["outcome"]["result"], r["outcome"]["writes"]), ("drift_block", "no_write", []))
        self.assertEqual(r["path"][-2:], ["notify_block", "notify_recount"])
        draft = next(s for s in r["steps"] if s["node"] == "notify_block")["evidence"]
        self.assertFalse(draft["sent"])
        self.assertTrue(draft["to"].endswith("@ostrander-chem.example"))

    def test_a_detect_that_does_not_match_stops_the_path_there(self):
        r = self.run_one(proposal(evidence={"to": None, "from": None, "trigger": None}), flow_id="intra_plant_transfer")
        self.assertEqual(r["path"][-1], "det_shortage")
        self.assertEqual(r["outcome"]["result"], "no_write")

    def test_work_order_trigger_only_fires_for_a_proposal_with_a_work_order(self):
        with_wo = self.run_one(proposal())
        no_wo = self.run_one(proposal(risk={"score": 1, "level": "low", "days_to_due": None, "wonum": None}))
        fired = lambda r: next(s for s in r["steps"] if s["node"] == "trg_scan")["evidence"]["fired"]  # noqa: E731
        self.assertEqual(fired(with_wo), ["trg_scan", "trg_work_order", "trg_manual"])
        self.assertEqual(fired(no_wo), ["trg_scan", "trg_manual"])

    def test_simulation_is_read_only_and_says_so(self):
        p = proposal(value=9000.0)
        before = copy.deepcopy(p)
        r = self.run_one(p)
        self.assertEqual(p, before)
        for s in r["steps"]:
            if s["type"] == "action":
                self.assertFalse(s["evidence"]["writes_performed"])
            if s["type"] == "notify":
                self.assertFalse(s["evidence"]["sent"])

    def test_documents_already_posted_are_shown_on_the_action_with_their_system(self):
        steps = [{"step": "SAP_311", "system": "SAP", "status": "ok", "doc": {"type": "MaterialDocument 311", "number": "4900001234", "year": 2026}},
                 {"step": "MX_INVUSE_COMPLETE", "system": "MAXIMO", "status": "ok", "doc": {"type": "INVUSE", "number": "1042", "year": None}}]
        r = self.run_one(proposal(status="executed", execution={"status": "completed", "steps": steps}))
        sap = next(s for s in r["steps"] if s["node"] == "act_sap")["evidence"]["posted_documents"]
        mx = next(s for s in r["steps"] if s["node"] == "act_maximo")["evidence"]["posted_documents"]
        self.assertEqual(sap, [{"system": "SAP", "type": "MaterialDocument 311", "number": "4900001234"}])
        self.assertEqual(mx, [{"system": "MAXIMO", "type": "INVUSE", "number": "1042"}])


class SimulatorFailureTests(SimulatorBase):
    def test_failure_of_the_maximo_leg_unwinds_in_reverse_order(self):
        r = self.run_one(proposal(), fail_nodes=["act_maximo"])
        self.assertEqual(r["path"][-4:], ["act_maximo", "comp_maximo", "comp_sap", "notify_failed"])
        self.assertEqual(r["outcome"]["result"], "rolled_back")
        comp = next(s for s in r["steps"] if s["node"] == "comp_sap")["evidence"]
        self.assertIn("312", comp["reversal"])

    def test_a_reconcile_mismatch_unwinds_both_systems(self):
        r = self.run_one(proposal(), fail_nodes=["recon"])
        self.assertEqual(r["path"][-4:], ["recon", "comp_maximo", "comp_sap", "notify_failed"])
        self.assertEqual(r["outcome"]["result"], "rolled_back")

    def test_merge_failure_in_the_last_leg_reverses_all_three_in_reverse(self):
        r = self.run_one(merge_p(), fail_nodes=["act_item"])
        self.assertEqual(r["path"][-5:], ["act_item", "comp_item", "comp_adjust", "comp_309", "notify_failed"])

    def test_e_and_o_unwind_skips_the_reversal_of_the_leg_that_never_ran(self):
        r = self.run_one(proposal(flags=["EXCESS_OBSOLETE"]), fail_nodes=["act_maximo"])
        self.assertEqual(r["path"][-4:], ["act_maximo", "comp_maximo", "comp_311", "notify_failed"])
        self.assertNotIn("comp_sto", r["path"])
        r = self.run_one(cross(flags=["EXCESS_OBSOLETE"]), fail_nodes=["act_maximo"])
        self.assertIn("comp_sto", r["path"])
        self.assertNotIn("comp_311", r["path"])

    def test_a_manual_compensation_is_flagged_as_manual(self):
        r = self.run_one(requisition_p(), fail_nodes=["recon"])
        comp = next(s for s in r["steps"] if s["node"] == "comp_pr")["evidence"]
        self.assertFalse(comp["automatic"])

    def test_an_action_that_does_not_fit_the_proposal_fails_instead_of_pretending(self):
        from agent.workflows import simulator
        wf = copy.deepcopy(next(w for w in self.flows if w["id"] == "intra_plant_transfer"))
        wf["applies_to"] = {}
        wf["nodes"] = [dict(n, action="sap_309") if n["id"] == "act_sap" else n for n in wf["nodes"]]
        r = simulator.simulate([wf], [proposal()], self.policy, self.profile)["results"][0]
        step = next(s for s in r["steps"] if s["node"] == "act_sap")
        self.assertEqual(step["condition"], "failure")
        self.assertFalse(step["evidence"]["applicable"])

    def test_a_cycle_is_cut_by_the_loop_guard(self):
        from agent.workflows import simulator
        wf = minimal()
        wf["applies_to"] = {}
        wf["nodes"].append(node("g", "gate", kind="flag", flag="NEVER"))
        wf["nodes"].append(node("h", "gate", kind="flag", flag="NEVER"))
        wf["edges"] = [edge("t", "g"), edge("g", "h", "fail"), edge("h", "g", "fail"), edge("h", "n", "pass"), edge("g", "ap", "pass")] + [e for e in wf["edges"] if e["from"] not in ("t", "d")]
        r = simulator.simulate([wf], [proposal()], self.policy, self.profile)["results"][0]
        self.assertEqual(r["outcome"]["result"], "loop_guard")


class SimulatorHardeningTests(SimulatorBase):
    def flow(self, wid="intra_plant_transfer"):
        return copy.deepcopy(next(w for w in self.flows if w["id"] == wid))

    def test_a_workflow_that_leaves_a_completed_write_unreversed_is_not_reported_rolled_back(self):
        from agent.workflows import simulator
        wf = self.flow()
        wf["edges"] = [e for e in wf["edges"] if not (e["from"] == "comp_maximo" and e["to"] == "comp_sap")] + [edge("comp_maximo", "notify_failed")]
        r = simulator.run_proposal(wf, proposal(), self.policy, self.profile, fail_nodes=["act_maximo"])
        self.assertEqual(r["outcome"]["result"], "rollback_incomplete")
        self.assertEqual(r["outcome"]["unreversed"], ["act_sap"])

    def test_a_manual_compensation_means_manual_cleanup_not_rolled_back(self):
        r = self.run_one(requisition_p(), fail_nodes=["recon"])
        self.assertEqual(r["outcome"]["result"], "manual_cleanup")

    def test_compensation_evidence_tells_a_completed_leg_from_a_failed_one(self):
        r = self.run_one(proposal(), fail_nodes=["act_maximo"])
        ev = {s["node"]: s["evidence"] for s in r["steps"]}
        self.assertEqual((ev["act_maximo"]["simulated_outcome"], ev["comp_maximo"]["executed"], ev["comp_maximo"]["partial"]), ("failure", False, True))
        self.assertEqual((ev["comp_sap"]["executed"], ev["comp_sap"]["partial"]), (True, False))

    def test_posted_documents_are_deduplicated_and_reversed_ones_are_not_listed_as_posted(self):
        doc = {"type": "MaterialDocument 311", "number": "4900001234", "year": 2026}
        steps = [{"step": "SAP_311", "system": "SAP", "status": "ok", "doc": doc}, {"step": "SAP_311", "system": "SAP", "status": "ok", "doc": dict(doc)}]
        r = self.run_one(proposal(status="executed", execution={"status": "completed", "steps": steps}))
        self.assertEqual(len(next(s for s in r["steps"] if s["node"] == "act_sap")["evidence"]["posted_documents"]), 1)
        rev = steps + [{"step": "SAP_REVERSE_311", "system": "SAP", "status": "compensated", "doc": {"type": "MaterialDocument reversal", "number": "4900001235", "year": 2026}}]
        r = self.run_one(proposal(status="compensated", execution={"status": "compensated", "steps": rev}))
        ev = next(s for s in r["steps"] if s["node"] == "act_sap")["evidence"]
        self.assertEqual(ev["posted_documents"], [])
        self.assertEqual([d["number"] for d in ev["reversed_documents"]], ["4900001234"])

    def test_outcomes_are_labelled_would_execute_and_state_the_dry_run_default(self):
        r = self.run_one(proposal())
        self.assertEqual(r["outcome"]["label"], "Would execute (auto-approved)")
        self.assertEqual(r["outcome"]["mode"], "simulation")
        from agent.workflows import simulator
        self.assertTrue(any("dry run" in c.lower() for c in simulator.BASE_CAVEATS))

    def test_a_rebook_proposal_follows_the_rebook_workflow_and_always_needs_a_person(self):
        r = self.run_one(rebook_p())
        self.assertEqual(r["workflow"], "rebook_311")
        self.assertEqual((r["outcome"]["result"], r["outcome"]["approvers"], r["outcome"]["writes"]), ("executed_after_approval", ["storeroom_lead"], ["act_sap"]))
        self.assertEqual(self.run_one(rebook_p(criticality="A"))["outcome"]["approvers"], ["maintenance_manager"])
        blocked = self.run_one(rebook_p(actionable=False, status="blocked", flags=["REBOOK", "NO_SECOND_SLOC"]))
        self.assertEqual((blocked["workflow"], blocked["outcome"]["result"]), ("rebook_311", "no_write"))

    def test_notify_evidence_carries_the_planned_or_implemented_status(self):
        r = self.run_one(proposal())
        self.assertEqual(next(s for s in r["steps"] if s["node"] == "notify_done")["evidence"]["status"], "implemented")
        r = self.run_one(proposal(), fail_nodes=["act_maximo"])
        self.assertEqual(next(s for s in r["steps"] if s["node"] == "notify_failed")["evidence"]["status"], "planned")


class PolicyOverrideTests(SimulatorBase):
    def test_override_types_are_checked(self):
        from agent.workflows import simulator
        bad = [{"approval_value_threshold": "5000"}, {"approval_value_threshold": -1}, {"approval_value_threshold": True}, {"auto_approve": {"enabled": "yes"}},
               {"auto_approve": {"criticality": "C"}}, {"auto_approve": {"max_value": None}}, {"eo_idle_months": 1.5}, {"sto_mode": "three_step"}, {"auto_approve": 5},
               {"harmonize": {"merge_min": 1.5}}, {"requisition_requires_approval": "no"}, "not a dict", [1]]
        for o in bad:
            with self.assertRaises(model.WorkflowError, msg=str(o)):
                simulator.effective_policy(self.policy, o)

    def test_valid_overrides_are_applied(self):
        from agent.workflows import simulator
        out = simulator.effective_policy(self.policy, {"approval_value_threshold": 250.5, "auto_approve": {"max_value": 0, "criticality": ["B", "C"], "enabled": False}, "sto_mode": "one_step"})
        self.assertEqual((out["approval_value_threshold"], out["auto_approve"]["max_value"], out["auto_approve"]["criticality"], out["sto_mode"]), (250.5, 0, ["B", "C"], "one_step"))
        self.assertEqual(self.policy["approval_value_threshold"], 5000)

    def test_overrides_that_cannot_change_stored_proposals_come_with_a_caveat(self):
        from agent.workflows import simulator
        self.assertEqual(simulator.override_caveats({"approval_value_threshold": 1, "auto_approve": {"max_value": 2}}), [])
        cav = simulator.override_caveats({"eo_idle_months": 12, "risk_weights": {"A": 9}, "transfer_days": {"intra_plant": 2}, "transfer_cost": {"cross_plant": 1}})
        text = " ".join(cav)
        for key in ("eo_idle_months", "risk_weights", "transfer_days", "transfer_cost"):
            self.assertIn(key, text)
        self.assertEqual(len(cav), 4)


class SimulateSummaryTests(SimulatorBase):
    def test_unrouted_proposals_are_listed_with_a_reason(self):
        from agent.workflows import simulator
        out = simulator.simulate(self.flows, [proposal(), proposal(id="P-R", type="covered_by_in_transit", actionable=False)], self.policy, self.profile)
        self.assertEqual([r["proposal"] for r in out["results"]], ["P-TEST0001"])
        self.assertEqual([u["proposal"] for u in out["unrouted"]], ["P-R"])
        self.assertEqual(out["summary"]["total"], 2)
        self.assertEqual(out["summary"]["routed"], 1)

    def test_summary_counts_results(self):
        from agent.workflows import simulator
        out = simulator.simulate(self.flows, [proposal(), proposal(id="P-2", value=9000.0), drift_p(id="P-3")], self.policy, self.profile)
        self.assertEqual(out["summary"]["by_result"], {"executed_auto": 1, "executed_after_approval": 1, "no_write": 1})


class ReplayTests(SimulatorBase):
    def replay(self, props, edited=None, overrides=None, **kw):
        from agent.workflows import simulator
        return simulator.replay(self.flows, edited, props, self.policy, overrides, self.profile, **kw)

    def row(self, out, pid):
        return next(r for r in out["rows"] if r["proposal"] == pid)

    def test_a_lower_value_threshold_changes_only_the_proposals_it_touches(self):
        props = [proposal(id="P-SMALL", value=60.0), proposal(id="P-MID", value=120.0), proposal(id="P-BIG", value=9000.0)]
        out = self.replay(props, overrides={"approval_value_threshold": 100})
        self.assertFalse(self.row(out, "P-SMALL")["changed"])
        self.assertFalse(self.row(out, "P-BIG")["changed"])
        mid = self.row(out, "P-MID")
        self.assertTrue(mid["changed"])
        self.assertEqual((mid["before"]["result"], mid["after"]["result"]), ("executed_auto", "executed_after_approval"))
        self.assertEqual((mid["before"]["approvers"], mid["after"]["approvers"]), ([], ["maintenance_manager"]))
        fields = {c["field"] for c in mid["changes"]}
        self.assertTrue({"result", "approvers", "path"} <= fields)
        self.assertEqual((out["summary"]["changed"], out["summary"]["unchanged"], out["summary"]["total"]), (1, 2, 3))

    def test_raising_the_auto_approve_ceiling_removes_a_human_from_the_path(self):
        props = [proposal(id="P-1", value=800.0)]
        out = self.replay(props, overrides={"auto_approve": {"max_value": 1000}})
        r = self.row(out, "P-1")
        self.assertEqual((r["before"]["approvers"], r["after"]["approvers"]), (["storeroom_lead"], []))

    def test_an_edited_workflow_is_compared_with_the_saved_one(self):
        edited = copy.deepcopy(next(w for w in self.flows if w["id"] == "intra_plant_transfer"))
        for n in edited["nodes"]:
            if n["id"] == "approve_manager":
                n["role"], n["sla_hours"] = "plant_controller", 4
        out = self.replay([proposal(id="P-BIG", value=9000.0), proposal(id="P-AUTO"), cross(id="P-X", value=9000.0)], edited=edited)
        big = self.row(out, "P-BIG")
        self.assertEqual((big["before"]["approvers"], big["after"]["approvers"]), (["maintenance_manager"], ["plant_controller"]))
        self.assertFalse(self.row(out, "P-AUTO")["changed"])
        self.assertFalse(self.row(out, "P-X")["changed"])
        self.assertEqual(out["summary"]["changed"], 1)

    def test_an_identical_workflow_and_empty_overrides_change_nothing(self):
        out = self.replay([proposal(), requisition_p(id="P-R"), merge_p(id="P-M")], edited=copy.deepcopy(self.flows[0]), overrides={})
        self.assertEqual(out["summary"]["changed"], 0)
        self.assertEqual(out["summary"]["path_only"], 0)

    def test_a_path_that_changes_without_a_new_outcome_is_counted_separately(self):
        edited = copy.deepcopy(next(w for w in self.flows if w["id"] == "intra_plant_transfer"))
        edited["nodes"].append(node("gate_extra", "gate", label="Extra check", kind="actionable"))
        edited["edges"] = [dict(e, to="gate_extra") if (e["from"] == "gate_auto" and e["condition"] == "pass") else e for e in edited["edges"]] + [edge("gate_extra", "act_sap", "pass")]
        out = self.replay([proposal(id="P-AUTO")], edited=edited)
        r = self.row(out, "P-AUTO")
        self.assertTrue(r["changed"])
        self.assertFalse(r["material"])
        self.assertEqual((out["summary"]["changed"], out["summary"]["path_only"]), (0, 1))

    def test_rows_carry_what_actually_happened_to_the_proposal(self):
        p = proposal(id="P-DONE", status="executed", value=9000.0, decisions=[{"who": "Marcus Bell", "decision": "approve", "reason": "ok"}])
        r = self.row(self.replay([p]), "P-DONE")
        self.assertEqual(r["recorded"], {"status": "executed", "decisions": [{"who": "Marcus Bell", "decision": "approve"}]})

    def test_unrouted_proposals_are_counted_not_dropped(self):
        out = self.replay([proposal(), proposal(id="P-RB", type="covered_by_in_transit", actionable=False)])
        self.assertEqual((out["summary"]["total"], out["summary"]["unrouted"]), (2, 1))

    def test_a_new_workflow_id_is_added_to_the_candidate_library(self):
        extra = copy.deepcopy(next(w for w in self.flows if w["id"] == "intra_plant_transfer"))
        extra["id"], extra["priority"] = "intra_plant_fast_lane", 1
        extra["applies_to"] = {"types": ["transfer"], "scopes": ["intra_plant"], "flags_none": ["EXCESS_OBSOLETE"]}
        for n in extra["nodes"]:
            if n["id"] == "approve_lead":
                n["sla_hours"] = 2
        out = self.replay([proposal(id="P-B", criticality="B", value=300.0)], edited=extra)
        r = self.row(out, "P-B")
        self.assertEqual((r["before"]["workflow"], r["after"]["workflow"]), ("intra_plant_transfer", "intra_plant_fast_lane"))
        self.assertTrue(r["changed"])

    def test_an_invalid_edited_workflow_is_refused_with_the_validator_codes(self):
        from agent.workflows import simulator
        bad = copy.deepcopy(self.flows[0])
        bad["nodes"] = [n for n in bad["nodes"] if not n["id"].startswith("comp_")]
        bad["edges"] = [e for e in bad["edges"] if not (e["from"].startswith("comp_") or e["to"].startswith("comp_"))]
        with self.assertRaises(model.WorkflowError) as cm:
            simulator.replay(self.flows, bad, [proposal()], self.policy, None, self.profile)
        self.assertIn("action_without_compensation", str(cm.exception))

    def test_an_unknown_policy_key_is_refused(self):
        with self.assertRaises(model.WorkflowError):
            self.replay([proposal()], overrides={"approval_value_treshold": 1})
        with self.assertRaises(model.WorkflowError):
            self.replay([proposal()], overrides={"auto_approve": {"max_valu": 1}})

    def test_replay_does_not_touch_the_stored_policy_or_proposals(self):
        props, pol = [proposal()], copy.deepcopy(self.policy)
        before = copy.deepcopy(props)
        self.replay(props, overrides={"approval_value_threshold": 1})
        self.assertEqual(props, before)
        self.assertEqual(self.policy, pol)


# ------------------------------------------------------------------------------------------------------------------------------ console routes
def _load(name, rel):
    spec = importlib.util.spec_from_file_location(name, os.path.join(LAB, rel))
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


class ConsoleRouteTests(unittest.TestCase):
    """Both mocks and the console in-process on ephemeral ports. A real executor run seeds one posted 311 so documents show up in the simulation."""
    @classmethod
    def setUpClass(cls):
        import requests
        from agent.config import Config
        from agent.orchestrator import Orchestrator
        cls.mx_mod, cls.sap_mod, cls.console_mod = _load("wf_maximo_connector", "maximo_connector/server.py"), _load("wf_sap_connector", "sap_connector/server.py"), _load("wf_console", "console/server.py")
        cls.tmp = tempfile.mkdtemp(prefix="lab_wf_")
        data, key = os.path.join(cls.tmp, "data"), "wf-test-apikey-3K9"
        cls.mx = cls.mx_mod.make_server(0, os.path.join(cls.tmp, "mx.json"), data, apikey=key, reset=True)
        cls.sap = cls.sap_mod.make_server(0, os.path.join(cls.tmp, "sap.json"), data, reset=True)
        cls.servers = [cls.mx, cls.sap]
        for srv in cls.servers:
            threading.Thread(target=srv.serve_forever, daemon=True).start()
        cfg = Config(sap_base=f"http://127.0.0.1:{cls.sap.server_address[1]}", maximo_base=f"http://127.0.0.1:{cls.mx.server_address[1]}", maximo_apikey=key,
                     runtime_dir=os.path.join(cls.tmp, "rt"))
        cls.o = Orchestrator(cfg)
        props = cls.o.scan("planner.demo")["proposals"]
        cls.done = next(p for p in props if p["item"] == "BRG-6205" and p["type"] == "transfer")
        cls.o.approve(cls.done["id"], "Luis Ortega", "test", execute=True, dry_run=False)
        cls.wf_dir = os.path.join(cls.tmp, "workflows")
        shutil.copytree(model.DEFAULT_DIR, cls.wf_dir)
        cls.console = cls.console_mod.make_server(0, cls.o)
        cls.console.workflow_store = model.WorkflowStore(cls.wf_dir, roles={p["role"] for p in cfg.profile.people})
        threading.Thread(target=cls.console.serve_forever, daemon=True).start()
        cls.servers.append(cls.console)
        cls.base = f"http://127.0.0.1:{cls.console.server_address[1]}"
        cls.http = requests.Session()
        cls.http.trust_env = False

    @classmethod
    def tearDownClass(cls):
        for srv in cls.servers:
            srv.shutdown()
            srv.server_close()
        shutil.rmtree(cls.tmp, ignore_errors=True)

    def get(self, path, status=200):
        r = self.http.get(self.base + path, timeout=30)
        self.assertEqual(r.status_code, status, f"{path}: {r.text[:300]}")
        return r

    def post(self, path, body, status=200):
        r = self.http.post(self.base + path, json=body, timeout=60)
        self.assertEqual(r.status_code, status, f"{path}: {r.text[:400]}")
        return r.json()

    def test_page_is_served_and_linked_from_the_console_nav(self):
        page = self.get("/workflows").text
        for needle in ('id="graph"', 'id="editor"', 'id="inspector"', 'id="simulate"', 'id="replay"', "Workflow Builder"):
            self.assertIn(needle, page)
        self.assertNotIn("http://", page.replace("http://www.w3.org/2000/svg", ""))  # no external scripts or styles
        self.assertIn('href="/workflows"', self.get("/").text)
        self.assertIn('href="/workflows"', self.get("/interfaces").text)

    def test_list_returns_the_six_workflows_all_valid(self):
        d = self.get("/api/workflows").json()
        self.assertEqual(sorted(w["id"] for w in d["workflows"]), sorted(ShippedWorkflowTests.IDS))
        self.assertTrue(all(w["valid"] for w in d["workflows"]))
        self.assertTrue(all(w["nodes"] > 3 for w in d["workflows"]))

    def test_one_workflow_comes_with_validation_and_layout(self):
        d = self.get("/api/workflows/cross_plant_sto").json()
        self.assertTrue(d["validation"]["valid"])
        self.assertEqual(set(d["layout"]["nodes"]), {n["id"] for n in d["workflow"]["nodes"]})
        self.get("/api/workflows/nope", 404)
        self.get("/api/workflows/..%5Cevil", 404)

    def test_meta_serves_the_editor_vocabulary_and_roles(self):
        d = self.get("/api/workflows/meta").json()
        self.assertEqual(d["node_types"], list(catalog.NODE_TYPES))
        self.assertIn("maintenance_manager", d["roles"])
        self.assertEqual(d["actions"]["sap_311"]["system"], "SAP")
        self.assertEqual(d["policy"]["approval_value_threshold"], 5000)

    def test_live_validation_reports_node_ids_and_still_returns_a_layout(self):
        wf = self.get("/api/workflows/intra_plant_transfer").json()["workflow"]
        wf["edges"] = [e for e in wf["edges"] if not (e["from"] == "gate_auto" and e["condition"] == "pass")] + [{"from": "det_shortage", "to": "act_sap", "condition": "match"}]
        d = self.post("/api/workflows/validate", {"workflow": wf})
        self.assertFalse(d["validation"]["valid"])
        self.assertIn(("write_before_approval", "act_sap"), [(e["code"], e["node"]) for e in d["validation"]["errors"]])
        self.assertTrue(d["layout"]["nodes"])
        broken = self.post("/api/workflows/validate", {"workflow": {"nodes": "x"}})
        self.assertFalse(broken["validation"]["valid"])
        self.assertIsNone(broken["layout"])

    def test_simulate_live_runs_every_routed_proposal_read_only(self):
        files = ("proposals.json", "ledger.jsonl")
        before = {f: hashlib.sha256(open(os.path.join(self.o.cfg.runtime_dir, f), "rb").read()).hexdigest() for f in files}
        sap_state = hashlib.sha256(open(os.path.join(self.tmp, "sap.json"), "rb").read()).hexdigest()
        d = self.post("/api/workflows/simulate", {"scope": "library", "source": "live"})
        self.assertGreater(d["summary"]["routed"], 3)
        self.assertEqual(d["summary"]["total"], d["summary"]["routed"] + d["summary"]["unrouted"])
        for r in d["results"]:
            self.assertTrue(r["path"] and r["steps"])
            self.assertFalse(any(s["evidence"].get("writes_performed") for s in r["steps"]))
        after = {f: hashlib.sha256(open(os.path.join(self.o.cfg.runtime_dir, f), "rb").read()).hexdigest() for f in files}
        self.assertEqual(before, after)
        self.assertEqual(sap_state, hashlib.sha256(open(os.path.join(self.tmp, "sap.json"), "rb").read()).hexdigest())

    def test_simulate_one_workflow_only_runs_proposals_it_applies_to(self):
        d = self.post("/api/workflows/simulate", {"workflow_id": "buy_not_move_requisition", "source": "live"})
        self.assertTrue(d["results"])
        self.assertTrue(all(r["type"] == "requisition" for r in d["results"]))
        self.assertTrue(all(r["workflow"] == "buy_not_move_requisition" for r in d["results"]))

    def test_simulate_from_the_store_shows_the_documents_the_executor_posted(self):
        d = self.post("/api/workflows/simulate", {"scope": "library", "source": "store"})
        r = next(x for x in d["results"] if x["proposal"] == self.done["id"])
        sap = next(s for s in r["steps"] if s["node"] == "act_sap")["evidence"]["posted_documents"]
        self.assertTrue(sap and sap[0]["system"] == "SAP" and sap[0]["number"].isdigit(), sap)
        mx = next(s for s in r["steps"] if s["node"] == "act_maximo")["evidence"]["posted_documents"]
        self.assertTrue(mx and mx[0]["system"] == "MAXIMO")

    def test_simulate_accepts_an_edited_workflow_and_failure_injection(self):
        wf = self.get("/api/workflows/intra_plant_transfer").json()["workflow"]
        d = self.post("/api/workflows/simulate", {"workflow": wf, "source": "store", "fail_nodes": ["act_maximo"], "approvals": "approve"})
        self.assertTrue(d["results"])
        self.assertTrue(all(r["outcome"]["result"] == "rolled_back" for r in d["results"] if "act_maximo" in r["path"]))

    def test_simulate_refuses_an_invalid_workflow_and_bad_options(self):
        wf = self.get("/api/workflows/intra_plant_transfer").json()["workflow"]
        wf["nodes"] = [n for n in wf["nodes"] if n["id"] != "comp_sap"]
        bad = self.post("/api/workflows/simulate", {"workflow": wf}, 400)
        self.assertIn("action_without_compensation", bad["error"])
        self.post("/api/workflows/simulate", {"approvals": "maybe"}, 400)
        self.post("/api/workflows/simulate", {"source": "tarot"}, 400)

    def test_replay_under_an_edited_policy_reports_what_would_change(self):
        d = self.post("/api/workflows/replay", {"source": "store", "policy": {"approval_value_threshold": 1, "auto_approve": {"max_value": 1}}})
        self.assertGreater(d["summary"]["total"], 0)
        self.assertEqual(len(d["rows"]), d["summary"]["total"])
        self.assertGreater(d["summary"]["changed"], 0)
        row = next(r for r in d["rows"] if r["changed"])
        self.assertIn(row["changes"][0]["field"], ("workflow", "result", "approvers", "writes", "terminal", "path"))
        self.post("/api/workflows/replay", {"policy": {"no_such_key": 1}}, 400)

    def test_replay_with_nothing_edited_changes_nothing(self):
        d = self.post("/api/workflows/replay", {"source": "store"})
        self.assertEqual((d["summary"]["changed"], d["summary"]["path_only"]), (0, 0))

    def test_save_writes_a_valid_workflow_and_refuses_an_invalid_one(self):
        wf = self.get("/api/workflows/drift_block").json()["workflow"]
        wf["description"] = "Edited in the console test"
        self.post("/api/workflows/save", {"workflow": wf})
        self.assertEqual(self.get("/api/workflows/drift_block").json()["workflow"]["description"], "Edited in the console test")
        audit = self.o.audit.read(50, None, "workflow_saved")
        self.assertEqual(audit[-1]["workflow"], "drift_block")
        wf["nodes"].append({"id": "sneaky", "type": "action", "label": "Post without asking", "action": "sap_311"})
        wf["edges"].append({"from": "det_drift", "to": "sneaky", "condition": "match"})
        bad = self.post("/api/workflows/save", {"workflow": wf}, 400)
        self.assertIn("write_before_approval", bad["error"])
        self.assertEqual(self.get("/api/workflows/drift_block").json()["workflow"]["description"], "Edited in the console test")

    def test_json_contract_field_names_are_stable(self):
        """The Next.js console reads these field names: changing one is a breaking change."""
        lst = self.get("/api/workflows").json()
        self.assertEqual(set(lst), {"workflows", "store_count", "skipped"})
        self.assertEqual(set(lst["workflows"][0]), {"id", "name", "description", "priority", "applies_to", "nodes", "edges", "actions", "valid", "errors", "warnings"})
        det = self.get("/api/workflows/intra_plant_transfer").json()
        self.assertEqual(set(det), {"workflow", "validation", "layout"})
        self.assertEqual(set(det["validation"]), {"valid", "errors", "warnings"})
        self.assertEqual(set(det["layout"]), {"nodes", "edges", "width", "height"})
        self.assertEqual(set(next(iter(det["layout"]["nodes"].values()))), {"x", "y", "w", "h", "layer"})
        self.assertTrue({"from", "to", "condition", "d", "lx", "ly", "back"} <= set(det["layout"]["edges"][0]))
        meta = self.get("/api/workflows/meta").json()
        self.assertEqual(set(meta), {"node_types", "conditions", "triggers", "detects", "gates", "actions", "templates", "roles", "approval_modes", "policy", "store_count", "people", "template_status"})
        sim = self.post("/api/workflows/simulate", {"scope": "library", "source": "store"})
        self.assertEqual(set(sim), {"results", "unrouted", "summary", "workflow", "source", "caveats"})
        self.assertEqual(set(sim["summary"]), {"total", "routed", "unrouted", "by_result"})
        res = sim["results"][0]
        self.assertEqual(set(res), {"proposal", "item", "description", "type", "scope", "criticality", "value", "status", "workflow", "path", "edges", "steps", "outcome"})
        self.assertEqual(set(res["outcome"]), {"result", "label", "mode", "approvers", "writes", "unreversed", "terminal"})
        self.assertEqual(set(res["steps"][0]), {"node", "type", "label", "condition", "evidence", "summary"})
        if sim["unrouted"]:
            self.assertEqual(set(sim["unrouted"][0]), {"proposal", "type", "scope", "item", "reason"})
        rep = self.post("/api/workflows/replay", {"source": "store"})
        self.assertEqual(set(rep), {"rows", "policy_overrides", "summary", "workflow", "source", "caveats"})
        self.assertEqual(set(rep["summary"]), {"total", "changed", "path_only", "unchanged", "unrouted", "before", "after"})
        self.assertEqual(set(rep["rows"][0]), {"proposal", "item", "type", "scope", "criticality", "value", "before", "after", "changed", "material", "changes", "recorded"})
        self.assertEqual(set(rep["rows"][0]["before"]), {"workflow", "result", "label", "mode", "approvers", "writes", "unreversed", "terminal", "path"})
        saved = self.post("/api/workflows/save", {"workflow": det["workflow"]})
        self.assertEqual(set(saved), {"saved", "validation"})

    def test_error_responses_are_json_with_an_error_field(self):
        for path, body in (("/api/workflows/simulate", {"approvals": "maybe"}), ("/api/workflows/replay", {"policy": {"nope": 1}}), ("/api/workflows/save", {"workflow": {"id": "x"}})):
            r = self.http.post(self.base + path, json=body, timeout=30)
            self.assertEqual(r.status_code, 400, path)
            self.assertIn("error", r.json())
        r = self.http.get(self.base + "/api/workflows/nope", timeout=30)
        self.assertEqual((r.status_code, "error" in r.json()), (404, True))

    def test_route_names_cannot_be_used_as_workflow_ids(self):
        wf = self.get("/api/workflows/drift_block").json()["workflow"]
        for reserved in ("meta", "validate", "simulate", "replay", "save"):
            bad = self.post("/api/workflows/save", {"workflow": dict(wf, id=reserved)}, 400)
            self.assertIn("error", bad)

    def test_non_object_json_bodies_are_400_on_every_post_route(self):
        for path in ("validate", "simulate", "replay", "save"):
            for body in ([1, 2], "text", 7, None):
                r = self.http.post(self.base + "/api/workflows/" + path, data=json.dumps(body), headers={"Content-Type": "application/json"}, timeout=30)
                self.assertEqual(r.status_code, 400, (path, body, r.text[:200]))
                self.assertIn("error", r.json())

    def test_save_never_500s_on_wrong_typed_input(self):
        wf = self.get("/api/workflows/drift_block").json()["workflow"]
        for mutate in (lambda w: w["nodes"][2].__setitem__("rule", ["drift"]), lambda w: w["edges"].append({"from": ["x"], "to": {"y": 1}, "condition": 5}),
                       lambda w: w.__setitem__("priority", "first"), lambda w: w.__setitem__("applies_to", "everything"), lambda w: w.__setitem__("id", ["a"]),
                       lambda w: w["nodes"].append({"id": {"k": 1}, "type": "gate"})):
            bad = copy.deepcopy(wf)
            mutate(bad)
            r = self.http.post(self.base + "/api/workflows/save", json={"workflow": bad}, timeout=30)
            self.assertIn(r.status_code, (400, 404), r.text[:200])
            self.assertIn("error", r.json())
            self.assertEqual(self.http.post(self.base + "/api/workflows/validate", json={"workflow": bad}, timeout=30).status_code, 200)

    def test_a_bad_file_on_disk_is_reported_and_does_not_break_the_list_or_simulate(self):
        bad = os.path.join(self.wf_dir, "zz_poisoned.json")
        with open(bad, "w") as f:
            json.dump({"id": "zz_poisoned", "priority": "x", "nodes": [], "edges": []}, f)
        try:
            d = self.get("/api/workflows").json()
            self.assertEqual(sorted(w["id"] for w in d["workflows"]), sorted(ShippedWorkflowTests.IDS))
            self.assertEqual([s["file"] for s in d["skipped"]], ["zz_poisoned.json"])
            self.assertIn("priority", d["skipped"][0]["error"])
            self.post("/api/workflows/simulate", {"scope": "library", "source": "store"})
            self.post("/api/workflows/replay", {"source": "store"})
        finally:
            os.remove(bad)
        self.assertEqual(self.get("/api/workflows").json()["skipped"], [])

    def test_override_type_errors_are_400_and_caveats_are_returned(self):
        self.post("/api/workflows/simulate", {"policy": {"approval_value_threshold": "lots"}}, 400)
        self.post("/api/workflows/replay", {"policy": {"auto_approve": {"max_value": -5}}}, 400)
        d = self.post("/api/workflows/simulate", {"scope": "library", "source": "store", "policy": {"transfer_days": {"intra_plant": 3}}})
        self.assertTrue(any("transfer_days" in c for c in d["caveats"]))
        self.assertTrue(any("dry run" in c.lower() for c in d["caveats"]))
        d = self.post("/api/workflows/replay", {"source": "store", "policy": {"eo_idle_months": 6}})
        self.assertTrue(any("eo_idle_months" in c for c in d["caveats"]))

    def test_rebook_proposals_from_a_real_run_are_routed(self):
        d = self.post("/api/workflows/simulate", {"scope": "library", "source": "store"})
        rebooks = [p for p in self.o.store.load().values() if p["type"] == "rebook"]
        routed = {r["proposal"] for r in d["results"]}
        self.assertTrue(rebooks, "the executed transfer should have created a rebook proposal")
        self.assertTrue(all(p["id"] in routed for p in rebooks))


if __name__ == "__main__":
    unittest.main()
