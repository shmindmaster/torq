#!/usr/bin/env python3
"""Build RFC-bridge job files that load a slice of the synthetic MRO dataset into the REAL SAP S/4HANA lab.

  python -I sap_seed_real.py --phase create [--only ST-1001] --out job_st_create.json
  python -I sap_seed_real.py --phase stock  [--only ST-1001] --out job_st_stock.json
  python -I sap_seed_real.py --map          # rewrite config/material_map.json -> "real_map"

The job JSON is the format of the RFC bridge (calls with fm, structs_in, tables_in, exports, structs_out, tables_out, commit).
Real SAP facts (client 100): plants 1710 (slocs 171A, 171B) and 1720 (sloc 172A), company code 1710, material type ERSA, group YBPM01,
valuation class 3040, price control S. 1710 MRP type VB / controller 001; 1720 MRP type PD / controller WOD. Only MM periods 2026/03-04 are open,
so postings use 20260430. Opening stock = BAPI_GOODSMVT_CREATE GM_CODE 05, movement 561.
SP001-SP006 are never touched (another agent posts live transactions on SP001 and SP005).
"""
import argparse
import json
import os

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "..", "config", "material_map.json")
PSTNG_DATE = "20260430"
# existing demo materials the lab already maps (read-only for this loader)
EXISTING = {"BRG-6205": "SP001", "SEAL-3300": "SP005"}
# synthetic item -> new SAP material. BRG-6310 / BRG-6310-SKF are one duplicate pair (same SKF 6310-2RS1, two material numbers);
# BRG-6205 (SP001) with BRG-6205-B/-FAG/-NSK is the 6205 cluster (the -GEN item is the attribute-only review candidate).
SELECT = ["BLT-B68", "IMP-PMP-4X3", "BRG-6310", "BRG-6310-SKF", "PLC-1756-IB16", "VFD-ACS580-15", "GSK-SPW-150", "FLT-HYD-10M",
          "VLV-BALL-2", "PLC-AI-8", "BRG-6204", "BRG-6206", "BRG-22210", "SEAL-3310", "MTR-5HP-1800", "IMP-PMP-3X2", "VLV-SOL-24",
          "FLT-AIR-220", "COUP-GRID-1060", "CON-3P-40A", "VFD-PF525-10",
          # the 6205 cluster: duplicates of SP001 (BRG-6205), seeded so the 309 merge can run live (ST-1022..ST-1025)
          "BRG-6205-B", "BRG-6205-FAG", "BRG-6205-NSK", "BRG-6205-GEN"]
NEW = {item: f"ST-{1001 + n}" for n, item in enumerate(SELECT)}
PLANTS = {"1710": ["171A", "171B"], "1720": ["172A"]}
MRP = {"1710": ("VB", "001"), "1720": ("PD", "WOD")}


def load(name):
    with open(os.path.join(HERE, name + ".json"), encoding="utf-8") as f:
        return json.load(f)


def x(d):
    return {k: "X" for k in d}


