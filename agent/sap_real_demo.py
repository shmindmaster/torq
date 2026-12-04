"""Live demo against the real SAP appliance (SAP_MODE=real is forced). Synthetic spare parts SP001 / SP005 only.

  python -I agent/sap_real_demo.py transfer   [--qty 40]      311 SP001 171A -> 171B, verified in MSEG and MARD
  python -I agent/sap_real_demo.py sto        [--qty 4]       SP005 STO 1710/171B -> 1720/172A: PO UB, delivery, 641, 101
  python -I agent/sap_real_demo.py rollback   [--qty 1]       311 then reverse it, MARD back to the start
  python -I agent/sap_real_demo.py reverse-sto PO DELIVERY GI GR   undo a finished STO chain (102, then 642)
Each command prints a JSON record (document numbers, MARD before/after, verification reads) and appends it to runtime/live_runs.jsonl."""
import argparse
import datetime as dt
import json
import os
import sys

os.environ["SAP_MODE"] = "real"
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from agent.clients import Sap  # noqa: E402
from agent.config import Config  # noqa: E402


class _Audit:
    def __init__(self, path):
        self.path = path

    def log(self, kind, **kw):
        kw.pop("response", None)
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "event": kind, **kw}, default=str) + "\n")


def _stock(sap, mat, plants):
    return {f"{r['Plant']}/{r['StorageLocation']}": float(r["MatlWrhsStkQtyInMatBaseUnit"]) for r in sap.stock(material=mat) if r["Plant"] in plants}


def _items(sap, doc):
    return [{k: r[k] for k in ("ZEILE", "BWART", "MATNR", "WERKS", "LGORT", "UMWRK", "UMLGO", "MENGE", "EBELN", "VBELN_IM", "SMBLN")} for r in sap.matdoc_items(*doc)]


def transfer(sap, cfg, mat="SP001", qty=40.0, frm=("1710", "171A"), to_sloc="171B", ref="LAB-311"):
    before = _stock(sap, mat, {frm[0]})
    num, year = sap.post_matdoc("04", "311", mat, frm[0], frm[1], qty, "EA", ref, f"Agent 311 {mat}", to_sloc=to_sloc)
    return {"flow": "311", "material": mat, "qty": qty, "document": {"number": num, "year": year, "items": _items(sap, (num, year))},
            "mard_before": before, "mard_after": _stock(sap, mat, {frm[0]})}


def sto_chain(sap, cfg, mat="SP005", qty=4.0, supp=("1710", "171B"), recv=("1720", "172A"), ref="LAB-STO"):
    due = cfg.posting_date
    rec = {"flow": "STO", "material": mat, "qty": qty, "mard_before": _stock(sap, mat, {supp[0], recv[0]}), "steps": []}
    test = sap.sto_test(mat, qty, recv[0], recv[1], supp[0], ref, due, supp_sloc=supp[1])
    rec["po_testrun"] = {"errors": test["errors"], "message": test["message"]}
    if test["errors"]:
        raise SystemExit("STO test run failed: " + test["message"])
    po = sap.sto_create(mat, qty, recv[0], recv[1], supp[0], ref, due, supp_sloc=supp[1])
    rec["po"] = {"number": po, **sap.po_detail(po)}
    dl = sap.delivery_create(po, "00010", qty, cfg.mapping.get("shipping_point", supp[0]), due, supp[1])
    rec["delivery"] = {"number": dl, **sap.delivery_detail(dl)}
    gnum, gyear = sap.post_goods_issue(dl)
    rec["goods_issue_641"] = {"number": gnum, "year": gyear, "items": _items(sap, (gnum, gyear))}
    rec["mard_after_gi"] = _stock(sap, mat, {supp[0], recv[0]})
    rnum, ryear = sap.goods_movement("01", "101", mat, recv[0], recv[1], qty, "EA", po, "00010", ref)
    rec["goods_receipt_101"] = {"number": rnum, "year": ryear, "items": _items(sap, (rnum, ryear))}
    rec["mard_after"] = _stock(sap, mat, {supp[0], recv[0]})
    rec["po_after"] = sap.po_detail(po)
    rec["delivery_after"] = sap.delivery_detail(dl)
    return rec


def rollback(sap, cfg, mat="SP001", qty=1.0):
    rec = transfer(sap, cfg, mat, qty, ref="LAB-RB")
    num = rec["document"]["number"]
    rnum, ryear = sap.cancel_matdoc(num, rec["document"]["year"])
    rec.update({"flow": "311 + reversal", "reversal": {"number": rnum, "year": ryear, "items": _items(sap, (rnum, ryear))},
                "mard_after_reversal": _stock(sap, mat, {"1710"})})
    return rec


def reverse_sto(sap, cfg, po, dl, gi, gr):
    out = {"flow": "STO reversal"}
    out["cancel_101"] = sap.cancel_matdoc(gr, str(cfg.posting_date.year))
    out["cancel_641"] = sap.reverse_goods_issue(dl, gi, str(cfg.posting_date.year))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["transfer", "sto", "rollback", "reverse-sto"])
    ap.add_argument("rest", nargs="*")
    ap.add_argument("--qty", type=float)
    ap.add_argument("--material")
    a = ap.parse_args(argv)
    cfg = Config()
    sap = Sap(cfg, _Audit(os.path.join(cfg.runtime_dir, "audit_real.jsonl")))
    kw = {k: v for k, v in (("qty", a.qty), ("mat", a.material)) if v is not None}
    if a.cmd == "transfer":
        rec = transfer(sap, cfg, **kw)
    elif a.cmd == "sto":
        rec = sto_chain(sap, cfg, **kw)
    elif a.cmd == "rollback":
        rec = rollback(sap, cfg, **kw)
    else:
        rec = reverse_sto(sap, cfg, *a.rest)
    rec["ts"] = dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")
    with open(os.path.join(cfg.runtime_dir, "live_runs.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(rec) + "\n")
    print(json.dumps(rec, indent=1))


if __name__ == "__main__":
    main()
