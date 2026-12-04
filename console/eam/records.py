"""Builds the four EAM records (work order, inventory, inventory usage transfer, asset) from Maximo REST data, the customer profile and the agent's
proposals. Pure data out: the HTML lives in render.py, the JSON API serves these dicts as they are.

Each builder returns None for a record that does not exist and raises ValueError for an identifier that is not safe to query with."""
from .source import safe

WO_LIFECYCLE = ["WAPPR", "APPR", "WSCH", "INPRG", "COMP", "CLOSE"]
WO_DERIVED_PATHS = {"WAPPR": ["WAPPR"], "APPR": ["WAPPR", "APPR"], "WMATL": ["WAPPR", "APPR", "WMATL"], "WSCH": ["WAPPR", "APPR", "WSCH"],
                    "INPRG": ["WAPPR", "APPR", "WSCH", "INPRG"], "COMP": ["WAPPR", "APPR", "WSCH", "INPRG", "COMP"],
                    "CLOSE": ["WAPPR", "APPR", "WSCH", "INPRG", "COMP", "CLOSE"]}
WO_STATUS_LABEL = {"WAPPR": "Waiting for approval", "APPR": "Approved", "WMATL": "Waiting for material", "WSCH": "Waiting to be scheduled", "INPRG": "In progress",
                   "COMP": "Completed", "CLOSE": "Closed", "CAN": "Cancelled"}
ITEM_STATUS_LABEL = {"ACTIVE": "Active", "PENDOBS": "Pending obsolete", "OBSOLETE": "Obsolete"}
INVUSE_STATUS_LABEL = {"ENTERED": "Entered", "STAGED": "Staged", "SHIPPED": "Shipped, in transit", "COMPLETE": "Complete", "CANCELLED": "Cancelled"}


def _n(x):
    x = float(x or 0)
    return int(x) if x == int(x) else round(x, 3)


def _day(ts):
    return str(ts or "")[:10] or None


# ------------------------------------------------------------------------------------------------ work order
def status_history(raw):
    """Recorded history when Maximo returns WOSTATUS rows; otherwise the lifecycle path to the current status, marked as derived (the mock keeps only the current status)."""
    rows = raw.get("wostatus") or []
    if rows:
        hist = [{"status": r["status"], "label": WO_STATUS_LABEL.get(r["status"], r["status"]), "date": r.get("changedate"), "by": r.get("changeby"), "source": "recorded"} for r in rows]
    else:
        path = WO_DERIVED_PATHS.get(raw.get("status"), [raw.get("status")])
        hist = [{"status": s, "label": WO_STATUS_LABEL.get(s, s), "date": None, "by": None, "source": "derived"} for s in path]
    for h in hist:
        h["current"] = False
    if hist:
        hist[-1]["current"] = True
        if hist[-1]["source"] == "derived" and raw.get("statusdate"):
            hist[-1]["date"] = raw["statusdate"]
    return hist


def _asset_info(eam, tag, site=None):
    a = eam.cfg.profile.assets.get(tag)
    return {"num": tag, "description": a["description"] if a else "", "unit": a["unit"] if a else "", "site": a["site"] if a else site,
            "criticality": a["criticality"] if a else None, "link": f"/eam/asset/{tag}" + (f"?site={a['site'] if a else site}" if (a or site) else "")}


def _proposal_brief(p):
    return {"id": p["id"], "type": p["type"], "status": p["status"], "item": p.get("item"), "summary": p.get("summary", ""), "link": f"/#/proposal/{p['id']}"}


