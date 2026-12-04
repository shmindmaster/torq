"""Wizard step 3: map SAP plants and storage locations to Maximo sites and storerooms, with a suggested match and a confidence for each storeroom.

Deterministic evidence only, each signal reported next to the score:
  site   0.45  the customer profile says this plant belongs to the storeroom's site
  name   0.35  the storeroom name and the storage-location name share a word (0.25 when only a synonym group is shared: main/central/stores)
  stock  0.20  the share of the storeroom's items that SAP holds in that storage location
Confidence is the sum, capped at 1.0. Without site hints from a profile the best possible score is 0.55, which never reads as high. A storage
location is suggested for at most one storeroom."""
import re

SYNONYM_GROUPS = ({"main", "central", "stores", "store", "warehouse", "general"}, {"satellite", "crib", "tool", "tools", "unit", "remote"})
MIN_CONFIDENCE = 0.5
WEIGHTS = {"site": 0.45, "name": 0.35, "stock": 0.20}


def level(confidence):
    return "high" if confidence >= 0.8 else "medium" if confidence >= 0.5 else "low"


def sap_locations(sap):
    """{(plant, sloc): {materials with unrestricted stock records}} read through the SAP stock API."""
    out = {}
    for r in sap.stock():
        out.setdefault((r["Plant"], r["StorageLocation"]), set()).add(r["Material"])
    return out


def maximo_storerooms(maximo):
    """[{site, storeroom, items}] from the inventory records, ordered by site and storeroom."""
    rooms = {}
    for r in maximo.query("mxapiinventory", select="itemnum,siteid,location"):
        rooms.setdefault((r["siteid"], r["location"]), set()).add(r["itemnum"])
    return [{"site": s, "storeroom": sr, "items": items} for (s, sr), items in sorted(rooms.items())]


def _words(text):
    return {w for w in re.split(r"[^a-z0-9]+", str(text).lower()) if w}


def _name_score(storeroom, sloc_name):
    a, b = _words(storeroom), _words(sloc_name)
    if a & b:
        return WEIGHTS["name"], f"shared word '{sorted(a & b)[0]}'"
    for g in SYNONYM_GROUPS:
        if a & g and b & g:
            return 0.25, f"same kind of place ('{sorted(a & g)[0]}' ~ '{sorted(b & g)[0]}')"
    return 0.0, ""


def _score(room, plant, sloc, materials, profile, material_of):
    signals = []
    plants = getattr(profile, "plants", {}) or {}
    p = plants.get(plant) or {}
    if p.get("site") == room["site"]:
        signals.append({"signal": "site", "weight": WEIGHTS["site"], "why": f"profile places plant {plant} at site {room['site']}"})
    sloc_name = (p.get("slocs") or {}).get(sloc, "")
    w, why = _name_score(room["storeroom"], sloc_name)
    if w:
        signals.append({"signal": "name", "weight": w, "why": f"'{room['storeroom']}' and '{sloc_name}': {why}"})
    items = room["items"]
    if items:
        held = sum(1 for i in items if material_of(i) in materials)
        if held:
            signals.append({"signal": "stock", "weight": round(WEIGHTS["stock"] * held / len(items), 3), "why": f"SAP holds {held} of this storeroom's {len(items)} items in {plant}/{sloc}"})
    return round(min(1.0, sum(s["weight"] for s in signals)), 3), signals


def suggest(storerooms, locations, profile, current, material_of):
    """One row per storeroom: the current mapping if any, the best unclaimed storage location with signals, and up to two alternatives."""
    cur = {(c["site"], c["storeroom"]): c for c in current}
    scored = {}
    for room in storerooms:
        key = (room["site"], room["storeroom"])
        scored[key] = sorted(({"plant": p, "sloc": l, "confidence": c, "level": level(c), "signals": sg}
                              for (p, l), mats in locations.items() for c, sg in [_score(room, p, l, mats, profile, material_of)] if c > 0),
                             key=lambda x: (-x["confidence"], x["plant"], x["sloc"]))
    taken, chosen = set(), {}
    for conf, key, cand in sorted(((c["confidence"], k, c) for k, cs in scored.items() for c in cs), key=lambda t: (-t[0], t[1], t[2]["plant"], t[2]["sloc"])):
        if conf < MIN_CONFIDENCE or key in chosen or (cand["plant"], cand["sloc"]) in taken:
            continue
        chosen[key] = cand
        taken.add((cand["plant"], cand["sloc"]))
    rows = []
    for room in storerooms:
        key = (room["site"], room["storeroom"])
        pick = chosen.get(key)
        now = cur.get(key)
        status = "unmatched" if not pick else "configured" if now and (now["plant"], now["sloc"]) == (pick["plant"], pick["sloc"]) else "suggested"
        rows.append({"site": room["site"], "storeroom": room["storeroom"], "items": len(room["items"]), "current": {"plant": now["plant"], "sloc": now["sloc"]} if now else None,
                     "suggestion": pick, "alternatives": [c for c in scored[key] if c is not pick][:2], "status": status})
    return rows
