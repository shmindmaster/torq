"""Which compensation steps undo which forward steps, and what a recorded compensation left behind.

One mapping shared by the job view (agent/job.py) and the mission-control model (console/live/model.py), so both read a
compensation the same way. Codes match what agent/executor.py records."""

# Forward step code -> compensation step codes the executor records when it unwinds that step.
UNDO = {
    "SAP_PO_CREATE": ("SAP_PO_DELETE",),
    "SAP_DELIVERY": ("SAP_DELIVERY_NOTE",),  # the delivery is not deleted: the executor records it as left open
    "SAP_GI_641": ("SAP_REVERSE_641",),
    "SAP_GR_101": ("SAP_REVERSE_101",),
    "SAP_647": ("SAP_REVERSE_647",),
    "SAP_311": ("SAP_REVERSE_311",),
    "SAP_561": ("SAP_REVERSE_561",),
    "SAP_562": ("SAP_REVERSE_562",),
    "SAP_309": ("SAP_REVERSE_309",),
    "MX_INVUSE_CREATE": ("MX_INVUSE_CANCEL", "MX_REVERSE_TRANSFER"),
    "MX_INVUSE_COMPLETE": ("MX_REVERSE_TRANSFER",),
    "MX_ADJUST": ("MX_ADJUST_BACK",),
    "MX_ITEM_PENDOBS": ("MX_ITEM_ACTIVE",),
}


def undo_codes(*forward_codes):
    """Compensation codes for a group of forward codes, in order, without repeats."""
    out = []
    for code in forward_codes:
        for u in UNDO.get(code, ()):
            if u not in out:
                out.append(u)
    return out


def outcome(status, doc):
    """What one recorded compensation step left behind: unwind_failed | left_open | reversed.

    A compensation whose document type says "left open" (the outbound delivery) did not undo anything: the document is still
    live in SAP and needs manual cleanup."""
    if status == "failed":
        return "unwind_failed"
    if "left open" in str((doc or {}).get("type", "")).lower():
        return "left_open"
    return "reversed"
