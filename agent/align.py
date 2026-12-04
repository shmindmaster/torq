"""Per-episode reset of SAP stock to the scenario (used by sap_align.py).

The mock Maximo is the scenario's source of truth (restart it, or POST /api/reset, to get the starting balances back). This module computes, for the items of
one episode (or every mapped item), the difference between each SAP unrestricted-stock quantity and the quantity it should have, and posts one 561 (add) or 562
(remove) per difference. Dry run by default: nothing is posted unless run(..., execute=True). Stock SAP holds in other forms (in transit, quality inspection,
blocked) cannot be aligned by a 561/562 and is reported with the movement it would need."""
from . import episodes

PLANTED_DRIFT = {("VLV-BALL-2", "CENTRAL"): 2}  # E9: SAP deliberately holds this much less than Maximo
NEEDS = {"stock in transit": "a 101 goods receipt against the open STO (or reverse the 641 with a 642)",
         "quality inspection": "a 321 transfer posting out of quality inspection",
         "blocked": "a 344 transfer posting out of blocked stock",
         "returns blocked": "a 124/453 posting from returns blocked stock"}


def _items(cfg, eid):
    if eid in (None, "all"):
        return sorted(i for i in cfg.material_map)
    return list(episodes.get(eid)["items"])


def real_other_stock(sap):
    """Non-unrestricted stock per material from MARD/MARC (real SAP only; the mock holds only unrestricted stock)."""
    rows = getattr(sap, "_rows", None)
    if not rows:
        return lambda material: []

    def read(material):
        out = []
        for r in rows("MARD", ["WERKS", "LGORT", "INSME", "SPEME", "RETME"], f"MATNR = '{material}'", 50):
            for k, kind in (("INSME", "quality inspection"), ("SPEME", "blocked"), ("RETME", "returns blocked")):
                q = sap._num(r[k]) if hasattr(sap, "_num") else float(r[k] or 0)
                if q:
                    out.append({"material": material, "kind": kind, "qty": q, "where": f"{r['WERKS']}/{r['LGORT']}"})
        for r in rows("MARC", ["WERKS", "UMLMC"], f"MATNR = '{material}'", 10):
            q = sap._num(r["UMLMC"]) if hasattr(sap, "_num") else float(r["UMLMC"] or 0)
            if q:
                out.append({"material": material, "kind": "stock in transit", "qty": q, "where": r["WERKS"]})
        return out
    return read


def plan(cfg, sap, mx, eid=None, other_stock=None):
    items = set(_items(cfg, eid))
    inbound = {}
    for u in mx.query("mxapiinvuse", where='status="SHIPPED"'):
        for ln in u.get("invuseline", []):
            k = (ln["itemnum"], ln["tostoreloc"])
            inbound[k] = inbound.get(k, 0.0) + float(ln["quantity"])
    diffs = []
    for r in mx.query("mxapiinventory", select="itemnum,siteid,location,curbaltotal,curbal"):
        item, sr = r.get("itemnum"), r.get("location")
        if item not in items or sr not in cfg.by_sr:
            continue
        loc, mat = cfg.loc(sr), cfg.material(item)
        mxq = float(r.get("curbaltotal", r.get("curbal", 0)) or 0) + inbound.get((item, sr), 0.0)
        target = mxq - PLANTED_DRIFT.get((item, sr), 0)
        sq = sum(float(x["MatlWrhsStkQtyInMatBaseUnit"]) for x in sap.stock(mat, loc["plant"], loc["sloc"]))
        if abs(target - sq) > 1e-9:
            d = target - sq
            diffs.append({"item": item, "material": mat, "plant": loc["plant"], "sloc": loc["sloc"], "maximo": mxq, "sap": sq, "target": target,
                          "movement": "561" if d > 0 else "562", "qty": abs(d), "uom": cfg.uom(item)})
    reader = other_stock or real_other_stock(sap)
    un = []
    for item in sorted(items):
        for o in reader(cfg.material(item)):
            un.append({**o, "item": item, "needs": NEEDS.get(o["kind"], "a manual SAP posting")})
    return {"episode": eid or "all", "diffs": sorted(diffs, key=lambda d: (d["item"], d["sloc"])), "unalignable": un}


def run(cfg, sap, mx, eid=None, execute=False, other_stock=None):
    pl = plan(cfg, sap, mx, eid, other_stock)
    posted = []
    if execute:
        for d in pl["diffs"]:
            num, year = sap.post_matdoc("05", d["movement"], d["material"], d["plant"], d["sloc"], d["qty"], d["uom"], "LAB-ALIGN", "Align SAP to scenario")
            posted.append({"item": d["item"], "movement": d["movement"], "qty": d["qty"], "doc": f"{num}/{year}"})
    return {"plan": pl, "executed": bool(execute), "posted": posted}
