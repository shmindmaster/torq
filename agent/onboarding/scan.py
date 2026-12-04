"""Wizard step 6: the first scan, in dry run, with the draft configuration applied.

Reads both systems, runs the same detection the agent runs every day, and summarises what it found and what it would be worth. It writes no
proposal, posts nothing to SAP or Maximo, and leaves one audit entry with the counts. The projected value is the recommended value of the proposals
(the Value view's "recommended" column), never an executed outcome."""
from .. import value
from ..analysis import Snapshot, analyze, find_clusters, is_eo
from . import draft as draft_rules
from . import probe
from .draft import DraftError  # noqa: F401  (re-exported for callers)

TOP = 6


def _findings(snap, res, cfg):
    clusters = find_clusters(snap)
    confirmed = [c for c in clusters if c["kind"] == "confirmed"]
    eo_cells = [v for v in snap.inv.values() if is_eo(v, cfg.policy)]
    drift_items = sorted(i for i, fl in res["flags"].items() if "DRIFT" in fl)
    props = res["proposals"]
    return {
        "duplicates": {"clusters": len(confirmed), "review": len(clusters) - len(confirmed), "duplicate_items": sum(len(c["retire"]) for c in confirmed),
                       "value": round(sum(c["duplicate_value"] for c in confirmed), 2)},
        "shortages": {"short_positions": sum(1 for s in res["cells"].values() if s == "short"),
                      "transfers": sum(1 for p in props if p["type"] == "transfer"), "requisitions": sum(1 for p in props if p["type"] == "requisition"),
                      "covered_by_in_transit": sum(1 for p in props if p["type"] == "covered_by_in_transit")},
        "eo": {"items": len({v["itemnum"] for v in eo_cells}), "positions": len(eo_cells), "value": round(sum(v["curbal"] * v["unit_cost"] for v in eo_cells), 2),
               "idle_months": cfg.policy["eo_idle_months"]},
        "drift": {"items": len(drift_items), "list": drift_items},
    }


def _projected(props):
    cats = value.compute(props)["categories"]
    rows = [{"key": k, "label": c["label"], "count": c["recommended"]["count"], "value": c["recommended"]["value"]} for k, c in cats.items()]
    spend = [p for p in props if p["type"] == "requisition"]
    return {"categories": rows, "total": round(sum(r["value"] for r in rows), 2),
            "requisition_spend": {"count": len(spend), "value": round(sum(float(p.get("value") or 0) for p in spend), 2)},
            "basis": "Recommended value of the proposals found, per the Value view's four categories. Nothing here is an executed outcome."}


def first_scan(orch, draft, actor=None):
    """Dry-run scan of the systems named in `draft`, applying its mapping, policy and material map. Raises DraftError for an invalid draft."""
    cfg = draft_rules.build_config(orch.cfg, draft)
    sap, mx = probe.clients(cfg)
    snap = Snapshot(cfg, mx, sap)
    res = analyze(snap, cfg)
    props = res["proposals"]
    by_type = {}
    for p in props:
        by_type[p["type"]] = by_type.get(p["type"], 0) + 1
    out = {"dry_run": True, "as_of": str(snap.today), "items": len(snap.items), "positions": len(snap.inv), "findings": _findings(snap, res, cfg),
           "projected_value": _projected(props), "proposals": {"total": len(props), "by_type": by_type},
           "top": [{"item": p["item"], "type": p["type"], "summary": p["summary"], "value": p.get("value"), "risk": p["risk"]["score"]}
                   for p in sorted(props, key=lambda p: -p["risk"]["score"])[:TOP]],
           "systems": {"sap": cfg.sap_base, "maximo": cfg.maximo_base}}
    orch.audit.log("onboarding_first_scan", actor=actor, dry_run=True, proposals=out["proposals"], findings=out["findings"],
                   projected_total=out["projected_value"]["total"], sap=cfg.sap_base, maximo=cfg.maximo_base)
    return out
