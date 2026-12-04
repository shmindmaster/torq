"""The vocabulary of a workflow: node types, what each may carry, which edge conditions are legal out of each type, and the action catalog.
Single source for the validator, the simulator and the console editor (served by /api/workflows/meta)."""

NODE_TYPES = ("trigger", "detect", "gate", "approval", "action", "reconcile", "compensation", "notify")

TRIGGER_KINDS = {
    "scan_schedule": "Scheduled scan of Maximo balances, reservations and work orders plus SAP stock",
    "work_order_created": "A Maximo work order is created or approved and reserves a part",
    "manual": "An operator starts a scan from the console",
    "transfer_completed": "A transfer finished and its fulfilment pack proposed a storage-location rebook",
}

DETECT_RULES = {
    "shortage_net_of_reservations": "Available (current balance minus reservations) is below safety stock, or below the reorder point with a work order inside the lead time",
    "eo_idle": "Stock has not been issued for at least the policy's E&O idle months",
    "duplicate_cluster": "Item masters that describe the same part, with cluster confidence at or above the policy merge threshold",
    "rebook_needed": "A completed transfer left stock in the receiving storage location and the destination plant keeps it in another one",
    "drift": "Maximo and SAP disagree about a record by more than the reconcile tolerance",
}

# Gates are policy gates (they decide who may authorise a write) or routing gates (they only choose a branch).
POLICY_GATE_KINDS = {
    "value_threshold": "Passes when the value is within the approval threshold (params.threshold, default policy.approval_value_threshold)",
    "criticality": "Passes when the criticality is not in the always-approve list (params.levels, default policy.always_approve_criticality)",
    "auto_approve": "Passes only when the whole auto-approve rule in policy.json is met (the same test as the agent's governance)",
    "requisition_policy": "Passes when policy does not force approval of a purchase (policy.requisition_requires_approval is false)",
}
ROUTING_GATE_KINDS = {
    "scope": "Passes when the proposal scope equals params.scope (intra_plant, cross_plant)",
    "flag": "Passes when the proposal carries params.flag",
    "actionable": "Passes when the proposal proposes a write (a source or purchase exists)",
}
GATE_KINDS = {**POLICY_GATE_KINDS, **ROUTING_GATE_KINDS}
AUTHORISING_GATE_KINDS = ("auto_approve",)  # the policy gate that can stand in for a human approval

# action -> catalog entry. Reversal is what the executor does to undo the action (README, "Safety").
ACTIONS = {
    "sap_311": {"system": "SAP", "title": "SAP 311 storage-location transfer", "types": ["transfer", "rebook"],
                "reversal": "SAP 312 (cancel the 311 material document)", "automatic_reversal": True,
                "steps": ["SAP_311"], "plan": "Material document 311 through OData A_MaterialDocumentHeader (CSRF flow, XBLNR idempotency key)"},
    "sap_sto": {"system": "SAP", "title": "SAP STO two-step (UB, 641, 101)", "types": ["transfer"],
                "reversal": "Cancel receipt 102, reverse issue 642, delete the PO item", "automatic_reversal": True,
                "steps": ["SAP_PO_CREATE", "SAP_DELIVERY", "SAP_GI_641", "SAP_GR_101", "SAP_647"],
                "plan": "PO type UB, outbound delivery, goods issue 641, goods receipt 101 (policy sto_mode one_step posts 647 instead)"},
    "sap_309": {"system": "SAP", "title": "SAP 309 material-to-material", "types": ["duplicate_item"],
                "reversal": "SAP 310 (reverse the 309 material document)", "automatic_reversal": True,
                "steps": ["SAP_309"], "plan": "One 309 per plant and storage location, moving each duplicate onto the survivor"},
    "sap_pr": {"system": "SAP", "title": "SAP purchase requisition", "types": ["requisition"],
               "reversal": "Set the deletion indicator on the requisition item (manual: the executor has no automatic PR reversal)", "automatic_reversal": False,
               "steps": ["SAP_PR_CREATE"], "plan": "BAPI_REQUISITION_CREATE with commit; SAP is the procurement system of record"},
    "maximo_transfer": {"system": "MAXIMO", "title": "Maximo INVUSE transfer", "types": ["transfer"],
                        "reversal": "Cancel the INVUSE, or a reverse transfer once it is COMPLETE", "automatic_reversal": True,
                        "steps": ["MX_INVUSE_CREATE", "MX_REUSE", "MX_INVUSE_COMPLETE"], "plan": "POST mxapiinvuse TRANSFER (ENTERED), then status COMPLETE"},
    "maximo_adjust": {"system": "MAXIMO", "title": "Maximo balance adjustment", "types": ["duplicate_item"],
                      "reversal": "Restore the adjusted quantity on both items", "automatic_reversal": True,
                      "steps": ["MX_ADJUST"], "plan": "Current balance moves from the duplicate item to the survivor (mxapiinventory)"},
    "maximo_item_status": {"system": "MAXIMO", "title": "Maximo item status", "types": ["duplicate_item"],
                           "reversal": "Set the item back to ACTIVE", "automatic_reversal": True,
                           "steps": ["MX_ITEM_PENDOBS"], "plan": "Duplicate item ACTIVE to PENDOBS, kept for history"},
}

NOTIFY_TEMPLATES = {
    "transfer_completed": "The move is posted and reconciled in both systems",
    "approval_rejected": "The approver declined the proposal",
    "execution_failed": "A leg failed and was reversed, or needs manual cleanup",
    "requisition_raised": "A purchase requisition was created",
    "merge_completed": "Duplicate items were merged onto the survivor",
    "drift_blocked": "SAP and Maximo disagree: movements for this record are blocked",
    "recount_request": "Ask the storeroom to recount the bin before anything moves",
    "eo_review": "Idle stock with no demand: redistribute or dispose, do not rebuy",
    "rebook_completed": "The put-away 311 is posted: relabel the bin",
}

# Only the post-transfer mails (origin warehouse, destination planner, requester) exist in agent/fulfilment.py. Every other draft is planned, not built.
NOTIFY_STATUS = {t: "planned" for t in NOTIFY_TEMPLATES}
NOTIFY_STATUS["transfer_completed"] = "implemented"

# Edge conditions that may leave a node of each type.
CONDITIONS = {
    "trigger": ("always",), "detect": ("match", "no_match"), "gate": ("pass", "fail"), "approval": ("approved", "rejected"),
    "action": ("success", "failure"), "reconcile": ("match", "mismatch"), "compensation": ("always",), "notify": ("always",),
}

WRITE_TYPES = ("action", "compensation")  # nodes that post to a system
GUARD_TYPES = ("approval",)               # plus every gate whose kind is in POLICY_GATE_KINDS
