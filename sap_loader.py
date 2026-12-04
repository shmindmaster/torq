#!/usr/bin/env python3
"""Put the lab scenario into a real SAP appliance (or the mock) without creating material masters.

  discover               list materials with stock records in the mapped plants/storage locations (API_MATERIAL_STOCK_SRV)
  map [--no-write]       assign existing FAA demo materials to the synthetic item numbers -> config/material_map.json
                         (identity on the mock; on a real system it prefers materials that exist in both plants and
                         whose current stock does not already exceed the scenario, because 561 can only add stock)
  seed [--execute]       post initial stock with movement 561 (GoodsMovementCode 05) through API_MATERIAL_DOCUMENT_SRV
                         so the hero imbalances exist in SAP. Dry run by default. Re-running posts only the missing delta.

Env: SAP_BASE_URL, SAP_USER, SAP_PASSWORD, SAP_CLIENT, VERIFY_TLS (defaults to the local mock, port 8702).
Plants and storage locations come from config/mapping.json: confirm them in SE16N (T001W, T001L) first.
Run as: python -I sap_loader.py <command>     Mock bare start: run_lab.ps1 -BareSap"""
import argparse
import datetime as dt
import json
import os
import sys

LAB = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, LAB)
from agent.clients import MATDOC_SVC, Sap  # noqa: E402
from agent.config import Config, load_json  # noqa: E402
from agent.store import Audit  # noqa: E402

PRIORITY = ["SEAL-3300", "IMP-PMP-4X3", "PLC-1756-IB16", "COUP-GRID-1060"]  # need the material in both plants


def connect(cfg):
    return Sap(cfg, Audit(os.path.join(cfg.runtime_dir, "loader_audit.jsonl")))


def discover(sap, cfg):
    """{material: {"uom": u, "loc": {(plant, sloc): qty}}} over the mapped storage locations."""
    out = {}
    for s in cfg.storerooms:
        for r in sap.stock(plant=s["plant"], sloc=s["sloc"]):
            m = out.setdefault(r["Material"], {"uom": r.get("MaterialBaseUnit") or "EA", "loc": {}})
            m["loc"][(s["plant"], s["sloc"])] = m["loc"].get((s["plant"], s["sloc"]), 0.0) + float(r["MatlWrhsStkQtyInMatBaseUnit"])
    return out


def targets(data_dir):
    """item -> {(plant, sloc): qty} the scenario needs in SAP."""
    t = {}
    for r in load_json(os.path.join(data_dir, "sap_stock.json")):
        t.setdefault(r["material"], {})[(r["plant"], r["sloc"])] = float(r["qty"])
    return t


def build_map(found, cfg, data_dir):
    want = targets(data_dir)
    plants = sorted({s["plant"] for s in cfg.storerooms})
    items = sorted(want, key=lambda i: (PRIORITY.index(i) if i in PRIORITY else len(PRIORITY), i))
    mapping, used, notes = {}, set(), []
    for item in items:  # pass 1: identity (the mock, or a system where the synthetic numbers exist)
        if item in found:
            mapping[item] = {"material": item, "uom": found[item]["uom"], "note": "identity"}
            used.add(item)

    def score(mat, item):
        f = found[mat]
        in_plants = len({p for (p, _l) in f["loc"]})
        over = sum(1 for k, q in f["loc"].items() if q > want[item].get(k, 0))  # existing stock above the scenario cannot be reduced by 561
        return (-(in_plants >= len(plants)) if item in PRIORITY else 0, over, -in_plants, sum(f["loc"].values()), mat)
    for item in items:
        if item in mapping:
            continue
        free = [m for m in found if m not in used]
        if not free:
            notes.append(f"{item}: no free demo material with stock records; item stays unmapped (SAP side skipped)")
            continue
        best = min(free, key=lambda m: score(m, item))
        f = found[best]
        over = [f"{p}/{l}={q:g}>{want[item].get((p, l), 0):g}" for (p, l), q in f["loc"].items() if q > want[item].get((p, l), 0)]
        mapping[item] = {"material": best, "uom": f["uom"], "plants": sorted({p for (p, _l) in f["loc"]})}
        if over:
            mapping[item]["note"] = "existing stock above the scenario at " + ", ".join(over)
            notes.append(f"{item} -> {best}: " + mapping[item]["note"] + " (561 cannot reduce stock)")
        used.add(best)
    return mapping, notes