def create_calls(only=None):
    items = {i["itemnum"]: i for i in load("items")}
    sr_plant = {"CENTRAL": "1710", "SATELLITE": "1710", "NASH-MAIN": "1720"}
    bal = {(b["itemnum"], sr_plant[b["storeroom"]]): b for b in load("balances")}
    calls = []
    for item, mat in NEW.items():
        if only and mat != only:
            continue
        it = items[item]
        first = True
        for plant, slocs in PLANTS.items():
            b = bal.get((item, plant))
            vb, ctrl = MRP[plant]
            pd = {"PLANT": plant, "MRP_TYPE": vb, "MRP_CTRLER": ctrl, "PUR_GROUP": "001", "AVAILCHECK": "SR", "LOTSIZEKEY": "EX",
                  "PROC_TYPE": "F", "PLND_DELRY": str(it["lead_time_days"]), "SAFETY_STK": str(b["sstock"] if b else 0)}
            if vb == "VB":
                pd["REORDER_PT"] = str(max(1, b["minlevel"]) if b else 1)
            px = x(pd)
            px["PLANT"] = plant
            vd = {"VAL_AREA": plant, "VAL_CLASS": "3040", "PRICE_CTRL": "S", "STD_PRICE": f"{it['unit_cost']:.2f}", "PRICE_UNIT": "1"}
            vx = x(vd)
            vx["VAL_AREA"] = plant
            for sl in slocs:
                si = {"PLANT": plant, "STGE_LOC": sl}
                head = {"MATERIAL": mat, "IND_SECTOR": "M", "MATL_TYPE": "ERSA", "PURCHASE_VIEW": "X", "MRP_VIEW": "X",
                        "STORAGE_VIEW": "X", "ACCOUNT_VIEW": "X", "BASIC_VIEW": "X"}
                c = {"fm": "BAPI_MATERIAL_SAVEDATA",
                     "structs_in": {"HEADDATA": head, "PLANTDATA": pd, "PLANTDATAX": px, "STORAGELOCATIONDATA": si,
                                    "STORAGELOCATIONDATAX": dict(si, **{"STGE_LOC": sl}), "VALUATIONDATA": vd, "VALUATIONDATAX": vx},
                     "structs_out": {"RETURN": ["TYPE", "MESSAGE"]}, "commit": True}
                c["structs_in"]["STORAGELOCATIONDATAX"] = {"PLANT": plant, "STGE_LOC": sl}
                if first:
                    cd = {"MATL_GROUP": "YBPM01", "BASE_UOM": "ST", "OLD_MAT_NO": item, "MANU_MAT": it["mpn"][:40]}
                    c["structs_in"]["CLIENTDATA"] = cd
                    c["structs_in"]["CLIENTDATAX"] = x(cd)
                    c["tables_in"] = {"MATERIALDESCRIPTION": [{"LANGU": "E", "MATL_DESC": it["description"][:40]}]}
                    first = False
                calls.append(c)
    return calls


def stock_call(only=None, skip=()):
    stock = {r["material"]: [] for r in load("sap_stock")}
    rows = []
    for r in load("sap_stock"):
        item = r["material"]
        if item not in NEW or (only and NEW[item] != only) or NEW[item] in skip or r["qty"] <= 0:
            continue
        rows.append({"MATERIAL": NEW[item], "PLANT": r["plant"], "STGE_LOC": r["sloc"], "MOVE_TYPE": "561", "ENTRY_QNT": str(r["qty"])})
    del stock
    return {"fm": "BAPI_GOODSMVT_CREATE",
            "structs_in": {"GOODSMVT_HEADER": {"PSTNG_DATE": PSTNG_DATE, "DOC_DATE": PSTNG_DATE, "HEADER_TXT": "MRO lab seed ST"},
                           "GOODSMVT_CODE": {"GM_CODE": "05"}},
            "tables_in": {"GOODSMVT_ITEM": rows}, "exports": ["MATERIALDOCUMENT", "MATDOCUMENTYEAR"],
            "tables_out": {"RETURN": ["TYPE", "MESSAGE"]}, "commit": True}


def write_map():
    with open(CONFIG, encoding="utf-8") as f:
        m = json.load(f)
    m["real_map"] = {**EXISTING, **NEW}
    m["_real_map_note"] = ("Synthetic item -> real SAP material (client 100). Not active by default: the mock SAP and the test suite use identity numbers. "
                           "For the real appliance set 'map' to this object. BRG-6310 and BRG-6310-SKF are an intentional duplicate pair "
                           "(ST-1003 / ST-1004, same SKF 6310-2RS1). SP001 (BRG-6205) with ST-1022 / ST-1023 / ST-1024 is the 6205 cluster for the 309 merge; ST-1025 is its review candidate.")
    with open(CONFIG, "w", encoding="utf-8") as f:
        json.dump(m, f, indent=2)
    return m["real_map"]


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--phase", choices=["create", "stock"])
    ap.add_argument("--only")
    ap.add_argument("--skip", help="comma list of SAP materials already stocked (stock phase)")
    ap.add_argument("--out")
    ap.add_argument("--map", action="store_true")
    a = ap.parse_args()
    if a.map:
        print(len(write_map()), "mappings written")
    if a.phase:
        calls = create_calls(a.only) if a.phase == "create" else [stock_call(a.only, set((a.skip or '').split(',')))]
        with open(a.out, "w", encoding="utf-8") as f:
            json.dump({"user": "SAP*", "client": "100", "calls": calls}, f, indent=1)
        print(len(calls), "calls ->", a.out)
