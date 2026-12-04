#!/usr/bin/env python3
"""Reset real-mode SAP stock to a demo episode's starting state (dry run unless --execute).

  python -I sap_align.py --list                 show the episodes
  python -I sap_align.py --episode E4           dry run: list the 561/562 postings episode E4 needs (SEAL-3300 / SP005)
  python -I sap_align.py --episode E4 --execute post them (real SAP, posting date cfg.posting_date)
  python -I sap_align.py [--execute]            every mapped item (the old behaviour); E9's planted drift on VLV-BALL-2 is kept

Reads Maximo (mock or real, MAXIMO_BASE_URL) and SAP (SAP_MODE=real is forced). Restart the mock Maximo first (run_lab.ps1 -RealSap, or POST /api/reset), so both
systems start from the scenario. Stock SAP holds in transit, in quality inspection or blocked cannot be aligned by 561/562: it is listed with the posting it needs."""
import argparse
import os
import sys

os.environ["SAP_MODE"] = "real"
LAB = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, LAB)
from agent import align, documents, episodes, fulfilment  # noqa: E402
from agent.clients import Maximo, Sap  # noqa: E402
from agent.config import Config  # noqa: E402
from agent.store import Audit  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--episode", help="E1..E11 or all (default all mapped items)")
    ap.add_argument("--execute", action="store_true", help="really post 561/562 (default: dry run)")
    ap.add_argument("--list", action="store_true")
    a = ap.parse_args()
    if a.list:
        for e in episodes.EPISODES:
            print(f"{e['id']:<4} {e['name']:<42} {', '.join(f'{i}={m}' for i, m in episodes.real_materials(e['id']).items())}")
        return
    cfg = Config()
    audit = Audit(os.path.join(cfg.runtime_dir, "align_audit.jsonl"))
    sap = Sap(cfg, audit)
    if a.episode == "E11" and a.execute:
        item = episodes.get("E11")["items"][0]
        transfer = {"material": cfg.material(item), "qty": 1, "uom": cfg.uom(item), "from_plant": "1710", "to_plant": "1720",
                    "gi_doc": None, "gi_year": None, "gr_doc": None, "gr_year": None}
        prices = documents.valuation_impact(cfg, transfer, fulfilment.accounting(sap, cfg, transfer))
        if prices["source"] != "SAP (MBEW)" or not prices["price_difference"]:
            raise SystemExit("E11 needs distinct, readable SAP prices in plants 1710 and 1720 before aligning stock.")
    out = align.run(cfg, sap, Maximo(cfg, audit), a.episode, a.execute)
    for d in out["plan"]["diffs"]:
        doc = next((f"  doc {p['doc']}" for p in out["posted"] if p["item"] == d["item"] and p["qty"] == d["qty"]), "")
        print(f"{d['item']:<15} {d['material']:<8} {d['plant']}/{d['sloc']}  Maximo(+shipped) {d['maximo']:g}  SAP {d['sap']:g}  target {d['target']:g}  -> {d['movement']} {d['qty']:g}{doc}")
    for u in out["plan"]["unalignable"]:
        print(f"CANNOT ALIGN {u['item']:<15} {u['material']:<8} {u['kind']} {u['qty']:g} at {u.get('where', '?')}: needs {u['needs']}")
    print(f"{len(out['plan']['diffs'])} difference(s), {len(out['plan']['unalignable'])} not alignable by 561/562"
          f"{'' if a.execute else ' (dry run; --execute to post)'}")


if __name__ == "__main__":
    main()