def work_order(eam, wonum, site=None):
    raw = eam.work_order(wonum, site)
    if not raw:
        return None
    inv = {}
    for m in raw.get("wpmaterial", []):
        key = (m["siteid"], m["location"], m["itemnum"])
        if key not in inv:
            rows = eam.mx.query("mxapiinventory", where=f'siteid="{safe(m["siteid"])}" and location="{safe(m["location"])}" and itemnum="{safe(m["itemnum"])}"', page_size=2)
            inv[key] = rows[0] if rows else None
    items = {}
    lines = []
    for m in raw.get("wpmaterial", []):
        row = inv[(m["siteid"], m["location"], m["itemnum"])]
        if m["itemnum"] not in items:
            items[m["itemnum"]] = eam.item(m["itemnum"]) or {}
        cur = _n(row["curbaltotal"]) if row else None
        res = _n(row["reservedqty"]) if row else None
        avail = _n(row["avblbalance"]) if row else None
        if m.get("directreq"):
            coverage = "direct"
        elif row is None:
            coverage = "no_record"
        else:
            coverage = "short" if avail < 0 else "covered"
        lines.append({"item": m["itemnum"], "description": items[m["itemnum"]].get("description", ""), "site": m["siteid"], "storeroom": m["location"], "qty_required": _n(m["itemqty"]),
                      "required_date": _day(m.get("requiredate")), "direct_request": bool(m.get("directreq")), "on_hand": cur, "reserved": res, "available": avail, "coverage": coverage,
                      "shortfall": -avail if coverage == "short" else 0, "item_link": f"/eam/inventory/{m['itemnum']}", "in_transit": _n(row["intransitqty"]) if row else None})
    props = [_proposal_brief(p) for p in eam.proposals() if any(w.get("wonum") == raw["wonum"] for w in (p.get("evidence") or {}).get("work_orders") or []) or (p.get("risk") or {}).get("wonum") == raw["wonum"]]
    asset = _asset_info(eam, raw.get("assetnum"), raw["siteid"]) if raw.get("assetnum") else None
    return {"kind": "workorder", "wonum": raw["wonum"], "site": raw["siteid"], "org": raw.get("orgid"), "description": raw.get("description", ""), "status": raw["status"],
            "status_label": WO_STATUS_LABEL.get(raw["status"], raw["status"]), "priority": raw.get("wopriority"), "worktype": raw.get("worktype"),
            "target_completion": raw.get("targcompdate"), "scheduled_start": raw.get("schedstart"), "asset": asset, "status_history": status_history(raw), "materials": lines,
            "materials_summary": {"lines": len(lines), "short": sum(1 for l in lines if l["coverage"] == "short"), "covered": sum(1 for l in lines if l["coverage"] == "covered")},
            "proposals": props, "link": f"/eam/workorder/{raw['wonum']}?site={raw['siteid']}"}


# ------------------------------------------------------------------------------------------------ inventory
def _merges(eam):
    """Proposed and executed master-data merges: {retired item: info} and {survivor: [retired items]}."""
    retired, survivors = {}, {}
    for p in eam.proposals():
        if p.get("type") != "duplicate_item" or p.get("status") == "rejected":
            continue
        m = p["merge"]
        state = "merged" if p["status"] == "executed" else "proposed"
        for r in m["retire"]:
            retired[r] = {"of": m["survivor"], "state": state, "proposal": p["id"], "proposal_status": p["status"]}
        survivors.setdefault(m["survivor"], []).extend(m["retire"])
    return retired, survivors


def inventory(eam, itemnum):
    item = eam.item(itemnum)
    rows = eam.inventory(itemnum)
    if not item and not rows:
        return None
    retired, survivors = _merges(eam)
    rooms = []
    for r in sorted(rows, key=lambda r: (r["siteid"], r["location"])):
        bins = [{"binnum": b["binnum"], "lotnum": b.get("lotnum") or "", "condition": b.get("conditioncode") or "", "curbal": _n(b["curbal"])} for b in r.get("invbalances", [])]
        rooms.append({"site": r["siteid"], "storeroom": r["location"], "status": r.get("status"), "abc": r.get("abctype"), "curbal": _n(r["curbaltotal"]), "reserved": _n(r["reservedqty"]),
                      "available": _n(r["avblbalance"]), "in_transit": _n(r.get("intransitqty")), "min": _n(r.get("minlevel")), "max": _n(r.get("maxlevel")), "safety": _n(r.get("sstock")),
                      "order_qty": _n(r.get("orderqty")), "lead_days": r.get("deliverytime"), "avg_cost": float(r.get("avgcost") or 0), "last_cost": float(r.get("lastcost") or 0),
                      "vendor": r.get("vendor"), "last_issue": _day(r.get("lastissuedate")), "bins": bins, "value": round(_n(r["curbaltotal"]) * float(r.get("avgcost") or 0), 2)})
    mfr = ((item or {}).get("itemmfr") or [{}])[0]
    status = (item or {}).get("status", "")
    return {"kind": "inventory", "itemnum": itemnum, "description": (item or {}).get("description", ""), "status": status, "status_label": ITEM_STATUS_LABEL.get(status, status),
            "manufacturer": mfr.get("manufacturer", ""), "mpn": mfr.get("modelnum", ""), "uom": (item or {}).get("issueunit", ""), "commodity": (item or {}).get("commodity", ""),
            "commodity_group": (item or {}).get("commoditygroup", ""), "duplicate": retired.get(itemnum), "survivor_of": survivors.get(itemnum, []), "storerooms": rooms,
            "totals": {"curbal": _n(sum(r["curbal"] for r in rooms)), "reserved": _n(sum(r["reserved"] for r in rooms)), "available": _n(sum(r["available"] for r in rooms)),
                       "value": round(sum(r["value"] for r in rooms), 2)}, "link": f"/eam/inventory/{itemnum}"}


