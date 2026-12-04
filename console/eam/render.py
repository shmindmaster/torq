"""Server-rendered HTML for the EAM record views: a generic maintenance-record layout (title band, section anchors, header grid, tables), not a copy
of any vendor's screens. Every value is escaped. The same dicts are served as JSON under /api/eam/."""
from ..shell import chip, doc, esc, money, sys_badge

CSS = """
.recband{display:flex;gap:14px;align-items:center;flex-wrap:wrap;background:var(--panel);border:1px solid var(--border);border-left:6px solid var(--eo);border-radius:10px;padding:12px 16px;margin-bottom:12px;box-shadow:var(--shadow)}
.recband .kind{font-size:11px;font-weight:700;letter-spacing:.6px;text-transform:uppercase;color:var(--muted)}
.recband h2{margin:0}.recnav{display:flex;gap:8px;margin-bottom:12px;flex-wrap:wrap}.recnav a{padding:3px 12px;border:1px solid var(--border);border-radius:999px;background:var(--panel);text-decoration:none;font-size:12.5px}
.hgrid{display:grid;grid-template-columns:repeat(4,minmax(0,1fr));gap:10px 24px}.hgrid div span{display:block;font-size:11.5px;color:var(--muted)}.hgrid div b{font-weight:600}
.hist{display:flex;gap:0;align-items:center;flex-wrap:wrap}.hist .st{padding:6px 14px;border:1px solid var(--border);background:var(--panel2);font-size:12.5px;font-weight:600}
.hist .st.cur{background:var(--accent);color:#fff;border-color:var(--accent)}.hist .arrow{padding:0 6px;color:var(--muted)}
tr.short td{background:var(--short-bg)}tr.dim td{color:var(--muted)}
.two{display:grid;grid-template-columns:minmax(0,3fr) minmax(0,1fr);gap:14px}
@media (max-width:1100px){.hgrid{grid-template-columns:repeat(2,minmax(0,1fr))}.two{grid-template-columns:1fr}}
"""

STATUS_KIND = {"APPR": "ok", "COMPLETE": "ok", "ACTIVE": "ok", "INPRG": "info", "SHIPPED": "info", "WMATL": "warn", "WSCH": "warn", "WAPPR": "warn", "ENTERED": "warn",
               "PENDOBS": "warn", "OBSOLETE": "bad", "CANCELLED": "bad"}


def _band(kind, number, status, label, extra=""):
    return (f'<div class="recband"><div><div class="kind">{esc(kind)}</div><h2>{doc(number, True)}</h2></div>{chip(label if label.upper() == status.upper() else f"{status} {label}", STATUS_KIND.get(status, ""))}{extra}'
            f'<span class="sp"></span>{sys_badge("MAXIMO")}</div>')


def _grid(pairs):
    return '<div class="hgrid">' + "".join(f"<div><span>{esc(k)}</span><b>{v if isinstance(v, _Raw) else esc(v if v not in (None, '') else '-')}</b></div>" for k, v in pairs) + "</div>"


class _Raw(str):
    """Marks markup that is already escaped."""


def _link(href, text, mono=False):
    return _Raw(f'<a href="{esc(href)}"{" class=mono" if mono else ""}>{esc(text)}</a>')


def _table(head, rows, cls="tabular"):
    return (f'<table class="{cls}"><tr>' + "".join(f"<th{' class=num' if h.startswith('>') else ''}>{esc(h.lstrip('>'))}</th>" for h in head) + "</tr>"
            + "".join("<tr" + (f' class="{c}"' if c else "") + ">" + "".join(f"<td{' class=num' if n else ''}>{v}</td>" for v, n in cells) + "</tr>" for c, cells in rows) + "</table>")


def _card(anchor, title, body):
    return f'<section class="card" id="{anchor}"><h3>{esc(title)}</h3>{body}</section>'


def _nav(*anchors):
    return '<div class="recnav">' + "".join(f'<a href="#{a}">{esc(t)}</a>' for a, t in anchors) + "</div>"


