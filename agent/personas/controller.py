"""Controller view (Elaine Cho, Plant Controller): the valuation impact of every executed move and the value released and avoided in the period, each move linked
to the SAP material documents the executor posted.

Counting rules are the Value record's (agent/value.py): a move is an outcome only when its status is executed and its own reconciliation passed. Released
= working capital released (excess and obsolete stock put to use) plus duplicate value consolidated (stock value moved onto the surviving material number).
Avoided = purchases avoided plus critical stockouts prevented (stock moved instead of bought, quantity x unit cost). The valuation of a transfer is what the
fulfilment pack stored: quantity x price at the sending and the receiving plant, from SAP (MBEW) when it can be read, otherwise Maximo unit cost scaled by the
plant's valuation factor; every row names its source. A merge shows the value of the duplicates moved onto the survivor at the duplicates' and the survivor's price."""
import datetime as dt

from .. import value
from ..orchestrator import AgentError
from . import common

PERIODS = ("mtd", "last30", "all")
RELEASED = ("working_capital_released", "duplicate_value_consolidated")
AVOIDED = ("purchases_avoided", "critical_stockouts_prevented")
KIND = {"sto": "STO transfer (UB, 641, 101)", "transfer_311": "Storage-location transfer (311)", "merge": "Item merge (309)"}


def _period(key, today):
    if key not in PERIODS:
        raise AgentError(f"Unknown period {key!r}: use one of {', '.join(PERIODS)}")
    if key == "mtd":
        return {"key": key, "from": today.replace(day=1), "to": today, "label": f"{today.strftime('%B %Y')}, month to date"}
    if key == "last30":
        return {"key": key, "from": today - dt.timedelta(days=30), "to": today, "label": "Last 30 days"}
    return {"key": key, "from": None, "to": today, "label": "All executed moves"}


def _docs(p):
    """Every document the executor stored for the proposal, in posting order, with the system that issued it."""
    out = []
    for s in (p.get("execution") or {}).get("steps", []):
        d = s.get("doc")
        if d and s.get("status") == "ok" and s.get("system") in ("SAP", "MAXIMO") and not d["type"].startswith(("ITEM", "INVENTORY")):
            out.append({"system": s["system"], "type": d["type"], "number": d["number"], "year": d.get("year"), "step": s["step"]})
    return out


def _transfer_valuation(p):
    v = p.get("valuation")
    if not v:
        price = float(p.get("unit_cost") or 0)
        out = round(price * p["qty"], 2)
        return {"unit_price_from": price, "unit_price_to": price, "value_out": out, "value_in": out, "price_difference": 0.0, "source": "Maximo unit cost x quantity", "note": ""}
    return {"unit_price_from": v["from"]["price"], "unit_price_to": v["to"]["price"], "value_out": v["value_out"], "value_in": v["value_in"], "price_difference": v["price_difference"],
            "source": v["source"], "note": v.get("note", "")}


def _merge_valuation(p):
    mv = p.get("merge_valuation") or {}
    value_in = round(sum(l["qty"] * l["to_price"] for l in mv.get("lines", [])), 2)
    out = float(mv.get("value_consolidated", p["value"]))
    return {"unit_price_from": None, "unit_price_to": None, "value_out": out, "value_in": value_in, "price_difference": round(value_in - out, 2),
            "source": "Duplicates' unit cost x quantity moved, survivor's unit cost x quantity received", "note": mv.get("note", "")}


def _move(orch, p, who):
    prof = orch.cfg.profile
    merge = p["type"] == "duplicate_item"
    kind = "merge" if merge else "sto" if p["scope"] == "cross_plant" else "transfer_311"
    docs = _docs(p)
    cat = value.classify(p)
    return {"proposal": p["id"], "kind": kind, "kind_text": KIND[kind], "item": p["item"], "description": p["description"], "qty": p["qty"], "uom": p["uom"],
            "from_place": ", ".join(p["merge"]["retire"]) + " (retired)" if merge else common.place(prof, p["from"]),
            "to_place": f"{p['item']} (survivor)" if merge else common.place(prof, p["to"]), "executed_on": str(common.executed_on(p)), "executed_by": who.get(p["id"], ""),
            "category": cat, "category_label": next((c[1] for c in value.CATEGORIES if c[0] == cat), ""), "counted": value.is_outcome(p), "counted_value": round(value.counted_value(p), 2),
            "valuation": _merge_valuation(p) if merge else _transfer_valuation(p), "sap_docs": [d for d in docs if d["system"] == "SAP"], "maximo_docs": [d for d in docs if d["system"] == "MAXIMO"],
            "links": {"proposal": f"#/proposal/{p['id']}", "audit": f"#/audit/{p['id']}"}}


def view(orch, person_ref="Elaine Cho", period="mtd"):
    person = common.get_person(orch.cfg.profile, person_ref, "plant_controller")
    today = orch.cfg.today
    per = _period(period, today)
    who = {r["proposal"]: r["actor"] for r in orch.audit.read(10 ** 7, event="execution_started") if r.get("dry_run") is False}
    inside = [p for p in common.proposals(orch) if p["type"] in ("transfer", "duplicate_item") and (d := common.executed_on(p)) is not None and (per["from"] is None or per["from"] <= d <= per["to"])]
    inside.sort(key=lambda p: (p["execution"]["finished_at"], p["id"]), reverse=True)
    record = value.compute(inside)
    cats = [{"key": k, "label": c["label"], "definition": c["definition"], "executed": c["executed"], "recommended": c["recommended"],
             "group": "released" if k in RELEASED else "avoided"} for k, c in record["categories"].items()]

    def total(keys):
        rows = [record["categories"][k]["executed"] for k in keys]
        return {"count": sum(r["count"] for r in rows), "value": round(sum(r["value"] for r in rows), 2)}
    moves = [_move(orch, p, who) for p in inside]
    counted = [m for m in moves if m["counted"]]
    return {"person": person, "as_of": str(today), "period": {**per, "from": str(per["from"]) if per["from"] else None, "to": str(per["to"])},
            "kpis": {"released": total(RELEASED), "avoided": total(AVOIDED), "moves": len(moves), "value_moved": round(sum(m["valuation"]["value_out"] for m in counted), 2),
                     "price_difference": round(sum(m["valuation"]["price_difference"] for m in counted), 2)},
            "categories": cats, "moves": moves, "basis": record["basis"]}
