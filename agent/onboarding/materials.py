"""Wizard step 4: map Maximo items to SAP materials, by import or by automatic matching, with a match-rate report.

Order of evidence for each item, first hit wins:
  import      a row from the pasted or uploaded item,material list (checked against the materials SAP knows)
  configured  the entry already in config/material_map.json (checked the same way)
  exact       the item number is also an SAP material number
  normalized  the numbers are equal after removing punctuation and spacing and ignoring case
An item with none of these is unmatched and is listed with the reason. Nothing is fuzzy-matched: a wrong material number would post stock to the wrong part."""
import csv
import io
import re

METHOD_CONFIDENCE = {"import": 1.0, "configured": 1.0, "exact": 1.0, "normalized": 0.95}


def _norm(s):
    return re.sub(r"[^A-Z0-9]", "", str(s).upper())


def parse_import(text):
    """Parse an `item,material` list (optional header row). Returns ({item: material}, [error strings])."""
    rows, errors = {}, []
    for n, rec in enumerate(csv.reader(io.StringIO(str(text or ""))), 1):
        rec = [c.strip() for c in rec]
        if not any(rec):
            continue
        if n == 1 and rec[0].lower() in ("item", "itemnum", "item number", "maximo item"):
            continue
        if len(rec) < 2 or not rec[0] or not rec[1]:
            errors.append(f"Line {n}: expected 'item,material', got '{','.join(rec)}'")
            continue
        rows[rec[0]] = rec[1]
    return rows, errors


def match(items, sap_materials, current_map, imported=None):
    """items: [{itemnum, description}]; sap_materials: set of material numbers SAP knows; current_map: {item: material or {material: ..}}."""
    imported = imported or {}
    by_norm = {}
    for m in sorted(sap_materials):
        by_norm.setdefault(_norm(m), m)
    rows = []
    for it in items:
        item = it["itemnum"]
        material, method, note = None, "none", "No SAP material with this number"

        def known(m, source):
            nonlocal material, method, note
            if m in sap_materials:
                material, method, note = m, source, ""
                return True
            note = f"{source} entry {m} is not a material SAP knows"
            return False
        configured = current_map.get(item)
        configured = configured.get("material") if isinstance(configured, dict) else configured
        if item in imported and known(imported[item], "import"):
            pass
        elif item not in imported and configured and known(configured, "configured"):
            pass
        elif item in sap_materials:
            material, method, note = item, "exact", ""
        elif _norm(item) in by_norm:
            material, method, note = by_norm[_norm(item)], "normalized", f"{item} equals {by_norm[_norm(item)]} without punctuation"
        rows.append({"item": item, "description": it.get("description", ""), "material": material, "method": method,
                     "confidence": METHOD_CONFIDENCE.get(method, 0.0), "note": note})
    matched = [r for r in rows if r["material"]]
    by_method = {}
    for r in rows:
        by_method[r["method"]] = by_method.get(r["method"], 0) + 1
    return {"rows": rows, "unmatched": [r for r in rows if not r["material"]],
            "summary": {"total": len(rows), "matched": len(matched), "match_rate": round(len(matched) / len(rows), 4) if rows else 0.0, "by_method": by_method},
            "material_map": {r["item"]: r["material"] for r in matched if r["material"] != r["item"]},
            "full_map": {r["item"]: r["material"] for r in matched}}
