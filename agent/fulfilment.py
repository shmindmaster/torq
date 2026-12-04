"""Fulfilment pack: what happens after the platform recommends an inter-plant transfer and the approved postings complete.

The 10-step manual transfer chain: 1 identify excess, 2 confirm need, 3 create the STO, 4 documentation, 5 shipment labels,
6 coordinate teams and factories, 7 emails and notifications, 8 accounting, 9 relabel and rebook, 10 update the systems.
Steps 1-3 and 10 are the existing agent (scan, proposal, approval, SAP + Maximo postings, reconcile). This module adds 4-9:

  label.pdf            4x6 in shipment/handling label with a Code 128 barcode of the STO number (stdlib PDF writer, no dependencies)
  documentation.txt    handover note with the whole document chain
  *.eml                three notification DRAFTS (X-Unsent: 1). Nothing in this module can send mail: no SMTP, no API call.
  accounting           FI documents read from SAP (BKPF/BSEG via the read path) plus the valuation effect; every number carries its source
  rebook proposal      a 311 storage-location transfer on the receiving side, as a normal proposal that needs the same approval

Files are written under <runtime>/fulfilment/<proposal id>/. Failures here never undo a posting: they are audited and shown."""
import copy
import datetime as dt
import json
import os
import re
import shutil
from email.message import EmailMessage
from email.utils import format_datetime

from . import clock
from .store import idem_key

# --------------------------------------------------------------------------- Code 128 (set B) + minimal PDF writer
_C128 = ("212222 222122 222221 121223 121322 131222 122213 122312 132212 221213 221312 231212 112232 122132 122231 113222 123122 123221 223211 221132 "
         "221231 213212 223112 312131 311222 321122 321221 312212 322112 322211 212123 212321 232121 111323 131123 131321 112313 132113 132311 211313 "
         "231113 231311 112133 112331 132131 113123 113321 133121 313121 211331 231131 213113 213311 213131 311123 311321 331121 312113 312311 332111 "
         "314111 221411 431111 111224 111422 121124 121421 141122 141221 112214 112412 122114 122411 142112 142211 241211 221114 413111 241112 134111 "
         "111242 121142 121241 114212 124112 124211 411212 421112 421211 212141 214121 412121 111143 111341 131141 114113 114311 411113 411311 113141 "
         "114131 311141 411131 211412 211214 211232 2331112").split()


def code128_widths(text):
    """Bar/space widths (module counts, starting with a bar) for text in Code 128 set B."""
    vals = [104] + [ord(c) - 32 for c in text]
    if any(v < 0 or v > 94 for v in vals[1:]):
        raise ValueError("Code 128 set B carries printable ASCII only")
    vals.append((104 + sum(i * v for i, v in enumerate(vals[1:], 1))) % 103)
    vals.append(106)
    return [int(ch) for v in vals for ch in _C128[v]]


def _pdf_text(s):
    s = str(s).encode("latin-1", "replace").decode("latin-1")
    return s.replace("\\", "\\\\").replace("(", "\\(").replace(")", "\\)")