def _proposals_card(props):
    if not props:
        return _card("related", "Agent proposals", '<div class="muted small">No proposal references this record.</div>')
    rows = [("", [(f'<a href="{esc(p["link"])}" class="mono">{esc(p["id"])}</a>', 0), (chip(p["type"].replace("_", " ")), 0), (chip(p["status"].replace("_", " ")), 0),
                  (f'<a href="/live/{esc(p["id"])}">mission control</a>', 0), (esc(p["summary"]), 0)]) for p in props]
    return _card("related", "Agent proposals", _table(["Proposal", "Type", "Status", "Live", "Summary"], rows))


def work_order(w):
    mats = [("short" if m["coverage"] == "short" else "", [(f'<a href="{esc(m["item_link"])}" class="mono">{esc(m["item"])}</a>', 0), (esc(m["description"]), 0), (f'<span class="mono">{esc(m["site"])}/{esc(m["storeroom"])}</span>', 0),
             (esc(m["qty_required"]), 1), (esc("-" if m["on_hand"] is None else m["on_hand"]), 1), (esc("-" if m["reserved"] is None else m["reserved"]), 1), (esc("-" if m["available"] is None else m["available"]), 1),
             (chip({"covered": "covered", "short": f'short {m["shortfall"]}', "direct": "direct request", "no_record": "no inventory record"}[m["coverage"]], {"covered": "ok", "short": "bad"}.get(m["coverage"], "")), 0)]) for m in w["materials"]]
    hist = '<div class="hist">' + '<span class="arrow">&rarr;</span>'.join(f'<span class="st{" cur" if h["current"] else ""}">{esc(h["status"])}<br><small>{esc(h["label"])}</small></span>' for h in w["status_history"]) + "</div>"
    note = ("Recorded in Maximo (WOSTATUS)." if all(h["source"] == "recorded" for h in w["status_history"]) else
            "Derived: the lifecycle path to the current status. The Maximo REST data held here keeps only the current status, so dates are not shown.")
    a = w["asset"]
    asset = _link(a["link"], f'{a["num"]} {a["description"]}'.strip()) if a else "-"
    body = (_band("Work order", w["wonum"], w["status"], w["status_label"]) + _nav(("header", "Header"), ("materials", "Reserved materials"), ("history", "Status history"), ("related", "Agent proposals"))
            + _card("header", "Header", _grid([("Description", w["description"]), ("Site", w["site"]), ("Asset", asset), ("Asset criticality", a["criticality"] if a else None), ("Priority", w["priority"]),
                                                ("Work type", w["worktype"]), ("Target completion", (w["target_completion"] or "")[:10]), ("Organization", w["org"])]))
            + _card("materials", f'Reserved materials ({w["materials_summary"]["lines"]} lines, {w["materials_summary"]["short"]} short)',
                    _table(["Item", "Description", "Storeroom", ">Required", ">On hand", ">Reserved", ">Available", "Coverage"], mats))
            + _card("history", "Status history", hist + f'<div class="small muted" style="margin-top:8px">{esc(note)}</div>') + _proposals_card(w["proposals"]))
    return f"WO {w['wonum']}", body