# ------------------------------------------------------------------------------------------------ inventory usage (transfer)
def _find_proposal(eam, rec):
    num = rec.get("invusenum")
    best = None
    for p in eam.proposals():
        for s in (p.get("execution") or {}).get("steps", []):
            d = s.get("doc") or {}
            if str(d.get("type", "")).startswith("INVUSE") and str(d.get("number")) == str(num):
                best = p
    if best:
        return best
    desc = str(rec.get("description") or "")
    if desc.startswith("STO-AGENT"):
        ref = desc.split()[-1]
        for p in eam.proposals():
            if p.get("key") and ref.startswith(p["key"]):
                return p
    return None


def _sap_documents(p):
    out = []
    for s in (p.get("execution") or {}).get("steps", []):
        d = s.get("doc") or {}
        if s.get("system") == "SAP" and d.get("number"):
            out.append({"system": "SAP", "type": d["type"], "number": str(d["number"]), "year": d.get("year"), "step": s["step"], "status": s["status"], "ts": s.get("ts"),
                        "reversal": s["status"] == "compensated" or "reversal" in d["type"] or d["type"].endswith("642")})
    return out


def invuse(eam, invusenum):
    raw = eam.invuse(invusenum)
    if not raw:
        return None
    p = _find_proposal(eam, raw)
    lines = [{"n": l.get("invuselinenum"), "item": l["itemnum"], "qty": _n(l["quantity"]), "from_site": raw["siteid"], "from_storeroom": l["fromstoreloc"], "from_bin": l.get("frombin"),
              "to_site": l.get("tositeid", raw["siteid"]), "to_storeroom": l["tostoreloc"], "to_bin": l.get("tobin"), "item_link": f"/eam/inventory/{l['itemnum']}"} for l in raw.get("invuseline", [])]
    ex = (p or {}).get("execution") or {}
    return {"kind": "invuse", "invusenum": raw["invusenum"], "usetype": raw.get("usetype"), "status": raw["status"], "status_label": INVUSE_STATUS_LABEL.get(raw["status"], raw["status"]),
            "site": raw["siteid"], "description": raw.get("description", ""), "status_date": raw.get("statusdate"), "changed_by": raw.get("changeby"), "from_storeroom": raw.get("fromstoreloc"),
            "lines": lines, "cross_site": any(l["to_site"] != l["from_site"] for l in lines), "sap_documents": _sap_documents(p) if p else [],
            "xblnr": f"{p['key']}{ex.get('attempt', 1):02d}" if p and p.get("key") else None,
            "proposal": {**_proposal_brief(p), "execution_status": ex.get("status"), "dry_run": ex.get("dry_run"), "live": f"/live/{p['id']}"} if p else None,
            "link": f"/eam/invuse/{raw['invusenum']}"}


# ------------------------------------------------------------------------------------------------ asset
def asset(eam, tag, site=None):
    safe(tag)
    wos = eam.work_orders_of_asset(tag)
    prof = eam.cfg.profile.assets.get(tag)
    if not wos and not prof:
        return None
    info = _asset_info(eam, tag, site or (wos[0]["siteid"] if wos else None))
    site = info["site"] or (wos[0]["siteid"] if wos else None)
    parts = {}
    for w in wos:
        for m in w.get("wpmaterial", []):
            e = parts.setdefault(m["itemnum"], {"item": m["itemnum"], "work_orders": [], "qty_required": 0})
            e["work_orders"].append(w["wonum"])
            e["qty_required"] += _n(m["itemqty"])
    spare = []
    for itemnum, e in sorted(parts.items()):
        rows = eam.inventory(itemnum)
        it = eam.item(itemnum) or {}
        site_rows = [r for r in rows if r["siteid"] == site]
        spare.append({**e, "qty_required": _n(e["qty_required"]), "description": it.get("description", ""), "item_status": it.get("status", ""), "item_link": f"/eam/inventory/{itemnum}",
                      "abc": (rows[0].get("abctype") if rows else None), "on_hand_site": _n(sum(r["curbaltotal"] for r in site_rows)), "available_site": _n(sum(r["avblbalance"] for r in site_rows)),
                      "available_network": _n(sum(r["avblbalance"] for r in rows))})
    return {"kind": "asset", **info, "site": site, "work_orders": [{"wonum": w["wonum"], "site": w["siteid"], "status": w["status"], "priority": w.get("wopriority"), "description": w.get("description", ""),
                                                                      "target_completion": w.get("targcompdate"), "link": f"/eam/workorder/{w['wonum']}?site={w['siteid']}"} for w in wos],
            "spare_parts": spare, "spare_parts_basis": "Items reserved or requested on this asset's work orders. The mock has no bill of materials."}