def plan_seed(found, cfg, data_dir):
    rows, skipped = [], []
    for item, locs in targets(data_dir).items():
        mat = cfg.material(item)
        if item not in cfg.material_map and cfg.mode("sap") == "real":
            skipped.append(f"{item}: not in material_map.json, run 'map' first")
            continue
        for (plant, sloc), want in sorted(locs.items()):
            cur = found.get(mat, {}).get("loc", {}).get((plant, sloc), 0.0)
            delta = want - cur
            row = {"item": item, "material": mat, "plant": plant, "sloc": sloc, "uom": cfg.uom(item), "current": cur, "target": want, "delta": delta}
            if delta > 0:
                rows.append(row)
            elif delta < 0:
                skipped.append(f"{item}/{mat} {plant}/{sloc}: current {cur:g} is above target {want:g} (561 cannot reduce)")
    return rows, skipped


def post_batches(sap, rows, execute, size=40):
    today = dt.date.today()
    docs = []
    by_plant = {}
    for r in rows:
        by_plant.setdefault(r["plant"], []).append(r)
    for plant, rs in sorted(by_plant.items()):
        for n in range(0, len(rs), size):
            chunk = rs[n:n + size]
            ref = f"LABSEED{plant}{n // size + 1}"[:16]
            payload = {"GoodsMovementCode": "05", "PostingDate": f"{today}T00:00:00", "DocumentDate": f"{today}T00:00:00", "ReferenceDocument": ref,
                       "MaterialDocumentHeaderText": "LAB SEED 561",
                       "to_MaterialDocumentItem": {"results": [{"Material": c["material"], "Plant": plant, "StorageLocation": c["sloc"], "GoodsMovementType": "561",
                                                                "QuantityInEntryUnit": f"{c['delta']:g}", "EntryUnit": c["uom"]} for c in chunk]}}
            if execute:
                d = sap.odata_post(MATDOC_SVC, "A_MaterialDocumentHeader", payload)
                docs.append({"plant": plant, "ref": ref, "items": len(chunk), "MaterialDocument": d["MaterialDocument"], "year": d["MaterialDocumentYear"]})
            else:
                sap.fetch_csrf(MATDOC_SVC)  # proves the write path without posting
                docs.append({"plant": plant, "ref": ref, "items": len(chunk), "would_post": True})
    return docs


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["discover", "map", "seed"])
    ap.add_argument("--execute", action="store_true", help="seed: really post the 561 documents (default: dry run)")
    ap.add_argument("--no-write", action="store_true", help="map: print only")
    ap.add_argument("--map-file", default=os.path.join(LAB, "config", "material_map.json"))
    ap.add_argument("--data-dir", default=os.path.join(LAB, "data"))
    a = ap.parse_args(argv)
    cfg = Config(material_map=load_json(a.map_file).get("map", {}) if os.path.exists(a.map_file) else {})
    sap = connect(cfg)
    print(f"SAP {cfg.mode('sap')}: {cfg.sap_base} (client {cfg.sap_client})")
    found = discover(sap, cfg)
    locs = [(s["plant"], s["sloc"]) for s in cfg.storerooms]
    if a.cmd == "discover":
        print(f"{'Material':<20}{'UoM':<5}" + "".join(f"{p}/{l:<8}" for p, l in locs))
        for m in sorted(found):
            print(f"{m:<20}{found[m]['uom']:<5}" + "".join(f"{found[m]['loc'].get(k, 0):<13g}" for k in locs))
        both = [m for m in found if len({p for (p, _l) in found[m]['loc']}) >= len({p for p, _ in locs})]
        print(f"\n{len(found)} materials with stock records in the mapped locations, {len(both)} present in every mapped plant.")
    elif a.cmd == "map":
        mapping, notes = build_map(found, cfg, a.data_dir)
        for n in notes:
            print("note:", n)
        print(f"mapped {len(mapping)} of {len(targets(a.data_dir))} items")
        if not a.no_write:
            with open(a.map_file, "w", encoding="utf-8") as f:
                json.dump({"_note": "Synthetic item number -> SAP material. Written by sap_loader.py map; edit by hand if you prefer other materials.", "map": mapping}, f, indent=1)
            print("wrote", a.map_file)
    else:
        rows, skipped = plan_seed(found, cfg, a.data_dir)
        print(f"{'Item':<16}{'Material':<18}{'Plant/Sloc':<12}{'Current':>9}{'Target':>9}{'Post 561':>10}")
        for r in rows:
            print(f"{r['item']:<16}{r['material']:<18}{r['plant'] + '/' + r['sloc']:<12}{r['current']:>9g}{r['target']:>9g}{r['delta']:>10g}")
        for s in skipped:
            print("skip:", s)
        docs = post_batches(sap, rows, a.execute) if rows else []
        print(json.dumps(docs, indent=1) if docs else "Nothing to post: SAP already holds at least the scenario stock.")
        if not a.execute and rows:
            print("\nDRY RUN: nothing posted. Re-run with --execute to post.")


if __name__ == "__main__":
    main()
