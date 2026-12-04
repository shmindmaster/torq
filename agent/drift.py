"""Reconciliation drift view: SAP vs Maximo balances per material and storeroom, with linked evidence. Pure, read-only.

build() takes a Snapshot (already read from both systems), the Config, the stored proposals and the audit rows, and returns the
/api/drift body. It does no I/O and never calls SAP or Maximo."""

EVIDENCE_LIMIT = 20  # audit entries kept per row; "omitted" carries the rest (bounds payload size, not a business rule)
TERMINAL = ("executed", "rejected")


def _row(item, storeroom, snap, cfg, tol):
    """Quantities, difference and drift flag for one Maximo inventory record. Same predicate as analysis.analyze drift detection."""
    v = snap.inv[(item, storeroom)]
    total = v["curbal"] + v["in_transit"]
    sap = v["sap_qty"]
    diff = None if sap is None else sap - total
    loc = cfg.loc(storeroom)
    return {"itemnum": item, "description": snap.items.get(item, {}).get("description", ""),
            "site": loc["site"], "storeroom": storeroom, "plant": loc["plant"], "sloc": loc["sloc"],
            "maximo": {"curbal": v["curbal"], "in_transit": v["in_transit"], "total": total},
            "sap_qty": sap, "difference": diff, "drift": diff is not None and abs(diff) > tol}


def _touches(p, item, storeroom):
    return p.get("item") == item and storeroom in ((p.get("to") or {}).get("storeroom"), (p.get("from") or {}).get("storeroom"))


def _evidence(item, storeroom, proposals, audit_rows):
    """Proposals touching the item at the storeroom and the linked non-http audit entries, newest first, capped."""
    props = [p for p in proposals if _touches(p, item, storeroom)]
    ids = {p["id"] for p in props}
    linked = [r for r in audit_rows if r.get("event") != "http" and (r.get("proposal") in ids or r.get("item") == item)]
    linked.sort(key=lambda r: r.get("ts") or "", reverse=True)
    return {"proposals": [{"id": p["id"], "type": p.get("type"), "status": p.get("status"),
                           "finished_at": (p.get("execution") or {}).get("finished_at")} for p in props],
            "audit": [{k: r.get(k) for k in ("ts", "event", "actor", "proposal", "run")} for r in linked[:EVIDENCE_LIMIT]],
            "omitted": max(0, len(linked) - EVIDENCE_LIMIT)}


def _open_drift(item, storeroom, proposals):
    for p in proposals:
        if p.get("type") == "reconciliation_drift" and p.get("status") not in TERMINAL and _touches(p, item, storeroom):
            return {"id": p["id"], "status": p["status"]}
    return None


def finish(rows):
    """Sort (drift first by abs(difference) desc, then itemnum; the rest by itemnum) and count. Returns (rows, summary)."""
    rows = sorted(rows, key=lambda r: (0, -abs(r["difference"]), r["itemnum"], r["storeroom"]) if r["drift"] else (1, 0, r["itemnum"], r["storeroom"]))
    absent = sum(1 for r in rows if r["sap_qty"] is None)
    drift = sum(1 for r in rows if r["drift"])
    return rows, {"compared": len(rows), "in_agreement": len(rows) - absent - drift, "drift": drift, "sap_absent": absent}


def build(snap, cfg, proposals, audit_rows):
    tol = cfg.policy["reconcile_tolerance"]
    rows = []
    for item, sr in snap.inv:
        r = _row(item, sr, snap, cfg, tol)
        r["open_proposal"] = _open_drift(item, sr, proposals)
        r["evidence"] = _evidence(item, sr, proposals, audit_rows)
        rows.append(r)
    rows, summary = finish(rows)
    return {"as_of": str(snap.today), "tolerance": tol, "rows": rows, "summary": summary}