def inventory(i):
    dup = ""
    if i["duplicate"]:
        d = i["duplicate"]
        dup = (f'{chip("DUPLICATE", "bad")} <span class="small">{"retired by merge" if d["state"] == "merged" else "flagged as a duplicate"} of <a class="mono" href="/eam/inventory/{esc(d["of"])}">{esc(d["of"])}</a>, '
               f'proposal <a class="mono" href="/#/proposal/{esc(d["proposal"])}">{esc(d["proposal"])}</a></span>')
    elif i["survivor_of"]:
        dup = f'{chip("SURVIVOR", "ok")} <span class="small">absorbs ' + ", ".join(f'<a class="mono" href="/eam/inventory/{esc(x)}">{esc(x)}</a>' for x in i["survivor_of"]) + "</span>"
    rooms = []
    for r in i["storerooms"]:
        for n, b in enumerate(r["bins"] or [{"binnum": "-", "curbal": 0, "lotnum": "", "condition": ""}]):
            first = n == 0
            rooms.append(("short" if first and r["available"] < 0 else "", [(f'<span class="mono">{esc(r["site"])}/<b>{esc(r["storeroom"])}</b></span>' if first else "", 0), (f'<span class="mono">{esc(b["binnum"])}</span>', 0),
                          (esc(b["condition"]), 0), (esc(b["curbal"]), 1), (esc(r["curbal"]) if first else "", 1), (esc(r["reserved"]) if first else "", 1), (esc(r["available"]) if first else "", 1),
                          (esc(r["in_transit"]) if first else "", 1), (f'{r["min"]} / {r["safety"]} / {r["max"]}' if first else "", 1), (chip(r["abc"] or "-") if first else "", 0), (money(r["avg_cost"]) if first else "", 1)]))
    body = (_band("Inventory", i["itemnum"], i["status"], i["status_label"], dup) + _nav(("header", "Item"), ("balances", "Balances by storeroom and bin"), ("related", "Merges"))
            + _card("header", "Item", _grid([("Description", i["description"]), ("Manufacturer", i["manufacturer"]), ("Part number", i["mpn"]), ("Issue unit", i["uom"]), ("Commodity group", i["commodity_group"]),
                                              ("Commodity", i["commodity"]), ("Item status", f'{i["status"]} - {i["status_label"]}'), ("Stock value", money(i["totals"]["value"]))]))
            + _card("balances", f'Balances by storeroom and bin (total {i["totals"]["curbal"]}, reserved {i["totals"]["reserved"]}, available {i["totals"]["available"]})',
                    _table(["Storeroom", "Bin", "Condition", ">Bin balance", ">Current", ">Reserved", ">Available", ">In transit", ">Min / safety / max", "ABC", ">Avg cost"], rooms))
            + _card("related", "Merges", '<div class="small muted">' + (f'This item is {"flagged" if i["duplicate"]["state"] == "proposed" else "retired"} as a duplicate; its Maximo status is {esc(i["status"])}.' if i["duplicate"]
                                                                       else "No duplicate flag on this item.") + "</div>"))
    return f"Item {i['itemnum']}", body


def invuse(t):
    lines = [("", [(esc(l["n"]), 0), (f'<a class="mono" href="{esc(l["item_link"])}">{esc(l["item"])}</a>', 0), (esc(l["qty"]), 1), (f'<span class="mono">{esc(l["from_site"])}/{esc(l["from_storeroom"])}</span> {esc(l["from_bin"] or "")}', 0),
                    ('<span class="arrow">&rarr;</span>', 0), (f'<span class="mono">{esc(l["to_site"])}/{esc(l["to_storeroom"])}</span> {esc(l["to_bin"] or "")}', 0)]) for l in t["lines"]]
    sap = ""
    if t["sap_documents"]:
        rows = [("dim" if d["reversal"] else "", [(sys_badge("SAP"), 0), (esc(d["type"]) + (" (reversal)" if d["reversal"] else ""), 0), (doc(d["number"]), 0), (esc(d["year"] or ""), 0), (f'<span class="mono">{esc(d["step"])}</span>', 0), (esc(d["status"]), 0)])
                for d in t["sap_documents"]]
        sap = _table(["System", "Document", "Number", "Year", "Step", "Status"], rows) + (f'<div class="small muted" style="margin-top:6px">Reference (XBLNR) <span class="doc">{esc(t["xblnr"])}</span></div>' if t["xblnr"] else "")
    else:
        sap = '<div class="small muted">No SAP documents: this transfer was not created by the agent.</div>'
    prop = ""
    if t["proposal"]:
        p = t["proposal"]
        prop = _card("related", "Agent proposal", f'<a class="mono" href="{esc(p["link"])}">{esc(p["id"])}</a> {chip(p["type"].replace("_", " "))} {chip((p["execution_status"] or p["status"]).replace("_", " "))} &middot; <a href="{esc(p["live"])}">Open mission control</a>')
    body = (_band("Inventory usage, transfer", t["invusenum"], t["status"], t["status_label"]) + _nav(("header", "Header"), ("lines", "Lines"), ("sap", "Linked SAP documents"), ("related", "Agent proposal"))
            + _card("header", "Header", _grid([("Use type", t["usetype"]), ("Site", t["site"]), ("From storeroom", t["from_storeroom"]), ("Cross-site", "yes" if t["cross_site"] else "no"), ("Description", t["description"]),
                                                ("Status date", (t["status_date"] or "")[:19]), ("Changed by", t["changed_by"])]))
            + _card("lines", "Lines", _table(["#", "Item", ">Qty", "From", "", "To"], lines)) + _card("sap", "Linked SAP documents", sap) + prop)
    return f"Transfer {t['invusenum']}", body


