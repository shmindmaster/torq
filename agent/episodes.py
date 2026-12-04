"""Episode catalog (E1-E11): the realistic situations the agent is shown handling, one row per episode in docs/SCENARIOS_LIVE.md.

Each episode names its items (synthetic item numbers; the real SAP materials come from config/material_map.json real_map), the SAP transactions and movement
types it posts, the console route and the SAP screen that proves it, and the steps the batch suite (agent/suite.py) runs through the same orchestrator calls as
the console: approve, execute, reject, gate, fault, replay. `expect` blocks hold the expected result; the suite reports expected versus actual.
Used by: docs, the console episode picker, the Batch Test, and the per-episode SAP reset (agent/align.py)."""
import json
import os

LAB = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
FAMILY_6205 = ["BRG-6205", "BRG-6205-B", "BRG-6205-FAG", "BRG-6205-NSK", "BRG-6205-GEN"]


def _run(item, typ, actor, comment, **expect):
    return {"op": "run", "name": f"{typ} {item}", "item": item, "type": typ, "actor": actor, "comment": comment, "expect": {"status": "executed", **expect}}


EPISODES = [
    {"id": "E1", "name": "Harmonize", "case": "One 6205 bearing under five material numbers across both plants; merge the cluster with 309, then the create gate blocks a new duplicate request.",
     "items": FAMILY_6205 + ["BRG-6310", "BRG-6310-SKF"], "headline_items": ["BRG-6205", "BRG-6310", "BRG-6310-SKF"],
     "sap_transactions": ["MB51", "MMBE"], "movements": ["309"], "route": "#/episodes/E1",
     "proof": "MB51 on SP001 and ST-1022..ST-1024 shows the 309 documents; MMBE shows all stock on SP001 (survivor), ST-1004 for the 6310 pair.",
     "steps": [
         _run("BRG-6205", "duplicate_item", "Tom Brennan", "Same sealed 6205, five numbers, merge into BRG-6205", step_counts={"SAP_309": 4, "MX_ADJUST": 4, "MX_ITEM_PENDOBS": 3}, approval_required=True),
         _run("BRG-6310-SKF", "duplicate_item", "Tom Brennan", "Same SKF 6310-2RS1, merge into BRG-6310-SKF", step_counts={"SAP_309": 1}),
         {"op": "gate", "name": "create gate blocks a duplicate", "body": {"description": "BEARING 25X52X15 2RS"}, "expect": {"decision": "block", "use_instead": "BRG-6205"}}]},
    {"id": "E2", "name": "Intra-plant transfer with reservations", "case": "Satellite crib is short because work orders reserve more than it holds; move stock between storage locations of one plant (311).",
     "items": FAMILY_6205, "headline_items": ["BRG-6205"], "sap_transactions": ["MB51", "MMBE"], "movements": ["311"], "route": "#/episodes/E2",
     "proof": "MB51 on SP001, movement 311 from 171A to 171B; MMBE shows both storage locations.",
     "steps": [_run("BRG-6205", "transfer", "Luis Ortega", "Approved, D-110 job is due in three days", step_counts={"SAP_311": 1, "MX_INVUSE_COMPLETE": 1},
                    evidence={"to.available": -3, "to.reserved": 4, "to.curbal": 1})]},
    {"id": "E3", "name": "Reservation trap", "case": "The balance looks healthy (8) but 7 are reserved by two work orders, so available (1) is below safety stock; a balance-only scan would miss it.",
     "items": ["BLT-B68"], "headline_items": ["BLT-B68"], "sap_transactions": ["MB51", "MMBE"], "movements": ["311"], "route": "#/episodes/E3",
     "proof": "MB51 on ST-1001, movement 311 from 171A to 171B for 3 pieces.",
     "steps": [_run("BLT-B68", "transfer", "Luis Ortega", "Approved, CV-14 and CV-15 belt jobs overlap", step_counts={"SAP_311": 1},
                    evidence={"to.curbal": 8, "to.reserved": 7, "to.available": 1})]},
    {"id": "E4", "name": "Critical-A cross-plant two-step STO", "case": "A critical seal for P-207A is short at Geismar while Pasadena has stock: stock transport order, delivery, goods issue, goods receipt, with a delivery note, label, notifications and valuation.",
     "items": ["SEAL-3300"], "headline_items": ["SEAL-3300"], "sap_transactions": ["ME23N", "VL03N", "MB51", "MMBE"], "movements": ["641", "101"], "route": "#/episodes/E4",
     "proof": "ME23N shows the UB purchase order, VL03N the outbound delivery, MB51 the 641 and 101 documents for SP005.",
     "steps": [_run("SEAL-3300", "transfer", "Marcus Bell", "Approved, outage window Thu 06:00",
                    step_counts={"SAP_PO_CREATE": 1, "SAP_DELIVERY": 1, "SAP_GI_641": 1, "SAP_GR_101": 1, "MX_INVUSE_COMPLETE": 1}, approval_required=True,
                    documents=["delivery_note", "label"], notifications=3, valuation=True, category="critical_stockouts_prevented")]},
    {"id": "E5", "name": "E&O redeploy", "case": "An impeller idle for 26 months at Geismar is wanted at Pasadena: redeploy it instead of buying one.",
     "items": ["IMP-PMP-4X3"], "headline_items": ["IMP-PMP-4X3"], "sap_transactions": ["ME23N", "VL03N", "MB51"], "movements": ["641", "101"], "route": "#/episodes/E5",
     "proof": "MB51 on ST-1002: 641 out of 172A and 101 into 171A; no purchase requisition exists for it.",
     "steps": [_run("IMP-PMP-4X3", "transfer", "Luis Ortega", "Approved, redeploy the idle impeller to P-121", step_counts={"SAP_PO_CREATE": 1, "SAP_GR_101": 1},
                    flags=["EXCESS_OBSOLETE"], category="working_capital_released"),
               {"op": "absent", "name": "no purchase proposed for it", "item": "IMP-PMP-4X3", "type": "requisition", "expect": {"present": False}}]},
    {"id": "E6", "name": "Buy, do not move", "case": "No plant has spare stock and the supplier lead time exceeds the due date: raise a purchase requisition, approved by the buyer.",
     "items": ["PLC-1756-IB16"], "headline_items": ["PLC-1756-IB16"], "sap_transactions": ["ME53N"], "movements": [], "route": "#/episodes/E6",
     "proof": "ME53N shows the new purchase requisition for ST-1005 in plant 1720.",
     "steps": [_run("PLC-1756-IB16", "requisition", "Kevin Doyle", "PR released, expedite with the distributor", step_counts={"SAP_PR_CREATE": 1}, approval_required=True,
                    flags=["LEAD_TIME_EXCEEDS_DUE"])]},
    {"id": "E7", "name": "Approval threshold", "case": "A 4-drive transfer worth $9,600 needs a human (over $5,000); a $144.50 gasket move is auto-approved by policy and policy may not auto-approve the large one.",
     "items": ["VFD-ACS580-15", "GSK-SPW-150"], "headline_items": ["VFD-ACS580-15", "GSK-SPW-150"], "sap_transactions": ["MB51"], "movements": ["311"], "route": "#/episodes/E7",
     "proof": "MB51 on ST-1006 (human approved) and ST-1007 (policy approved), both movement 311.",
     "steps": [{"op": "policy_refused", "name": "policy cannot approve the $9,600 transfer", "item": "VFD-ACS580-15", "type": "transfer", "expect": {"refused": True}},
               _run("VFD-ACS580-15", "transfer", "Marcus Bell", "Approved, CT-4 turnaround", step_counts={"SAP_311": 1}, approval_required=True),
               {"op": "auto", "name": "policy auto-approves the small gasket move", "expect": {"executed_items": ["GSK-SPW-150"]}}]},
    {"id": "E8", "name": "In-transit coverage", "case": "Satellite looks short but 6 filter elements are already shipped to it: no new transfer is proposed, only an information card.",
     "items": ["FLT-HYD-10M"], "headline_items": ["FLT-HYD-10M"], "sap_transactions": ["MMBE"], "movements": [], "route": "#/episodes/E8",
     "proof": "MMBE on ST-1008 shows SAP already counts the shipped quantity at 171B; no new document.",
     "steps": [{"op": "absent", "name": "no transfer for the covered position", "item": "FLT-HYD-10M", "type": "transfer", "expect": {"present": False}},
               {"op": "present", "name": "information card is shown", "item": "FLT-HYD-10M", "type": "covered_by_in_transit", "expect": {"present": True, "actionable": False}}]},
    {"id": "E9", "name": "Drift blocks execution, then reconcile", "case": "Maximo counts 5 valves at Main Stores, SAP shows 3: the agent proposes no movement for that record until the controller approves the one adjustment that closes the gap.",
     "items": ["VLV-BALL-2"], "headline_items": ["VLV-BALL-2"], "sap_transactions": ["MB51", "MMBE"], "movements": ["561"], "route": "#/episodes/E9",
     "proof": "MMBE on ST-1009 shows 5 at 171A after the reconcile; MB51 shows the 561 posted by the agent.",
     "steps": [{"op": "absent", "name": "no movement is proposed while systems disagree", "item": "VLV-BALL-2", "type": "transfer", "expect": {"present": False}},
               _run("VLV-BALL-2", "reconciliation_drift", "Elaine Cho", "Cycle count confirms the Maximo balance", step_counts={"SAP_561": 1}, approval_required=True),
               {"op": "rescan", "name": "rescan finds no drift", "expect": {}},
               {"op": "absent", "name": "the drift card is gone", "item": "VLV-BALL-2", "type": "reconciliation_drift", "expect": {"present": False}}]},
    {"id": "E10", "name": "Safety: reject, compensate, replay", "case": "A rejection with a reason; a Maximo failure after the SAP posting triggers compensation (312, then 102/642); a retry succeeds; replaying the executed proposal posts nothing twice.",
     "items": ["COUP-GRID-1060", "BRG-6204", "SEAL-3300"], "headline_items": ["BRG-6204", "SEAL-3300"], "sap_transactions": ["MB51"], "movements": ["311", "312", "641", "101", "102", "642"],
     "route": "#/episodes/E10", "proof": "MB51 on ST-1011 shows 311 then its 312 reversal; MB51 on SP005 shows 641/101 then 102/642, then the clean retry.",
     "steps": [{"op": "reject", "name": "reject with a reason", "item": "COUP-GRID-1060", "type": "transfer", "actor": "Luis Ortega", "reason": "Rejected: hold for MOC-4471 review", "expect": {"status": "rejected"}},
               {"op": "fault", "name": "arm the demo fault (complete)", "fault": "complete", "expect": {"armed": "complete"}},
               {"op": "run", "name": "311 then Maximo failure then 312", "item": "BRG-6204", "type": "transfer", "actor": "Luis Ortega", "comment": "Approved",
                "expect": {"status": "compensated", "compensated": ["SAP_REVERSE_311"]}},
               {"op": "fault", "name": "arm the demo fault again (complete)", "fault": "complete", "expect": {"armed": "complete"}},
               {"op": "run", "name": "STO then Maximo failure then 102 and 642", "item": "SEAL-3300", "type": "transfer", "actor": "Marcus Bell", "comment": "Approved, outage window Thu 06:00",
                "expect": {"status": "compensated", "compensated": ["SAP_REVERSE_101", "SAP_REVERSE_641"]}},
               {"op": "retry", "name": "retry after compensation succeeds with a new attempt", "of": "transfer SEAL-3300", "actor": "Marcus Bell", "expect": {"status": "executed", "attempt": 2}},
               {"op": "replay", "name": "replay is refused and posts nothing", "of": "transfer SEAL-3300", "actor": "Marcus Bell", "expect": {"refused": True, "no_new_steps": True}}]},
    {"id": "E11", "name": "Valuation price difference", "case": "The same part is valued differently at the two plants, so a cross-plant move changes stock value: out of Pasadena at one price, into Geismar at another; the plant controller is copied.",
     "items": ["IMP-PMP-4X3"], "headline_items": ["IMP-PMP-4X3"], "sap_transactions": ["MM03", "MB51", "MMBE"], "movements": ["641", "101"], "route": "#/episodes/E11",
     "proof": "MM03 Accounting view of ST-1002 shows different standard prices in 1710 and 1720; MB51 amounts differ between the 641 and 101.",
     "steps": [{"op": "valuation_factor", "name": "plant 1720 prices 6% higher (mock mapping; real SAP reads MBEW)", "factor": {"1720": 1.06}, "expect": {}},
               _run("IMP-PMP-4X3", "transfer", "Luis Ortega", "Approved, price difference noted for the controller",
                    transfer_plants=["1710", "1720"], valuation=True, price_difference_nonzero=True, controller_copied=True)]},
]
BY_ID = {e["id"]: e for e in EPISODES}


def get(eid):
    return BY_ID[eid]


def real_materials(eid, path=None):
    with open(path or os.path.join(LAB, "config", "material_map.json"), encoding="utf-8") as f:
        real = json.load(f)["real_map"]
    return {i: real[i] for i in BY_ID[eid]["items"]}


def summary():
    return [{k: e[k] for k in ("id", "name", "case", "items", "sap_transactions", "movements", "route", "proof")} | {"materials": real_materials(e["id"])} for e in EPISODES]