class _Page:
    def __init__(self):
        self.ops = []

    def text(self, x, y, s, size=10, bold=False):
        self.ops.append(f"BT /F{2 if bold else 1} {size} Tf {x:.1f} {y:.1f} Td ({_pdf_text(s)}) Tj ET")

    def rect(self, x, y, w, h, fill=True, line=0.8):
        self.ops.append(f"{x:.2f} {y:.2f} {w:.2f} {h:.2f} re " + ("f" if fill else f"{line} w S"))

    def hline(self, x1, x2, y, w=1.0):
        self.ops.append(f"{w} w {x1:.1f} {y:.1f} m {x2:.1f} {y:.1f} l S")

    def barcode(self, x, y, h, text, module=1.6):
        cx = x
        for i, w in enumerate(code128_widths(text)):
            if i % 2 == 0:
                self.rect(cx, y, w * module, h)
            cx += w * module
        return cx - x

    def render(self, w, h):
        content = ("\n".join(self.ops)).encode("latin-1", "replace")
        objs = [b"<< /Type /Catalog /Pages 2 0 R >>", b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>",
                (f"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 {w} {h}] /Contents 4 0 R /Resources << /Font << /F1 5 0 R /F2 6 0 R >> >> >>").encode(),
                b"<< /Length %d >>\nstream\n" % len(content) + content + b"\nendstream",
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica /Encoding /WinAnsiEncoding >>",
                b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold /Encoding /WinAnsiEncoding >>"]
        out, offs = bytearray(b"%PDF-1.4\n"), []
        for i, o in enumerate(objs, 1):
            offs.append(len(out))
            out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
        x = len(out)
        out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{o:010d} 00000 n \n".encode() for o in offs)
        out += f"trailer\n<< /Size {len(objs) + 1} /Root 1 0 R >>\nstartxref\n{x}\n%%EOF\n".encode()
        return bytes(out)


def label_pdf(d):
    """d: sto, delivery, gi_doc, gr_doc, material, description, qty, uom, from_plant, from_sloc, to_plant, to_sloc, wo, date, barcode_value."""
    W, H = 288, 432  # 4 x 6 inch
    pg = _Page()
    pg.rect(10, 10, W - 20, H - 20, fill=False, line=1.5)
    pg.rect(10, H - 52, W - 20, 42)
    pg.ops.append("1 1 1 rg")
    pg.text(20, H - 38, "STOCK TRANSFER - HANDLE WITH CARE", 13, True)
    pg.ops.append("0 0 0 rg")
    pg.text(20, H - 76, "FROM", 8)
    pg.text(20, H - 100, f"{d['from_plant']} / {d['from_sloc']}", 24, True)
    pg.text(20, H - 112, d.get("from_name", ""), 8)
    pg.text(20, H - 140, "TO", 8)
    pg.text(20, H - 164, f"{d['to_plant']} / {d['to_sloc']}", 24, True)
    pg.text(20, H - 176, d.get("to_name", ""), 8)
    pg.hline(20, W - 20, H - 188)
    pg.text(20, H - 206, f"MATERIAL  {d['material']}", 12, True)
    pg.text(20, H - 220, str(d.get("description", ""))[:46], 9)
    pg.text(20, H - 246, f"QTY  {d['qty']:g} {d['uom']}", 20, True)
    rows = [("STO", d.get("sto") or "-"), ("Delivery", d.get("delivery") or "-"), ("Goods issue 641", d.get("gi_doc") or "-"),
            ("Goods receipt 101", d.get("gr_doc") or "-"), ("Work order", d.get("wo") or "-"), ("Posted", d.get("date", ""))]
    y = H - 270
    for k, v in rows:
        pg.text(20, y, k, 8)
        pg.text(110, y, str(v), 9, True)
        y -= 14
    pg.hline(20, W - 20, y + 4)
    bv = str(d["barcode_value"])
    bw = sum(code128_widths(bv)) * 1.6
    pg.barcode((W - bw) / 2, 36, 52, bv)
    pg.text((W - len(bv) * 8.2) / 2, 22, bv, 12, True)
    return pg.render(W, H)


# --------------------------------------------------------------------------- collecting facts
def _docs(p):
    """Document numbers from the execution steps, by step code."""
    out = {}
    for s in p.get("execution", {}).get("steps", []):
        if s.get("doc") and s.get("status") == "ok":
            out[s["step"]] = s["doc"]
    return out


def _num(x):
    try:
        return float(str(x).replace(",", ""))
    except (TypeError, ValueError):
        return 0.0


def _people(pf, from_site, to_site):
    """The three notification recipients and the controller, by role: the origin storeroom lead, the destination planner, the reliability engineer who raised the work."""
    pick = {"origin_warehouse": pf.person("storeroom_lead", from_site), "destination_planner": pf.person("maintenance_planner", to_site),
            "maintenance_requester": pf.person("reliability_engineer", to_site), "controller": pf.person("plant_controller")}
    return {k: {"name": v["name"], "title": v["title"], "email": pf.email(v), "plant": v["plant"]} for k, v in pick.items() if v}


def facts(p, cfg):
    d = _docs(p)
    f, t = p["from"], p["to"]
    cross = p.get("scope") == "cross_plant"
    sto = (d.get("SAP_PO_CREATE") or {}).get("number")
    mv = d.get("SAP_311") or {}
    gi, gr = d.get("SAP_GI_641") or d.get("SAP_647") or {}, d.get("SAP_GR_101") or {}
    mx = d.get("MX_INVUSE_COMPLETE") or d.get("MX_INVUSE_CREATE") or {}
    wo = p.get("risk", {}).get("wonum")
    barcode = sto or mv.get("number") or gi.get("number") or p["id"]
    return {"proposal": p["id"], "cross": cross, "sto": sto, "delivery": (d.get("SAP_DELIVERY") or {}).get("number"),
            "gi_doc": gi.get("number"), "gi_year": gi.get("year"), "gr_doc": gr.get("number") or mv.get("number"), "gr_year": gr.get("year") or mv.get("year"),
            "mx_invuse": mx.get("number"), "material": cfg.material(p["item"]), "item": p["item"], "description": p.get("description", ""),
            "qty": float(p["qty"]), "uom": p.get("uom") or "EA", "from_plant": f["plant"], "from_sloc": f["sloc"], "to_plant": t["plant"], "to_sloc": t["sloc"],
            "from_name": cfg.profile.place(f["plant"], f["sloc"]), "to_name": cfg.profile.place(t["plant"], t["sloc"]), "from_site": f["site"], "to_site": t["site"],
            "from_addr": cfg.profile.address(f["plant"]), "to_addr": cfg.profile.address(t["plant"]), "customer": cfg.profile.customer["name"],
            "people": _people(cfg.profile, f["site"], t["site"]),
            "wo": wo, "date": str(cfg.posting_date), "barcode_value": str(barcode), "unit_cost": p.get("unit_cost"), "value": p.get("value")}


# --------------------------------------------------------------------------- documentation + emails
def documentation(d, p):
    rows = [("Proposal", d["proposal"]), ("Stock transport order (UB)", d["sto"] or "n/a (same-plant 311)"), ("Outbound delivery", d["delivery"] or "n/a"),
            ("Goods issue 641 document", d["gi_doc"] or "n/a"), ("Goods receipt 101 / transfer document", d["gr_doc"] or "n/a"), ("Maximo INVUSE", d["mx_invuse"] or "n/a"),
            ("Work order", d["wo"] or "n/a")]
    lines = [f"STOCK TRANSFER HANDOVER NOTE - {d['item']} ({d['material']}) {d['description']}", "=" * 72,
             f"Quantity   : {d['qty']:g} {d['uom']}", f"From       : {d['from_name']} (plant {d['from_plant']} / {d['from_sloc']})",
             f"To         : {d['to_name']} (plant {d['to_plant']} / {d['to_sloc']})", f"Posting date: {d['date']}", ""]
    lines += [f"{k:<38}{v}" for k, v in rows]
    approvals = [x for x in p.get("decisions", []) if x.get("decision") == "approve"]
    if approvals:
        a = approvals[-1]
        lines += ["", f"Approved by {a['who']} at {a['ts']}: {a.get('reason', '')}"]
    lines += ["", "Handling: confirm count against this note on receipt; report differences to the origin warehouse the same day.",
              "Generated by Torq. Audit trail: console Audit Log, filter by proposal " + d["proposal"] + "."]
    return "\n".join(lines) + "\n"


def _mail(to_name, to_addr, subject, body, d, cc=None):
    m = EmailMessage()
    m["From"] = "Torq <parts-agent@ostrander-chem.example>"
    m["To"] = f"{to_name} <{to_addr}>"
    if cc:
        m["Cc"] = f"{cc[0]} <{cc[1]}>"
    m["Subject"] = subject
    m["Date"] = format_datetime(clock.now())
    m["X-Unsent"] = "1"          # Outlook opens an .eml with this header as an editable draft, not a received message
    m["X-Lab-Draft"] = "DRAFT - NOT SENT"
    m.set_content(body)
    return m


def emails(d, valuation=None):
    ref = f"STO {d['sto']}" if d["sto"] else f"transfer {d['gr_doc']}"
    what = f"{d['qty']:g} {d['uom']} of {d['item']} ({d['material']}, {d['description']})"
    route = f"{d['from_name']} ({d['from_plant']}/{d['from_sloc']}) to {d['to_name']} ({d['to_plant']}/{d['to_sloc']})"
    chain = f"STO {d['sto'] or 'n/a'}, delivery {d['delivery'] or 'n/a'}, goods issue {d['gi_doc'] or 'n/a'}, goods receipt {d['gr_doc'] or 'n/a'}"
    wo = f" for work order {d['wo']}" if d["wo"] else ""
    pe = d["people"]
    first = lambda k: pe[k]["name"].split()[0]  # noqa: E731
    sign = "Thank you,\nTorq for " + d.get("customer", "the customer") + " (draft, not sent)\n"
    val = ""
    cc = None
    if valuation and abs(valuation["price_difference"]) > 0.004 and "controller" in pe:
        val = (f"Valuation: {valuation['value_out']:,.2f} leaves plant {valuation['from']['plant']} and {valuation['value_in']:,.2f} enters plant {valuation['to']['plant']}, "
               f"a price difference of {valuation['price_difference']:,.2f} for {pe['controller']['name']} ({pe['controller']['title']}) to review.\n\n")
        cc = (f"{pe['controller']['name']} ({pe['controller']['title']})", pe["controller"]["email"])
    specs = [
        ("origin_warehouse", f"Pick and release {what} - {ref}",
         f"Hello {first('origin_warehouse')},\n\nThe stock agent has posted {ref}. Please pick, pack and release {what} from {d['from_name']} ({d['from_plant']}/{d['from_sloc']}){wo}.\n\n"
         f"Route: {route}\nDocuments: {chain}\nThe printable delivery note and a 4x6 shipment label are in the transfer pack (label.pdf, delivery_note.html).\n\n{sign}", None),
        ("destination_planner", f"Incoming {what} - {ref}",
         f"Hello {first('destination_planner')},\n\n{what} is booked into {d['to_name']} ({d['to_plant']}/{d['to_sloc']}){wo}. The goods receipt (101) is posted: {d['gr_doc'] or 'n/a'}.\n\n"
         f"Route: {route}\nDocuments: {chain}\n{val}A storage-location rebook proposal may be waiting for your approval in the agent console.\n\n{sign}", cc),
        ("maintenance_requester", f"Parts for {d['wo'] or 'your request'} are in stock at {d['to_name']}",
         f"Hello {first('maintenance_requester')},\n\n{what} has been transferred to {d['to_name']}{wo} and is available in {d['to_plant']}/{d['to_sloc']}.\n\n"
         f"Documents: {chain}\n\n{sign}", None)]
    out = []
    for role, subj, body, c in specs:
        who = pe[role]
        to = f"{who['name']} ({who['title']}) <{who['email']}>"
        out.append({"role": role, "to": to, "cc": (f"{c[0]} <{c[1]}>" if c else None), "subject": subj, "body": body, "file": f"email_{role}.eml",
                    "mime": _mail(f"{who['name']} ({who['title']})", who["email"], subj, body, d, c)})
    return out


# --------------------------------------------------------------------------- accounting
def accounting(sap, cfg, d):
    """Read FI documents and valuation from SAP where the read path exists; otherwise compute from the unit cost. Every block names its source."""
    rows = getattr(sap, "_rows", None)
    out = {"material": d["material"], "qty": d["qty"], "uom": d["uom"], "fi_documents": [], "valuation": [], "material_documents": [], "notes": []}
    unit, per = None, 1.0
    if rows:
        for plant in (d["from_plant"], d["to_plant"]):
            try:
                m = rows("MBEW", ["MATNR", "BWKEY", "VPRSV", "VERPR", "STPRS", "PEINH", "LBKUM", "SALK3"], f"MATNR = '{d['material']}' AND BWKEY = '{plant}'", 2)
                if m:
                    r = m[0]
                    price = _num(r["STPRS"]) if r["VPRSV"] == "S" else _num(r["VERPR"])
                    per = _num(r["PEINH"]) or 1.0
                    unit = unit if unit is not None else price / per
                    out["valuation"].append({"valuation_area": plant, "price_control": r["VPRSV"], "price": price, "price_unit": per, "stock_qty": _num(r["LBKUM"]),
                                             "stock_value": _num(r["SALK3"]), "source": "SAP (MBEW)"})
            except Exception as e:  # noqa: BLE001
                out["notes"].append(f"MBEW read for plant {plant} failed: {str(e)[:120]}")
        for label, num, year in (("641", d["gi_doc"], d["gi_year"]), ("101/311", d["gr_doc"], d["gr_year"])):
            if not num:
                continue
            try:
                seg = rows("MSEG", ["BWART", "MENGE", "DMBTR", "WAERS", "SHKZG"], f"MBLNR = '{num}' AND MJAHR = '{year}'", 10)
                out["material_documents"] += [{"material_doc": num, "year": year, "movement": s["BWART"], "qty": _num(s["MENGE"]), "amount": _num(s["DMBTR"]), "currency": s["WAERS"],
                                               "debit_credit": s["SHKZG"], "source": "SAP (MSEG)"} for s in seg]
                fi = rows("BKPF", ["BUKRS", "BELNR", "GJAHR", "BLART", "BUDAT", "AWKEY"], f"AWKEY = '{num}{year}'", 5)
                for h in fi:
                    lines = []
                    try:
                        lines = [{"item": l["BUZEI"], "debit_credit": l["SHKZG"], "amount": _num(l["DMBTR"]), "gl_account": l["HKONT"].lstrip("0")} for l in
                                 rows("BSEG", ["BUZEI", "SHKZG", "DMBTR", "HKONT"], f"BUKRS = '{h['BUKRS']}' AND BELNR = '{h['BELNR']}' AND GJAHR = '{h['GJAHR']}'", 20)]
                    except Exception as e:  # noqa: BLE001
                        out["notes"].append(f"BSEG lines for FI document {h['BELNR']} not readable: {str(e)[:100]}")
                    out["fi_documents"].append({"for_material_doc": num, "company_code": h["BUKRS"], "fi_doc": h["BELNR"], "year": h["GJAHR"], "doc_type": h["BLART"],
                                                "posting_date": h["BUDAT"], "lines": lines, "source": "SAP (BKPF/BSEG)"})
                if not fi:
                    out["notes"].append(f"SAP returned no FI document for material document {num} ({label}): no account posting for that movement.")
            except Exception as e:  # noqa: BLE001
                out["notes"].append(f"FI read for material document {num} failed: {str(e)[:120]}")
    src = "SAP standard price (MBEW) x quantity" if unit is not None else "Maximo unit cost x quantity (SAP price not readable here)"
    if unit is None:
        unit = float(d.get("unit_cost") or 0)
    moved = round(unit * d["qty"], 2)
    out["computed"] = {"source": "computed: " + src, "unit_price": round(unit, 4), "value_moved": moved, "stock_in_transit_after_641": moved, "stock_in_transit_after_101": 0.0,
                       "from_plant_valuation_change": -moved, "to_plant_valuation_change": moved, "same_company_code": True}
    out["summary"] = (f"{len(out['fi_documents'])} FI document(s) read from SAP; value moved {moved:,.2f} computed from {src}." if out["fi_documents"] else
                      f"No FI document read from SAP; value moved {moved:,.2f} computed from {src}.")
    return out


# --------------------------------------------------------------------------- rebook proposal
def rebook_target(cfg, sap, plant, recv_sloc, material):
    """The storage location the destination plant uses for this material, other than the one it was just received into.
    Order: explicit mapping.putaway[plant]; another mapped storeroom of the plant; another SAP storage location already holding the material."""
    explicit = (cfg.mapping.get("putaway") or {}).get(plant)
    if explicit and explicit != recv_sloc:
        return explicit, "configured put-away location (config/mapping.json putaway)"
    for s in cfg.storerooms:
        if s["plant"] == plant and s["sloc"] != recv_sloc:
            return s["sloc"], f"mapped storeroom {s['storeroom']} of plant {plant}"
    rows = getattr(sap, "_rows", None)
    if rows:
        try:
            for r in rows("MARD", ["MATNR", "WERKS", "LGORT"], f"MATNR = '{material}' AND WERKS = '{plant}'", 20):
                if r["LGORT"] and r["LGORT"] != recv_sloc:
                    return r["LGORT"], f"SAP storage location already holding {material} in plant {plant}"
        except Exception:  # noqa: BLE001
            pass
    return None, None


def make_rebook(parent, cfg, sap):
    """A follow-up proposal for a 311 on the receiving side. Same shape as every proposal; goes through the same approval gate; never auto-posts."""
    t = parent["to"]
    mat = cfg.material(parent["item"])
    target, basis = rebook_target(cfg, sap, t["plant"], t["sloc"], mat)
    p = copy.deepcopy(parent)
    key = idem_key("rebook", parent["item"], t["plant"], t["sloc"], target, parent["qty"], parent["key"])
    storeroom = next((s["storeroom"] for s in cfg.storerooms if s["plant"] == t["plant"] and s["sloc"] == target), f"sloc {target}")
    p.update(id=f"P-{key[:8]}", key=key, type="rebook", scope="intra_plant", status="proposed", created_at=clock.iso(),
             parent=parent["id"], decisions=[], flags=["REBOOK"])
    p["from"] = dict(t)
    p["to"] = {**t, "storeroom": storeroom, "sloc": target}
    p["risk"] = {"score": 0, "level": "low", "days_to_due": None, "wonum": parent.get("risk", {}).get("wonum"), "lead_time_days": None}
    p["cost"] = {"transfer_cost": 0.0, "value": parent["value"], "note": "Book-location change inside one plant: no stock value change."}
    p["evidence"] = {"to": None, "from": parent["evidence"].get("to"), "work_orders": parent["evidence"].get("work_orders", []), "network": [], "duplicate": None, "eo": None, "drift": None}
    p["execution"] = {"status": "none", "dry_run": None, "started_at": None, "finished_at": None, "attempt": 0, "steps": [], "reconcile": None}
    if target:
        q = f"{p['qty']:g}"
        p.update(actionable=True, summary=f"Rebook {q} x {parent['item']} from {t['plant']}/{t['sloc']} to {t['plant']}/{target} (put-away at the receiving plant)",
                 reasons=[f"{parent['id']} delivered {q} {p['uom']} into {t['plant']}/{t['sloc']}; the destination keeps this material in {target} ({basis}).",
                          "Relabel the bin tag and rebook the stock so SAP and the shelf agree."])
        p["planned_documents"] = {"sap": [f"Material document 311 (storage-location transfer) {q} {p['uom']} {mat}: {t['plant']}/{t['sloc']} -> {target}"],
                                  "maximo": ["None: the Maximo transfer already completed; bin label is reprinted with the 311 document."]}
        p["approval"] = {"required": True, "auto_approvable": False, "reasons": ["Rebooking changes where SAP says the stock is: it needs the same human approval as every posting."]}
    else:
        p.update(actionable=False, status="blocked", flags=["REBOOK", "NO_SECOND_SLOC"],
                 summary=f"No rebook needed: plant {t['plant']} has one storage location ({t['sloc']}) and the goods were received straight into it",
                 reasons=[f"SAP plant {t['plant']} has no other storage location for {mat}, so there is nothing to put away.",
                          f"To demonstrate a 311 here, set config/mapping.json putaway[\"{t['plant']}\"] to a storage location that exists in SAP."])
        p["planned_documents"] = {"sap": ["none"], "maximo": ["none"]}
        p["approval"] = {"required": False, "auto_approvable": False, "reasons": ["Informational: no write is proposed."]}
    return p


# --------------------------------------------------------------------------- pack
def pack_dir(runtime_dir, pid):
    return os.path.join(runtime_dir, "fulfilment", pid)


def build_pack(p, cfg, sap, audit, actor=None, on_stage=None):
    """Writes the pack and returns (pack, rebook proposal). on_stage(name, value) is called as each part completes so the console strip lights up progressively."""
    stage = on_stage or (lambda k, v: None)
    d = facts(p, cfg)
    out = pack_dir(cfg.runtime_dir, p["id"])
    shutil.rmtree(out, ignore_errors=True)
    os.makedirs(out)
    with open(os.path.join(out, "documentation.txt"), "w", encoding="utf-8") as f:
        f.write(documentation(d, p))
    doc = {"file": "documentation.txt"}
    stage("documentation", doc)
    with open(os.path.join(out, "label.pdf"), "wb") as f:
        f.write(label_pdf(d))
    label = {"file": "label.pdf", "barcode_type": "Code 128", "barcode_value": d["barcode_value"], "size": "4x6 in"}
    stage("label", label)
    acct = accounting(sap, cfg, d)
    stage("accounting", acct)
    from . import documents  # noqa: E402  (documents imports this module lazily for the barcode table)
    val = documents.valuation_impact(cfg, d, acct)
    p["valuation"] = val
    stage("valuation", val)
    mails = emails(d, val)
    for m in mails:
        with open(os.path.join(out, m["file"]), "wb") as f:
            f.write(bytes(m["mime"]))
    mail_rows = [{k: m[k] for k in ("role", "to", "cc", "subject", "body", "file")} | {"status": "draft - not sent"} for m in mails]
    stage("emails", mail_rows)
    p["documents"] = documents.write(os.path.join(cfg.runtime_dir, "docs", p["id"]), d, p, val)
    p.setdefault("execution", {})["notifications"] = mail_rows
    rb = make_rebook(p, cfg, sap)
    rebook = {"id": rb["id"], "status": rb["status"], "actionable": rb["actionable"], "summary": rb["summary"], "to_sloc": rb["to"]["sloc"]}
    stage("rebook", rebook)
    pack = {"generated_at": clock.iso(), "drafts_only": True, "facts": d, "label": label, "documentation": doc,
            "emails": mail_rows, "accounting": acct, "rebook": rebook}
    with open(os.path.join(out, "pack.json"), "w", encoding="utf-8") as f:
        json.dump(pack, f, indent=1, default=str)
    audit.log("fulfilment_pack", actor=actor, proposal=p["id"], key=p["key"], dir=out, files=sorted(os.listdir(out)), barcode=d["barcode_value"], emails_sent=0,
              fi_documents=[x["fi_doc"] for x in acct["fi_documents"]], rebook=rb["id"], rebook_status=rb["status"])
    return pack, rb


# --------------------------------------------------------------------------- chain progress
CHAIN = [("Identify excess stock at the origin plant", "Scan + evidence"), ("Confirm the receiving plant needs it", "Work order demand"),
         ("Create the stock transport order in SAP", "STO, delivery, 641, 101"), ("Generate the documentation", "Handover note"),
         ("Create shipment labels", "Label PDF + barcode"), ("Coordinate the teams and factories", "Maximo transfer + notices"),
         ("Send emails and notifications", "Drafts, never sent"), ("Handle the accounting requirements", "FI documents + valuation"),
         ("Relabel and rebook the inventory", "311 proposal"), ("Update the systems", "Reconcile SAP + Maximo")]


def chain(p, lookup=None):
    """Ten steps with state done | active | held | dry | pending, derived from the proposal as it is stored, so it lights up while the run proceeds."""
    ex = p.get("execution") or {}
    ok = {s["step"] for s in ex.get("steps", []) if s.get("status") == "ok"}
    planned = {s["step"] for s in ex.get("steps", []) if s.get("status") == "dry_run"}
    running = ex.get("status") == "running"
    fl = p.get("fulfilment") or {}
    is_t = p.get("type") == "transfer"
    done = [False] * 10
    note = [""] * 10
    if is_t:
        done[0], note[0] = True, f"{p['qty']:g} {p.get('uom', '')} surplus at {p['from']['site']}/{p['from']['storeroom']}"
        done[1], note[1] = True, (p.get("risk", {}).get("wonum") and f"{p['risk']['wonum']} needs it at {p['to']['storeroom']}") or f"{p['to']['storeroom']} is below safety stock"
    cross = p.get("scope") == "cross_plant"
    sto_step = "SAP_PO_CREATE" if cross else "SAP_311"
    last = "SAP_GR_101" if cross and "SAP_647" not in ok else ("SAP_647" if cross else "SAP_311")
    done[2] = sto_step in ok and last in ok
    if done[2]:
        d = _docs(p)
        note[2] = (f"STO {d['SAP_PO_CREATE']['number']}, GI {d.get('SAP_GI_641', {}).get('number', '-')}, GR {d.get('SAP_GR_101', {}).get('number', '-')}" if cross
                   else f"311 document {d['SAP_311']['number']}")
    done[3] = bool(fl.get("documentation"))
    done[4] = bool(fl.get("label"))
    done[5] = "MX_INVUSE_COMPLETE" in ok
    note[5] = f"INVUSE {_docs(p)['MX_INVUSE_COMPLETE']['number']} complete, notices drafted" if done[5] else ""
    done[6] = bool(fl.get("emails"))
    note[6] = f"{len(fl['emails'])} drafts, 0 sent" if done[6] else ""
    done[7] = bool(fl.get("accounting"))
    note[7] = fl["accounting"]["summary"][:90] if done[7] else ""
    rb, state9 = fl.get("rebook"), None
    if rb:
        child = (lookup(rb["id"]) if lookup else None) or {}
        st = child.get("status") or rb["status"]
        if st == "executed":
            done[8], note[8] = True, "311 posted after approval"
        elif st == "blocked" or not rb.get("actionable"):
            done[8], note[8] = True, "not needed: single storage location at the destination"
        else:
            state9, note[8] = "held", f"311 proposal {rb['id']} awaiting approval"
    done[9] = "RECONCILE" in ok
    note[9] = "SAP and Maximo moved by the same quantity" if done[9] else ""
    out, active_set = [], False
    for i, (title, sub) in enumerate(CHAIN):
        if done[i]:
            st = "done"
        elif i == 8 and state9:
            st = state9
        elif running and not active_set and i >= 2 and not (i == 8):
            st, active_set = "active", True
        elif p.get("status") == "dry_run_done" and i == 2 and ("SAP_PO_TESTRUN" in planned or "SAP_311_PLAN" in planned):
            st, note[i] = "dry", "SAP test run passed, nothing posted"
        else:
            st = "pending"
        out.append({"n": i + 1, "title": title, "sub": sub, "state": st, "note": note[i]})
    return out