def asset(a):
    wos = [("", [(f'<a class="mono" href="{esc(w["link"])}">{esc(w["wonum"])}</a>', 0), (esc(w["site"]), 0), (chip(w["status"], STATUS_KIND.get(w["status"], "")), 0), (esc(w["priority"]), 0), (esc(w["description"]), 0)]) for w in a["work_orders"]]
    parts = [("short" if p["available_site"] < 0 else "", [(f'<a class="mono" href="{esc(p["item_link"])}">{esc(p["item"])}</a>', 0), (esc(p["description"]), 0), (chip(p["abc"] or "-"), 0), (esc(", ".join(p["work_orders"])), 0),
                                                           (esc(p["qty_required"]), 1), (esc(p["on_hand_site"]), 1), (esc(p["available_site"]), 1), (esc(p["available_network"]), 1)]) for p in a["spare_parts"]]
    body = (_band("Asset", a["num"], a["criticality"] or "-", "criticality") + _nav(("header", "Header"), ("parts", "Spare parts"), ("wo", "Work orders"))
            + _card("header", "Header", _grid([("Description", a["description"]), ("Unit", a["unit"]), ("Site", a["site"]), ("Criticality", a["criticality"])]))
            + _card("parts", f'Spare parts ({len(parts)})', _table(["Item", "Description", "ABC", "Work orders", ">Required", ">On hand (site)", ">Available (site)", ">Available (network)"], parts)
                    + f'<div class="small muted" style="margin-top:6px">{esc(a["spare_parts_basis"])}</div>')
            + _card("wo", f'Work orders ({len(wos)})', _table(["Work order", "Site", "Status", "Priority", "Description"], wos)))
    return f"Asset {a['num']}", body


def index(wos, items, uses, assets):
    def tbl(head, rows):
        return _table(head, rows)
    w = tbl(["Work order", "Site", "Status", "Asset", "Description"], [("", [(f'<a class="mono" href="/eam/workorder/{esc(x["wonum"])}?site={esc(x["siteid"])}">{esc(x["wonum"])}</a>', 0), (esc(x["siteid"]), 0), (chip(x["status"], STATUS_KIND.get(x["status"], "")), 0),
            (f'<a class="mono" href="/eam/asset/{esc(x.get("assetnum"))}?site={esc(x["siteid"])}">{esc(x.get("assetnum"))}</a>', 0), (esc(x.get("description")), 0)]) for x in wos])
    i = tbl(["Item", "Description", "Status"], [("", [(f'<a class="mono" href="/eam/inventory/{esc(x["itemnum"])}">{esc(x["itemnum"])}</a>', 0), (esc(x["description"]), 0), (chip(x["status"], STATUS_KIND.get(x["status"], "")), 0)]) for x in items])
    t = tbl(["Transfer", "Status", "Site", "Description"], [("", [(f'<a class="mono" href="/eam/invuse/{esc(x["invusenum"])}">{esc(x["invusenum"])}</a>', 0), (chip(x["status"], STATUS_KIND.get(x["status"], "")), 0), (esc(x["siteid"]), 0), (esc(x.get("description")), 0)]) for x in uses])
    a = tbl(["Asset", "Description", "Site", "Criticality"], [("", [(f'<a class="mono" href="/eam/asset/{esc(x["tag"])}">{esc(x["tag"])}</a>', 0), (esc(x["description"]), 0), (esc(x["site"]), 0), (chip(x["criticality"]), 0)]) for x in assets])
    body = ('<h2>EAM records</h2><p class="lead">The maintenance system\'s side: what Maximo shows for the work, stock, transfers and assets the agent acts on.</p>'
            + _nav(("wo", "Work orders"), ("inv", "Inventory"), ("tr", "Transfers"), ("as", "Assets"))
            + _card("wo", f"Work orders ({len(wos)})", w) + _card("inv", f"Inventory ({len(items)} items)", i) + _card("tr", f"Transfers ({len(uses)})", t) + _card("as", f"Assets ({len(assets)})", a))
    return "EAM Records", body


def not_found(what, ident):
    return "Not found", f'<h2>Not found</h2><div class="card">No {esc(what)} <span class="mono">{esc(ident)}</span> in the maintenance system.</div>'
