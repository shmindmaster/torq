"""Read-only integration views for the approval console: /interfaces, /datamap, /approaches, /gotchas and their JSON APIs.

Everything here is GET-only and reads files: the audit logs in runtime/ (never written), config/*.json and the agent source
(so the data map and the code references are generated, not hand-typed). Registered by console/server.py through handle();
inject_nav() adds the four links to the console's left navigation when index.html is served.

  GET /interfaces   /api/interfaces?source=console|live_sap|align|mock_sample[&reads=1]
  GET /datamap      /api/datamap
  GET /approaches   /api/approaches
  GET /gotchas      /api/gotchas

Credentials never reach this module (the audit logger does not record headers or auth), but anything that looks like a
password, token, cookie or API key is still masked to its last four characters before it is sent to the browser."""
import collections
import datetime
import html
import json
import os
import re

HERE = os.path.dirname(os.path.abspath(__file__))
LAB = os.path.dirname(HERE)

# ----------------------------------------------------------------------------------------------------------------- sources
SOURCES = {
    "console": ("runtime", "audit.jsonl", "Console audit (this console, live)"),
    "live_sap": ("runtime", "audit_real.jsonl", "Live S/4HANA runs: sap_real_demo.py and test_real_sap.py (requests only)"),
    "align": ("runtime", "align_audit.jsonl", "Live S/4HANA stock alignment: sap_align.py, movement 561/562"),
    "mock_sample": ("samples", "mock_sto_run.jsonl", "Mock run: STO chain, 311, requisition, compensation (loopback mocks)"),
}


def _source_path(orch, key):
    where, name, _ = SOURCES[key]
    base = orch.cfg.runtime_dir if where == "runtime" else os.path.join(HERE, "samples")
    return os.path.join(base, name)


def _read_jsonl(path):
    out = []
    if not os.path.isfile(path):
        return out
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                row = json.loads(line)
            except ValueError:
                continue
            if isinstance(row, dict):
                out.append(row)
    return out


# ----------------------------------------------------------------------------------------------------------------- masking
SECRET_KEY = re.compile(r"pass|pwd|secret|token|apikey|api_key|cookie|authorization|sessionid|sso|bearer|csrf", re.I)
SECRET_RAW = re.compile(r"(?i)((?:apikey|api_key|password|passwd|pwd|secret|token|x-csrf-token|sap_sessionid\w*|mysapsso2|authorization|bearer|"
                        r"set-cookie|cookie)[\"']?\s*[:=]\s*)(\"(?:[^\"\\]|\\.)*\"|'[^']*'|(?:Basic\s+|Bearer\s+)?[^\"'&<>\s,;}]+)")
SECRET_TAG = re.compile(r"(?is)(<[\w:]*(?:PASSWORD|PASSWD|TOKEN|SECRET|APIKEY|COOKIE)\w*(?:\s[^>]*)?>)([^<]+)")
NOT_SECRET = {"Fetch", "fetch", "Required", "X", ""}  # CSRF handshake words and flags, not values


def mask_value(s):
    s = str(s)
    return "••••" + (s[-4:] if len(s) > 4 else "")


def _mask_match(prefix, val):
    q = val[0] if val[:1] in ("'", '"') and len(val) > 1 and val[-1] == val[0] else ""
    inner = val[1:-1] if q else val
    if inner in NOT_SECRET:
        return prefix + val
    return prefix + q + mask_value(inner) + q


def mask_raw(s):
    if not isinstance(s, str):
        return s
    s = SECRET_RAW.sub(lambda m: _mask_match(m.group(1), m.group(2)), s)
    return SECRET_TAG.sub(lambda m: _mask_match(m.group(1), m.group(2)), s)


def mask_deep(obj):
    """mask_raw over every string in a structure (endpoints, step details, messages): a second net after the key-based mask()."""
    if isinstance(obj, dict):
        return {k: mask_deep(v) for k, v in obj.items()}
    if isinstance(obj, list):
        return [mask_deep(v) for v in obj]
    return mask_raw(obj) if isinstance(obj, str) else obj


def mask(obj, key=""):
    if isinstance(obj, dict):
        return {k: mask(v, k) for k, v in obj.items()}
    if isinstance(obj, list):
        return [mask(v, key) for v in obj]
    if isinstance(obj, str):
        if key and SECRET_KEY.search(key) and obj not in ("", "Fetch", "X", "Required"):
            return mask_value(obj)
        return mask_raw(obj)
    return obj


# ----------------------------------------------------------------------------------------------------------------- tolerant XML
_TOK = re.compile(r"<\?.*?\?>|<!--.*?-->|<(/?)([A-Za-z_][\w:.-]*)([^<>]*?)(/?)>|([^<]+)", re.S)


def parse_xml(s):
    """Small tolerant parser: the audit trims requests to 1500 and responses to 800 characters, so the XML is often cut."""
    root = {"tag": "#root", "children": [], "text": ""}
    stack = [root]
    for m in _TOK.finditer(s or ""):
        close, tag, _attrs, selfc, text = m.groups()
        if text is not None:
            if text.strip():
                stack[-1]["text"] += html.unescape(text)
            continue
        if tag is None:
            continue
        name = tag.split(":")[-1]
        if close:
            for i in range(len(stack) - 1, 0, -1):
                if stack[i]["tag"] == name:
                    del stack[i:]
                    break
            continue
        node = {"tag": name, "children": [], "text": ""}
        stack[-1]["children"].append(node)
        if not selfc:
            stack.append(node)
    return root, len(stack) > 1


def node_val(n):
    if not n["children"]:
        return n["text"].strip()
    if all(c["tag"] == "item" for c in n["children"]):
        return [node_val(c) for c in n["children"]]
    out = {}
    for c in n["children"]:
        out[c["tag"]] = node_val(c)
    return out


def find_nodes(n, tag, skip=None):
    if n["tag"] == tag:
        yield n
    for c in n["children"]:
        if skip and c["tag"] == skip:
            continue
        yield from find_nodes(c, tag, skip)


def soap_function(xml):
    """Returns (function name, params dict, truncated) of a SOAP RFC envelope (request or .Response)."""
    root, cut = parse_xml(xml)
    body = next(find_nodes(root, "Body"), None)
    fn = body["children"][0] if body and body["children"] else None
    if not fn:
        return "", {}, cut
    v = node_val(fn)
    return fn["tag"], (v if isinstance(v, dict) else {}), cut


# ----------------------------------------------------------------------------------------------------------------- SAP knowledge
WRAPPERS = {  # same-LUW wrappers installed by agent/sap_wrappers.py (abap/*.abap): BAPI + COMMIT/ROLLBACK in one request
    "Z_ST_GOODSMVT": "BAPI_GOODSMVT_CREATE", "Z_ST_GOODSMVT_CANCEL": "BAPI_GOODSMVT_CANCEL", "Z_ST_PO_CREATE": "BAPI_PO_CREATE1",
    "Z_ST_DLV_STO": "BAPI_OUTB_DELIVERY_CREATE_STO", "Z_ST_DLV_PGI": "WS_DELIVERY_UPDATE_2", "Z_ST_PR_CREATE": "BAPI_PR_CREATE",
}
STRUCTS = {  # BAPI parameter -> DDIC structure / table type
    "GOODSMVT_HEADER": "BAPI2017_GM_HEAD_01", "GOODSMVT_CODE": "BAPI2017_GM_CODE", "GOODSMVT_ITEM": "BAPI2017_GM_ITEM_CREATE (table)",
    "POHEADER": "BAPIMEPOHEADER", "POHEADERX": "BAPIMEPOHEADERX (change flags)", "POITEM": "BAPIMEPOITEM (table)",
    "POITEMX": "BAPIMEPOITEMX (table, change flags)", "POSCHEDULE": "BAPIMEPOSCHEDULE (table)", "POSCHEDULEX": "BAPIMEPOSCHEDULX (table, change flags)",
    "RETURN": "BAPIRET2", "STOCK_TRANS_ITEMS": "BAPIDLVREFTOSTO (table)", "STO_ITEM": "mock parameter name; real BAPI table is STOCK_TRANS_ITEMS (BAPIDLVREFTOSTO)",
    "VBKOK_WA": "VBKOK (delivery header control)", "REQUISITION_ITEMS": "BAPIEBANC (table)", "FIELDS": "RFC_DB_FLD (table)",
    "OPTIONS": "RFC_DB_OPT (table, WHERE lines of 72 chars)", "DATA": "TAB512 (table)",
}
DDIC = {  # field -> [DDIC name, English]; BAPI and OData names map to the DDIC field they fill
    "MATNR": ["MATNR", "material"], "WERKS": ["WERKS", "plant"], "LGORT": ["LGORT", "storage location"], "BWART": ["BWART", "movement type"],
    "MENGE": ["MENGE", "quantity"], "MEINS": ["MEINS", "base unit of measure"], "EBELN": ["EBELN", "purchasing document"], "EBELP": ["EBELP", "purchasing item"],
    "MBLNR": ["MBLNR", "material document"], "MJAHR": ["MJAHR", "material document year"], "ZEILE": ["ZEILE", "material document item"],
    "UMWRK": ["UMWRK", "receiving/issuing plant"], "UMLGO": ["UMLGO", "receiving/issuing storage location"], "VBELN": ["VBELN", "sales/delivery document"],
    "VBELN_IM": ["VBELN_IM", "delivery (on the material document)"], "POSNR": ["POSNR", "delivery item"], "LFIMG": ["LFIMG", "delivery quantity"],
    "VRKME": ["VRKME", "sales unit"], "VGBEL": ["VGBEL", "reference document (STO)"], "VGPOS": ["VGPOS", "reference item"], "LABST": ["LABST", "unrestricted stock"],
    "XBLNR": ["XBLNR", "reference document number"], "BSART": ["BSART", "purchasing document type"], "RESWK": ["RESWK", "supplying plant"],
    "RESLO": ["RESLO", "issuing storage location"], "EKORG": ["EKORG", "purchasing organization"], "EKGRP": ["EKGRP", "purchasing group"], "BUKRS": ["BUKRS", "company code"],
    "BEDAT": ["BEDAT", "purchasing document date"], "LOEKZ": ["LOEKZ", "deletion indicator"], "EINDT": ["EINDT", "delivery date"], "ETENR": ["ETENR", "schedule line"],
    "VSTEL": ["VSTEL", "shipping point"], "LFART": ["LFART", "delivery type"], "WADAT_IST": ["WADAT_IST", "actual goods issue date"],
    "WBSTK": ["WBSTK", "goods movement status"], "SMBLN": ["SMBLN", "reversed material document"], "BUDAT": ["BUDAT", "posting date"], "BLDAT": ["BLDAT", "document date"],
    "BKTXT": ["BKTXT", "document header text"], "ERFMG": ["ERFMG", "quantity in entry unit"], "ERFME": ["ERFME", "entry unit"], "KZBEW": ["KZBEW", "movement indicator"],
    "IHREZ": ["IHREZ", "your reference"], "BANFN": ["BANFN", "purchase requisition"], "BNFPO": ["BNFPO", "requisition item"],
    # BAPI field names
    "MATERIAL": ["MATNR", "material"], "PLANT": ["WERKS", "plant"], "STGE_LOC": ["LGORT", "storage location"], "MOVE_TYPE": ["BWART", "movement type"],
    "ENTRY_QNT": ["ERFMG", "quantity in entry unit"], "ENTRY_UOM": ["ERFME", "entry unit"], "PO_NUMBER": ["EBELN", "purchase order"], "PO_ITEM": ["EBELP", "PO item"],
    "MOVE_PLANT": ["UMWRK", "receiving plant"], "MOVE_STLOC": ["UMLGO", "receiving storage location"], "PSTNG_DATE": ["BUDAT", "posting date"],
    "DOC_DATE": ["BLDAT", "document date"], "REF_DOC_NO": ["XBLNR", "reference document (agent key)"], "HEADER_TXT": ["BKTXT", "header text"],
    "GM_CODE": ["GMCODE", "goods movement code (01 GR for PO, 04 transfer, 05 other receipt)"], "MVT_IND": ["KZBEW", "movement indicator (B = PO)"],
    "COMP_CODE": ["BUKRS", "company code"], "DOC_TYPE": ["BSART", "PO type (UB = stock transport order)"], "PURCH_ORG": ["EKORG", "purchasing organization"],
    "PUR_GROUP": ["EKGRP", "purchasing group"], "SUPPL_PLNT": ["RESWK", "supplying plant"], "SUPPL_STLOC": ["RESLO", "issuing storage location"], "ISSUE_STLOC": ["RESLO", "issuing storage location"],
    "QUANTITY": ["MENGE", "quantity"], "DELIVERY_DATE": ["EINDT", "delivery date"], "SCHED_LINE": ["ETENR", "schedule line"], "REF_1": ["IHREZ", "your reference"],
    "SHIP_POINT": ["VSTEL", "shipping point"], "DUE_DATE": ["-", "delivery creation due-date selection"], "REF_DOC": ["VGBEL", "STO number"],
    "REF_ITEM": ["VGPOS", "STO item"], "DLV_QTY": ["LFIMG", "delivery quantity"], "SALES_UNIT": ["VRKME", "sales unit"], "DELIVERY": ["VBELN", "delivery"],
    "GI_DATE": ["WADAT_IST", "goods issue date"], "MATERIALDOCUMENT": ["MBLNR", "material document"], "MATDOCUMENTYEAR": ["MJAHR", "year"], "MAT_DOC": ["MBLNR", "material document"], "DOC_YEAR": ["MJAHR", "year"],
    "EXPPURCHASEORDER": ["EBELN", "purchase order created"], "PURCHASEORDER": ["EBELN", "purchase order"], "PREQ_ITEM": ["BNFPO", "requisition item"],
    "STORE_LOC": ["LGORT", "storage location"], "UNIT": ["MEINS", "unit"], "DELIV_DATE": ["EINDT", "delivery date"], "NUMBER": ["BANFN / MSGNR", "number"],
    "TESTRUN": ["-", "simulate only, write nothing"], "VBELN_VL": ["VBELN", "delivery"], "VBTYP_VL": ["VBTYP", "document category (J = delivery)"],
    "WABUC": ["-", "post goods issue"], "QUERY_TABLE": ["TABNAME", "table read"], "FIELDNAME": ["FIELDNAME", "column"], "TEXT": ["-", "WHERE line"],
    "WA": ["-", "row, |-delimited"], "TYPE": ["MSGTY", "message type"], "ID": ["MSGID", "message class"], "MESSAGE": ["-", "message text"],
    # OData (API_MATERIAL_DOCUMENT_SRV / API_MATERIAL_STOCK_SRV)
    "Material": ["MATNR", "material"], "Plant": ["WERKS", "plant"], "StorageLocation": ["LGORT", "storage location"], "GoodsMovementType": ["BWART", "movement type"],
    "QuantityInEntryUnit": ["ERFMG", "quantity in entry unit"], "EntryUnit": ["ERFME", "entry unit"], "IssuingOrReceivingPlant": ["UMWRK", "receiving plant"],
    "IssuingOrReceivingStorageLoc": ["UMLGO", "receiving storage location"], "ReferenceDocument": ["XBLNR", "reference (agent key)"], "PostingDate": ["BUDAT", "posting date"],
    "DocumentDate": ["BLDAT", "document date"], "MaterialDocumentHeaderText": ["BKTXT", "header text"], "GoodsMovementCode": ["GMCODE", "goods movement code"],
    "MaterialDocument": ["MBLNR", "material document"], "MaterialDocumentYear": ["MJAHR", "year"], "InventoryStockType": ["-", "stock type (01 unrestricted)"],
    "MatlWrhsStkQtyInMatBaseUnit": ["LABST", "stock quantity in base unit"],
    # Maximo (English only)
    "itemnum": ["ITEMNUM", "item"], "siteid": ["SITEID", "site"], "location": ["LOCATION", "storeroom"], "fromstoreloc": ["FROMSTORELOC", "from storeroom"],
    "tostoreloc": ["TOSTORELOC", "to storeroom"], "tositeid": ["TOSITEID", "to site"], "usetype": ["USETYPE", "inventory usage type"], "quantity": ["QUANTITY", "quantity"],
    "frombin": ["FROMBIN", "from bin"], "description": ["DESCRIPTION", "description (carries the agent key)"], "status": ["STATUS", "status"],
    "invusenum": ["INVUSENUM", "inventory usage number"], "invuseid": ["INVUSEID", "inventory usage id"], "curbaltotal": ["CURBALTOTAL", "current balance (physical)"],
    "reservedqty": ["RESERVEDQTY", "reserved quantity"], "avblbalance": ["AVBLBALANCE", "available balance"], "curbal": ["CURBAL", "bin balance"],
}
LEGS = [  # id, label, order
    ("reads", "Reads", 0), ("precheck", "Pre-check: live balances", 1), ("sto", "STO create (PO type UB)", 2), ("delivery", "Outbound delivery", 3),
    ("gi641", "641 goods issue", 4), ("gr101", "101 goods receipt", 5), ("one647", "647 one-step transfer", 6), ("m311", "311 transfer posting", 7), ("m309", "309 material-to-material (merge)", 7.5),
    ("align", "561/562 stock alignment", 8), ("pr", "Purchase requisition", 9), ("invuse", "Maximo INVUSE", 10), ("reconcile", "Reconcile", 11),
    ("comp", "Failure and compensation", 12), ("other", "Other", 13),
]
LEG_LABEL = {k: v for k, v, _ in LEGS}
LEG_ORDER = {k: o for k, _, o in LEGS}
STEP_LEG = {"PRECHECK": "precheck", "SAP_PO_CREATE": "sto", "SAP_PO_TESTRUN": "sto", "SAP_PLAN": "sto", "SAP_DELIVERY": "delivery", "SAP_GI_641": "gi641",
            "SAP_GR_101": "gr101", "SAP_647": "one647", "SAP_311": "m311", "SAP_311_PLAN": "m311", "SAP_311_TESTRUN": "m311", "SAP_309": "m309", "SAP_309_PLAN": "m309", "SAP_309_TESTRUN": "m309", "SAP_PR_CREATE": "pr",
            "SAP_PR_PLAN": "pr", "RECONCILE": "reconcile", "FAILED": "comp"}
FM_LEG = {"BAPI_PO_CREATE1": "sto", "BAPI_PO_GETDETAIL": "sto", "BAPI_OUTB_DELIVERY_CREATE_STO": "delivery", "WS_DELIVERY_UPDATE_2": "gi641",
          "BAPI_GOODSMVT_CANCEL": "comp", "WS_REVERSE_GOODS_ISSUE": "comp", "BAPI_PO_CHANGE": "comp", "BAPI_REQUISITION_CREATE": "pr", "BAPI_PR_CREATE": "pr",
          "RFC_READ_TABLE": "reads", "RFC_SYSTEM_INFO": "reads"}
MVT_LEG = {"101": "gr101", "102": "comp", "641": "gi641", "642": "comp", "311": "m311", "312": "comp", "309": "m309", "310": "comp", "647": "one647", "561": "align", "562": "align"}
DOC_TAGS = ["MATERIALDOCUMENT", "MATDOCUMENTYEAR", "EXPPURCHASEORDER", "DELIVERY", "NUMBER", "REV_MATERIALDOCUMENT", "REV_MATDOCUMENTYEAR", "E_MBLNR", "E_MJAHR", "MAT_DOC", "DOC_YEAR"]
NOTE_STATELESS = ("/sap/bc/soap/rfc is stateless: every HTTP call is its own SAP session (no sap-contextid). On the real S/4 this separate "
                  "BAPI_TRANSACTION_COMMIT commits nothing from the previous call. The mock persists staged work by default "
                  "(sap_connector --isolated-sessions reproduces the real behaviour); the fix is a same-LUW Z_ST_* wrapper.")


def protocol(path):
    if path.startswith("/sap/opu/odata"):
        return "OData v2 + CSRF"
    if path.startswith("/sap/bc/soap/rfc"):
        return "SOAP-RFC (/sap/bc/soap/rfc)"
    if path.startswith("/maximo/"):
        return "Maximo REST/OSLC"
    return "HTTP"


def _returns_from(root):
    rows = []
    for rn in find_nodes(root, "RETURN"):
        v = node_val(rn)
        if isinstance(v, list):
            rows += [r for r in v if isinstance(r, dict)]
        elif isinstance(v, dict) and v.get("TYPE") is not None:
            rows.append(v)
    return [{k: r.get(k, "") for k in ("TYPE", "ID", "NUMBER", "MESSAGE")} for r in rows]


def build_card(ev):
    path, method = ev.get("path") or "", ev.get("method") or ""
    system = ev.get("system") or ""
    card = {"ts": ev.get("ts"), "system": "SAP" if system == "SAP" else "Maximo" if system == "MAXIMO" else system, "protocol": protocol(path),
            "method": method, "endpoint": path, "params": mask(ev.get("params")), "status": ev.get("status"), "ms": ev.get("ms"),
            "proposal": ev.get("proposal"), "notes": [], "correlation": [], "op": {}, "is_read": False}
    rq, rs = ev.get("request"), ev.get("response")
    req = {"kind": "none"}
    resp = {"kind": "none", "returns": [], "docs": {}, "truncated": False, "captured": rs is not None}
    if card["protocol"].startswith("SOAP") and isinstance(rq, str):
        fm, params, cut = soap_function(rq)
        wraps = WRAPPERS.get(fm)
        card["op"] = {"kind": "rfc", "name": fm, "wraps": wraps}
        req = {"kind": "soap", "params": [], "truncated": cut or len(rq) >= 1500, "raw": mask_raw(rq)}
        for k, v in params.items():
            kind = "table" if isinstance(v, list) or "(table" in STRUCTS.get(k, "") else "structure" if isinstance(v, dict) else "scalar"
            req["params"].append({"name": k, "kind": kind, "ddic": STRUCTS.get(k, ""), "value": mask(v, k)})
        if fm == "RFC_READ_TABLE":
            card["is_read"] = True
            card["op"]["table"] = params.get("QUERY_TABLE", "")
        elif fm in ("RFC_SYSTEM_INFO", "BAPI_PO_GETDETAIL"):
            card["is_read"] = True
        hdr = params.get("GOODSMVT_HEADER") if isinstance(params.get("GOODSMVT_HEADER"), dict) else {}
        if hdr.get("REF_DOC_NO"):
            card["correlation"].append({"field": "GOODSMVT_HEADER-REF_DOC_NO (XBLNR)", "value": hdr["REF_DOC_NO"]})
        ph = params.get("POHEADER") if isinstance(params.get("POHEADER"), dict) else {}
        if ph.get("REF_1"):
            card["correlation"].append({"field": "POHEADER-REF_1 (IHREZ)", "value": ph["REF_1"]})
        items = params.get("GOODSMVT_ITEM") if isinstance(params.get("GOODSMVT_ITEM"), list) else []
        mvts = sorted({str(i.get("MOVE_TYPE")) for i in items if isinstance(i, dict) and i.get("MOVE_TYPE")})
        if mvts:
            card["op"]["movement"] = ", ".join(mvts)
        card["_leg_hint"] = (MVT_LEG.get(mvts[0]) if mvts else None) or FM_LEG.get(wraps or fm)
        if wraps:
            card["notes"].append(f"{fm} is a same-LUW wrapper: it calls {wraps} and BAPI_TRANSACTION_COMMIT (or ROLLBACK on an E/A/X message) inside one "
                                 f"request, because /sap/bc/soap/rfc is stateless (abap/{fm.lower()}.abap).")
        if fm in ("BAPI_TRANSACTION_COMMIT", "BAPI_TRANSACTION_ROLLBACK"):
            if fm == "BAPI_TRANSACTION_COMMIT":
                card["notes"].append(NOTE_STATELESS)
            card["_commit"] = True
        if str(params.get("TESTRUN", "")).upper() == "X":
            card["simulation"] = True
            card["notes"].append("TESTRUN = X: simulation only. SAP checks the data and posts nothing.")
        if fm == "RFC_READ_TABLE":
            card["notes"].append("Generic table read over RFC: used for reads only (verification after each posting), never for writes.")
        if isinstance(rs, str) and rs:
            _rfm, _rparams, rcut = soap_function(rs)
            root, _ = parse_xml(rs)
            resp = {"kind": "soap", "returns": _returns_from(root), "docs": {}, "truncated": rcut or len(rs) >= 800, "captured": True, "raw": mask_raw(rs)}
            for t in DOC_TAGS:
                n = next(find_nodes(root, t, skip="RETURN"), None)  # NUMBER inside RETURN is a message number, not a document
                if n is not None and n["text"].strip():
                    resp["docs"][t] = n["text"].strip()
            if fm == "RFC_READ_TABLE":
                rows = [node_val(w) for w in find_nodes(root, "WA")]
                resp["rows"] = rows[:5]
                resp["row_count"] = len(rows)
            fault = next(find_nodes(root, "faultstring"), None)
            if fault is not None:
                resp["fault"] = fault["text"].strip()[:300]
    elif card["protocol"].startswith("OData"):
        svc = re.match(r"^/sap/opu/odata/sap/(\w+)/?([^?]*)", path)
        card["op"] = {"kind": "odata", "service": svc.group(1) if svc else "", "entity": (svc.group(2) if svc else "") or "(service root)"}
        if method == "GET":
            card["is_read"] = True
        if card["op"]["entity"] == "(service root)":
            card["notes"].append("CSRF handshake: GET the service root with X-CSRF-Token: Fetch; the token (and session cookie) go back on the POST. "
                                 "Headers are not written to the audit, so no token appears here.")
            card["op"]["csrf"] = "fetch"
            card["is_read"] = False
        elif method == "POST":
            card["op"]["csrf"] = "token sent"
        if isinstance(rq, dict):
            req = {"kind": "json", "body": mask(rq)}
            if rq.get("ReferenceDocument"):
                card["correlation"].append({"field": "ReferenceDocument (XBLNR)", "value": rq["ReferenceDocument"]})
            ti = rq.get("to_MaterialDocumentItem")
            its = (ti.get("results") if isinstance(ti, dict) else ti if isinstance(ti, list) else None) or []
            mv = sorted({str(i.get("GoodsMovementType")) for i in its if isinstance(i, dict)})
            if mv:
                card["op"]["movement"] = ", ".join(mv)
                card["_leg_hint"] = MVT_LEG.get(mv[0])
        if card["op"]["entity"] == "Cancel":
            card["_leg_hint"] = "comp"
        resp = _json_resp(rs, resp)
        d = (resp.get("json") or {}).get("d") if isinstance(resp.get("json"), dict) else None
        if isinstance(d, dict):
            for k in ("MaterialDocument", "MaterialDocumentYear"):
                if d.get(k):
                    resp["docs"][k] = d[k]
    elif card["protocol"].startswith("Maximo"):
        m = re.match(r"^/maximo/(?:api|oslc)/os/(\w+)(?:/(\w+))?", path)
        card["op"] = {"kind": "os", "object": m.group(1) if m else path, "id": m.group(2) if m else None}
        if method == "GET":
            card["is_read"] = True
        if method == "POST" and card["op"].get("id"):
            card["op"]["override"] = "x-method-override: PATCH"
            card["notes"].append("Status change: POST with x-method-override: PATCH and patchtype: MERGE (headers are not in the audit; this is what agent/clients.py sends).")
        if isinstance(rq, dict):
            req = {"kind": "json", "body": mask(rq)}
            if str(rq.get("description", "")).startswith("STO-AGENT"):
                card["correlation"].append({"field": "INVUSE.DESCRIPTION", "value": rq["description"]})
        if (card["op"].get("object") or "").lower() == "mxapiinvuse" and method == "POST":
            card["_leg_hint"] = "invuse"
        resp = _json_resp(rs, resp)
        j = resp.get("json") if isinstance(resp.get("json"), dict) else {}
        for k in ("invusenum", "invuseid", "status"):
            if j.get(k) not in (None, ""):
                resp["docs"][k] = j[k]
        if isinstance(j.get("Error"), dict):
            resp["error"] = {"reasonCode": j["Error"].get("reasonCode"), "message": j["Error"].get("message")}
        if isinstance(j.get("member"), list):
            resp["row_count"] = len(j["member"])
    card["request"], card["response"] = req, resp
    if card["is_read"] and not card.get("_leg_hint"):
        card["_leg_hint"] = "reads"
    if card["proposal"]:
        card["correlation"].append({"field": "proposal (agent)", "value": card["proposal"]})
    return card


def _json_resp(rs, resp):
    if not isinstance(rs, str) or not rs:
        return resp
    resp.update({"kind": "json", "raw": mask_raw(rs), "truncated": len(rs) >= 800})
    try:
        resp["json"] = mask(json.loads(rs))
        resp["truncated"] = False
    except ValueError:
        resp["json"] = None
        for k in ("MaterialDocument", "MaterialDocumentYear", "invusenum"):
            m = re.search(r'"%s"\s*:\s*"?([\w-]+)' % k, rs)
            if m:
                resp["docs"][k] = m.group(1)
    if isinstance(resp.get("json"), dict) and isinstance(resp["json"].get("error"), dict):
        msg = resp["json"]["error"].get("message")
        resp["error"] = {"code": resp["json"]["error"].get("code"), "message": msg.get("value") if isinstance(msg, dict) else msg}
    return resp


# ----------------------------------------------------------------------------------------------------------------- grouping
def _ts_sec(ts):
    m = re.match(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d", str(ts or ""))
    if not m:
        return 0
    return int(datetime.datetime.fromisoformat(m.group(0)).replace(tzinfo=datetime.timezone.utc).timestamp())


def _step_leg(code, status):
    if status == "compensated" or code.startswith(("SAP_REVERSE", "MX_INVUSE_CANCEL", "MX_REVERSE", "SAP_PO_DELETE", "SAP_DELIVERY_NOTE")):
        return "comp"
    if code.startswith("MX_"):
        return "invuse"
    return STEP_LEG.get(code, "other")


def interfaces(orch, source="console", reads=False):
    if source not in SOURCES:
        source = "console"
    events = _read_jsonl(_source_path(orch, source))
    store = {}
    if source == "console":
        try:
            store = dict(orch.store.load())
        except Exception:  # noqa: BLE001
            store = {}
    groups = collections.OrderedDict()
    pending = collections.defaultdict(list)
    last_leg = {}
    st = {"session": None, "last_t": None}

    def group(key, kind):
        if key not in groups:
            groups[key] = {"key": key, "kind": kind, "meta": {}, "steps": [], "cards": [], "decisions": [], "from": (0, 0), "attempts": 0}
        return groups[key]

    def flush(pid, leg, prefer_hint=False):
        for c in pending.pop(pid, []):
            hint = c.pop("_leg_hint", None)
            c["leg"] = ((hint or leg) if prefer_hint else (leg or hint)) or last_leg.get(pid) or "other"
            groups[pid]["cards"].append(c)

    def handle(ev):
        e, pid = ev.get("event"), ev.get("proposal")
        pid = str(pid) if pid not in (None, "") else None
        if e == "proposal_created" and pid:
            g = group(pid, "proposal")
            g["meta"].update({k: ev.get(k) for k in ("type", "item", "qty", "scope", "value", "flags", "parent") if ev.get(k) is not None})
            risk = ev.get("risk")
            g["meta"]["wonum"] = risk.get("wonum") if isinstance(risk, dict) else None
        elif e == "decision" and pid:
            group(pid, "proposal")["decisions"].append({k: ev.get(k) for k in ("ts", "actor", "decision", "reason")})
        elif e == "execution_started" and pid:
            g = group(pid, "proposal")
            flush(pid, None)
            g["meta"].update({"dry_run": ev.get("dry_run"), "attempt": ev.get("attempt"), "key": ev.get("key")})
            g["from"] = (len(g["cards"]), len(g["steps"]))  # the trace covers the latest attempt only
            g["attempts"] += 1
        elif e == "execution_finished" and pid:
            group(pid, "proposal")["meta"]["exec_status"] = ev.get("status")
            flush(pid, None)
        elif e == "http":
            c = build_card(ev)
            if pid:
                group(pid, "proposal")
                pending[pid].append(c)
                return
            t = _ts_sec(ev.get("ts"))
            s = st["session"]
            if s is None or st["last_t"] is None or t - st["last_t"] > 300 or (ev.get("run") and s.get("run") != ev.get("run")):
                s = st["session"] = {"key": f"Session {str(ev.get('ts') or '')[:19].replace('T', ' ')} UTC", "run": ev.get("run")}
            st["last_t"] = t
            key = s["key"]
            g = group(key, "session")
            leg = c.pop("_leg_hint", None)
            if c.pop("_commit", None):
                leg = last_leg.get(key, "other")
            leg = leg or "other"
            if not c["is_read"]:
                last_leg[key] = leg
            c["leg"] = leg
            g["cards"].append(c)
        elif e == "step" and pid:
            g = group(pid, "proposal")
            code = str(ev.get("step") or "")
            leg = _step_leg(code, ev.get("status"))
            flush(pid, leg, prefer_hint=(code == "FAILED"))  # a FAILED step closes whatever leg failed: keep the calls in their own leg
            last_leg[pid] = leg
            doc = ev.get("doc") if isinstance(ev.get("doc"), dict) else None
            g["steps"].append({"leg": leg, **{k: ev.get(k) for k in ("ts", "step", "system", "action", "status", "before", "after", "detail", "dry_run")},
                               "doc": doc})

    for ev in events:
        try:
            handle(ev)
        except Exception:  # noqa: BLE001  one malformed audit line must not take the page down
            continue
    for pid in list(pending):
        flush(pid, None)
    live_runs = _read_jsonl(os.path.join(orch.cfg.runtime_dir, "live_runs.jsonl")) if source == "live_sap" else []
    out = []
    for g in groups.values():
        if not g["cards"] and not g["steps"]:
            continue
        p = store.get(g["key"])
        if isinstance(p, dict):
            g["meta"].update({"from": p.get("from"), "to": p.get("to"), "status": p.get("status")})
            if not g["meta"].get("wonum") and isinstance(p.get("risk"), dict):
                g["meta"]["wonum"] = p["risk"].get("wonum")
        legs = collections.OrderedDict()

        def leg_of(k):
            return legs.setdefault(k, {"id": k, "label": LEG_LABEL.get(k, k), "cards": [], "reads": collections.Counter(), "steps": []})
        for c in g["cards"]:
            c.pop("_leg_hint", None)
            c.pop("_commit", None)
            L = leg_of(c["leg"])
            if c["is_read"] and not reads:
                tgt = c["op"].get("table") or c["op"].get("entity") or c["op"].get("object") or c["op"].get("name") or c["endpoint"]
                L["reads"][f"RFC_READ_TABLE {tgt}" if c["op"].get("table") else f"{c['method']} {tgt}"] += 1
            else:
                L["cards"].append(c)
        for s in g["steps"]:
            leg_of(s["leg"])["steps"].append(s)
        leg_list = list(legs.values()) if g["kind"] == "proposal" else sorted(legs.values(), key=lambda L: LEG_ORDER.get(L["id"], 99))
        for L in leg_list:
            L["reads"] = [{"target": k, "count": v} for k, v in L["reads"].items()]
        docs = []
        if live_runs and g["kind"] == "session" and g["cards"]:
            t0, t1 = _ts_sec(g["cards"][0]["ts"]), _ts_sec(g["cards"][-1]["ts"])
            for r in live_runs:
                tr = _ts_sec(r.get("ts"))
                if tr and t0 - 5 <= tr <= t1 + 120:
                    docs.append(_live_run_docs(r))
        writes = [c for c in g["cards"] if not c["is_read"] and not c.get("simulation")]
        g2 = {"key": g["key"], "kind": g["kind"], "meta": g["meta"], "decisions": g["decisions"], "legs": leg_list, "live_docs": docs,
              "write_count": len(writes), "read_count": sum(1 for c in g["cards"] if c["is_read"]), "attempts": g["attempts"]}
        ci, si = g["from"]
        try:
            g2["trace"] = trace(g2, g["steps"][si:], g["cards"][ci:])
        except Exception as ex:  # noqa: BLE001
            g2["trace"] = {"maximo": "-", "adapter": "-", "bapis": [], "documents": [], "technical": {"state": "none", "label": "-"},
                           "business": {"state": "none", "label": f"Trace unavailable ({type(ex).__name__})"}, "reconcile": {"state": "none", "label": "-"}}
        if g["attempts"] > 1:
            g2["trace"]["note"] = f"{g['attempts']} execution attempts in this log; the strip shows the latest one."
        out.append(g2)
    out.sort(key=lambda g: (0 if g["write_count"] or g["meta"].get("exec_status") else 1))
    return {"source": source, "sources": [{"id": k, "label": v[2], "available": os.path.isfile(_source_path(orch, k))} for k, v in SOURCES.items()],
            "groups": mask_deep(out), "ddic": DDIC, "structs": STRUCTS, "mode": {"sap": orch.cfg.mode("sap"), "maximo": orch.cfg.mode("maximo")}}


def _live_run_docs(r):
    keys = [("po", "STO (UB)"), ("delivery", "delivery"), ("goods_issue_641", "641"), ("goods_receipt_101", "101"), ("document", "material document"),
            ("reversal", "reversal"), ("cancel_101", "102"), ("repost_101", "101 repost")]
    docs = []
    for k, label in keys:
        v = r.get(k)
        if isinstance(v, dict):
            v = v.get("number")
        elif isinstance(v, list):
            v = v[0] if v else None
        if v:
            docs.append({"label": label, "number": str(v)})
    return {"flow": r.get("flow"), "material": r.get("material"), "qty": r.get("qty"), "ts": r.get("ts"), "docs": docs}


def trace(g, steps, cards):
    """Cross-system trace: Maximo record -> adapter -> SAP BAPI -> document -> business status, with technical delivery and business commit apart."""
    m = g["meta"]
    writes = [c for c in cards if not c["is_read"] and not c.get("simulation")]
    sap_w = [c for c in writes if c["system"] == "SAP" and c["op"].get("name") not in ("BAPI_TRANSACTION_COMMIT", "BAPI_TRANSACTION_ROLLBACK")
             and c["op"].get("csrf") != "fetch"]
    mx_w = [c for c in writes if c["system"] == "Maximo"]
    fr = m.get("from") if isinstance(m.get("from"), dict) else {}
    to = m.get("to") if isinstance(m.get("to"), dict) else {}
    mx_docs = [s["doc"]["number"] for s in steps if isinstance(s.get("doc"), dict) and s.get("system") == "MAXIMO" and s["doc"].get("number")]
    parts = [m.get("item") or "", (m["wonum"] if str(m["wonum"]).upper().startswith("WO") else f"WO {m['wonum']}") if m.get("wonum") else ""]
    if fr:
        parts.append(f"{fr.get('site', '')}/{fr.get('storeroom', '')} -> {to.get('site', '')}/{to.get('storeroom', '')}")
    if mx_docs:
        parts.append("INVUSE " + ", ".join(dict.fromkeys(mx_docs)))
    mx_rec = "  ".join(x for x in parts if x) or ("Maximo not involved" if not mx_w else "INVUSE")
    wrappers = sorted({c["op"].get("name") for c in sap_w if c["op"].get("wraps")})
    odata = any(c["protocol"].startswith("OData") for c in sap_w)
    sep_commit = any(c["op"].get("name") == "BAPI_TRANSACTION_COMMIT" for c in writes)
    if wrappers:
        adapter = "agent/sap_real.py: SOAP-RFC, same-LUW wrappers " + ", ".join(wrappers)
    elif odata or sep_commit:
        adapter = "agent/clients.py: OData v2 + SOAP-RFC (mock path)"
    else:
        adapter = "agent/clients.py (Maximo REST)" if mx_w else "agent/clients.py"
    bapis = []
    for c in sap_w:
        op = c["op"]
        n = op.get("wraps") or op.get("name") or (f"{op.get('service')} {op.get('entity')}" if op.get("kind") == "odata" else c["endpoint"])
        if op.get("movement"):
            n += f" ({op['movement']})"
        if n not in bapis:
            bapis.append(n)
    if mx_w:
        bapis.append("Maximo mxapiinvuse POST" + (" + PATCH status" if any(c["op"].get("override") for c in mx_w) else ""))
    docs = [f"{s['doc'].get('type')} {s['doc'].get('number')}" + (f"/{s['doc']['year']}" if s["doc"].get("year") else "")
            for s in steps if isinstance(s.get("doc"), dict) and s.get("system") == "SAP" and s["doc"].get("number")]
    if not steps:
        for c in sap_w:
            for k, v in c["response"].get("docs", {}).items():
                if k in ("MATERIALDOCUMENT", "EXPPURCHASEORDER", "DELIVERY", "MaterialDocument", "NUMBER", "REV_MATERIALDOCUMENT", "MAT_DOC"):
                    docs.append(f"{k} {v}")
    for d in g.get("live_docs") or []:
        docs += [f"{x['label']} {x['number']}" for x in d["docs"]]
    http_fail = [c for c in writes if (c.get("status") or 0) >= 400]
    ret_err = [c for c in writes if any(r.get("TYPE") in ("E", "A") for r in c["response"].get("returns", []))]
    captured = any(c["response"].get("captured") for c in writes)
    compensated = any(s["status"] == "compensated" for s in steps)
    statuses = {s["step"]: s["status"] for s in steps}
    if not writes:
        tech = {"state": "none", "label": "No writes (reads only)"}
    elif http_fail:
        tech = {"state": "failed", "label": f"{len(http_fail)} of {len(writes)} write calls failed at HTTP level"}
    else:
        tech = {"state": "ok", "label": f"Delivered: {len(writes)} write call(s), all HTTP 2xx"}
    if not writes:
        biz = {"state": "none", "label": "Nothing to commit"}
    elif ret_err:
        biz = {"state": "failed", "label": "Not committed: BAPIRET2 TYPE E/A in RETURN on an HTTP 200 reply"}
    elif compensated:
        biz = {"state": "warn", "label": "Committed, then reversed by compensation"}
    elif not captured:
        biz = {"state": "info", "label": "Responses not captured in this audit" + ("; documents from live_runs.jsonl" if docs else "")}
    elif sep_commit and not wrappers:
        biz = {"state": "warn", "label": "Committed on the mock only: a separate-call BAPI_TRANSACTION_COMMIT is lost on stateless SOAP-RFC"}
    elif docs:
        biz = {"state": "ok", "label": "Committed: document number returned" + (" (same-LUW wrapper)" if wrappers else "")}
    else:
        biz = {"state": "warn", "label": "No document number seen"}
    if statuses.get("RECONCILE") == "ok":
        rec = {"state": "ok", "label": "Verified: both systems moved by the same quantity" if mx_w else "Verified"}
    elif statuses.get("RECONCILE") == "failed":
        rec = {"state": "failed", "label": "Reconcile failed"}
    elif compensated:
        rec = {"state": "warn", "label": "Unwound: " + ", ".join(s["step"] for s in steps if s["status"] == "compensated")}
    else:
        rec = {"state": "none", "label": "Not reconciled in this record" if writes else "-"}
    return {"maximo": mx_rec, "adapter": adapter, "bapis": bapis, "documents": docs, "technical": tech, "business": biz, "reconcile": rec}


# ----------------------------------------------------------------------------------------------------------------- code helpers
def _src(rel):
    try:
        with open(os.path.join(LAB, rel), encoding="utf-8") as f:
            return f.read()
    except OSError:
        return ""


def code_ref(rel, pattern):
    """'agent/executor.py:58' for the first line matching pattern (regex), or None when the code no longer has it."""
    rx = re.compile(pattern)
    for i, line in enumerate(_src(rel).splitlines(), 1):
        if rx.search(line):
            return f"{rel}:{i}"
    return None


def _refs(*pairs):
    return [r for r in (code_ref(f, p) for f, p in pairs) if r]


def _split_fields(sel):
    out, depth, cur = [], 0, ""
    for ch in sel:
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
        if ch == "," and depth == 0:
            out.append(cur)
            cur = ""
        else:
            cur += ch
    return out + ([cur] if cur else [])


# ----------------------------------------------------------------------------------------------------------------- data map
def datamap(orch):
    cfg = orch.cfg
    sap_real, clients, analysis, executor = _src("agent/sap_real.py"), _src("agent/clients.py"), _src("agent/analysis.py"), _src("agent/executor.py")
    rfc_tables = collections.OrderedDict()
    for t, f in re.findall(r'_rows\("(\w+)",\s*\[([^\]]*)\]', sap_real):
        cols = re.findall(r'"(\w+)"', f)
        rfc_tables.setdefault(t, [])
        rfc_tables[t] += [c for c in cols if c not in rfc_tables[t]]
    odata = {"services": sorted(set(re.findall(r"/sap/opu/odata/sap/(\w+)", clients))), "entities": sorted(set(re.findall(r'"(A_\w+)"', clients)))}
    fms = sorted(set(re.findall(r'soap\("(\w+)"', clients + sap_real)) | set(re.findall(r'^WRAP_\w+\s*=\s*"(\w+)"', sap_real, re.M)) | {"RFC_READ_TABLE"})
    selects = {k: "".join(re.findall(r'"([^"]*)"', v)) for k, v in re.findall(r'^(\w+_SELECT)\s*=\s*\(?((?:"[^"]*"\s*)+)\)?', analysis, re.M)}
    item_sel = re.search(r'query\("mxapiitem",\s*select="([^"]+)"', analysis)
    mx_os = sorted(set(re.findall(r'query\("(mxapi\w+)"', analysis + clients + executor)) | set(re.findall(r'"/maximo/api/os/(mxapi\w+)', clients)))
    pay = re.search(r"payload = \{(.*?)\n\s*rec = ", executor, re.S)
    invuse_fields = list(dict.fromkeys(re.findall(r'"(\w+)":', pay.group(1)))) if pay else []
    mm_all = {}
    try:
        with open(os.path.join(LAB, "config", "material_map.json"), encoding="utf-8") as f:
            mm_all = json.load(f)
    except (OSError, ValueError):
        pass
    active = "real_map" if cfg.sap_mode == "real" else "map"
    mm = mm_all.get(active) or {}
    sap_objects = [
        {"id": "MATDOC", "title": "MATDOC (material documents)", "fields": ["MBLNR", "MJAHR", "ZEILE", "BWART", "MATNR", "WERKS", "LGORT", "XBLNR"],
         "note": "S/4HANA material document table (SAP Note 2206980); written by every goods movement.", "used": "written via BAPIs"},
        {"id": "MKPF/MSEG", "title": "MKPF / MSEG (compat views)", "fields": list(dict.fromkeys(rfc_tables.get("MKPF", []) + rfc_tables.get("MSEG", []))),
         "note": "Served from MATDOC (NSDM_V_MKPF; NSDM_E_MSEG). Read live: duplicate check on XBLNR, 641 by VBELN_IM.", "used": "live read" if "MSEG" in rfc_tables else "no"},
        {"id": "MARD", "title": "MARD (storage location stock)", "fields": rfc_tables.get("MARD", ["MATNR", "WERKS", "LGORT", "LABST"]),
         "note": "Compatibility view NSDM_V_MARD; quantities computed from MATDOC_EXTRACT. LABST = unrestricted.", "used": "live read" if "MARD" in rfc_tables else "no"},
        {"id": "MARA/MARC", "title": "MARA / MARC (material, plant)", "fields": ["MATNR", "MEINS", "WERKS"],
         "note": "Not read by the agent; material numbers come from config/material_map.json.", "used": "config only"},
        {"id": "EKKO/EKPO/EKET", "title": "EKKO / EKPO / EKET (STO)", "fields": list(dict.fromkeys(rfc_tables.get("EKKO", []) + rfc_tables.get("EKPO", []) + rfc_tables.get("EKET", []))),
         "note": "Written by BAPI_PO_CREATE1 (type UB), read back to prove the PO persisted.", "used": "live write+read" if "EKKO" in rfc_tables else "write"},
        {"id": "LIKP/LIPS", "title": "LIKP / LIPS (delivery)", "fields": list(dict.fromkeys(rfc_tables.get("LIKP", []) + rfc_tables.get("LIPS", []))),
         "note": "Written by BAPI_OUTB_DELIVERY_CREATE_STO; goods issue by WS_DELIVERY_UPDATE_2.", "used": "live write+read" if "LIKP" in rfc_tables else "write"},
        {"id": "ODATA", "title": "OData v2 (mock path)", "fields": odata["entities"],
         "note": "Services " + ", ".join(odata["services"]) + "; proven against the mock only.", "used": "mock-proven"},
    ]
    canonical = [
        {"id": "part", "title": "Part", "fields": ["item = Maximo ITEMNUM", "material = cfg.material(item)", "uom = cfg.uom(item), default EA", "criticality (abctype)", "unit_cost (avgcost)"],
         "source": _refs(("agent/config.py", r"def material\("), ("agent/config.py", r"def uom\("))},
        {"id": "stock", "title": "Stock position", "fields": ["(item, storeroom)", "curbal (physical)", "reserved", "available = curbal - reserved", "in_transit (INVUSE SHIPPED)", "sap_qty (unrestricted)"],
         "source": _refs(("agent/analysis.py", r'"available": cur - res'), ("agent/analysis.py", r"drift = "))},
        {"id": "proposal", "title": "Proposal", "fields": ["id, key (idempotency)", "type, scope", "from/to: site, storeroom, plant, sloc", "qty, value, risk (WO)", "approval, decisions"],
         "source": _refs(("agent/analysis.py", r"key = idem_key\("))},
        {"id": "transfer", "title": "Transfer execution", "fields": ["ref = key + attempt", "steps: system, step, doc no./year", "before / after quantities", "reconcile checks", "compensations"],
         "source": _refs(("agent/executor.py", r'ref = f"\{key\}\{attempt'), ("agent/executor.py", r"def _step\("))},
    ]
    maximo_objects = [
        {"id": "ITEM", "title": "ITEM (mxapiitem)", "fields": _split_fields(item_sel.group(1)) if item_sel else ["itemnum"], "used": "mock read"},
        {"id": "INVENTORY", "title": "INVENTORY (mxapiinventory)", "fields": [f for f in _split_fields(selects.get("STOCK_SELECT", "")) if "{" not in f], "used": "mock read"},
        {"id": "INVBALANCES", "title": "INVBALANCES (child of INVENTORY)", "fields": ["binnum", "curbal"], "used": "mock read"},
        {"id": "INVUSE", "title": "INVUSE + INVUSELINE (mxapiinvuse)", "fields": invuse_fields, "used": "mock write"},
        {"id": "WORKORDER", "title": "WORKORDER (mxapiwodetail)", "fields": [f for f in _split_fields(selects.get("WO_SELECT", "")) if "{" not in f] + ["wpmaterial{itemnum,location,itemqty,...}"],
         "used": "mock read"},
    ]
    links = [["MATDOC", "MKPF/MSEG"], ["MARD", "stock"], ["ODATA", "stock"], ["MKPF/MSEG", "transfer"], ["EKKO/EKPO/EKET", "transfer"], ["LIKP/LIPS", "transfer"],
             ["MARA/MARC", "part"], ["part", "ITEM"], ["stock", "INVENTORY"], ["stock", "INVBALANCES"], ["transfer", "INVUSE"], ["proposal", "WORKORDER"]]
    org_rows = [{"sap": f"BUKRS {cfg.mapping.get('company_code')}", "maximo": f"ORGID {cfg.mapping.get('organization')}", "note": "company code <-> organization"}]
    for p in sorted({s["plant"] for s in cfg.storerooms}):
        org_rows.append({"sap": f"WERKS {p}", "maximo": "SITEID " + ", ".join(sorted({s["site"] for s in cfg.storerooms if s["plant"] == p})), "note": "plant <-> site"})
    for s in cfg.storerooms:
        org_rows.append({"sap": f"LGORT {s['plant']}/{s['sloc']}", "maximo": f"LOCATION {s['site']}/{s['storeroom']}", "note": "storage location <-> storeroom"})
    org = {"purch_org": cfg.mapping.get("purch_org"), "pur_group": cfg.mapping.get("pur_group"), "shipping_point": cfg.mapping.get("shipping_point"), "rows": org_rows}
    fields = [
        {"sap": "MATNR", "maximo": "ITEMNUM", "lab": f"config/material_map.json '{active}' ({len(mm)} entries" + ("; empty = identity" if not mm else "") + ")", "used": "yes"},
        {"sap": "MEINS / BSTME", "maximo": "ISSUEUNIT / ORDERUNIT", "lab": "cfg.uom(item): material_map may carry {material, uom}; default EA. No BOX/EA conversion.", "used": "partial"},
        {"sap": "VERPR / STPRS", "maximo": "AVGCOST / STDCOST", "lab": "Value = qty x Maximo avgcost; SAP prices are not read.", "used": "Maximo side"},
        {"sap": "MAKTX", "maximo": "DESCRIPTION", "lab": "Maximo description only; SAP text not read.", "used": "no"},
        {"sap": "EBELN / EBELP", "maximo": "PONUM / POLINENUM", "lab": "The STO exists only in SAP; Maximo gets an INVUSE TRANSFER, not a PO.", "used": "no"},
        {"sap": "BANFN", "maximo": "PRNUM", "lab": f"Requisition created in SAP only (policy requisition_system = {cfg.policy.get('requisition_system')}).", "used": "no"},
        {"sap": "XBLNR (REF_DOC_NO)", "maximo": "INVUSE.DESCRIPTION", "lab": "Agent key + attempt in both: correlation and duplicate check.", "used": "yes"},
    ]
    conversions = [
        {"name": "ALPHA (leading zeros)", "detail": "MATNR uses the ALPHA exit: purely numeric material numbers are zero-padded internally. The lab's materials are "
         "alphanumeric (" + (", ".join(str(v) for v in list(mm.values())[:3]) or "identity item numbers") + "), so ALPHA leaves them as typed. "
         "Document numbers keep their zeros: delivery VBELN is 10 digits (0080006776), PO item EBELP '00010', delivery reference item POSNR 6 digits via zfill(6).",
         "source": _refs(("agent/sap_real.py", r"zfill\("))},
        {"name": "Units of measure", "detail": "ENTRY_UOM / EntryUnit = cfg.uom(item), default EA; the delivery uses the STO line's EKPO-MEINS as SALES_UNIT. "
         "Maximo quantities are taken as EA; there is no issue-unit or order-unit conversion.", "source": _refs(("agent/config.py", r"def uom"), ("agent/sap_real.py", r"SALES_UNIT"))},
        {"name": "Dates", "detail": f"SAP posting date = SAP_POSTING_DATE (real-mode default 2026-04-30, the open MM period); due dates use today. Active: {cfg.posting_date}.",
         "source": _refs(("agent/config.py", r"SAP_POSTING_DATE"))},
        {"name": "Quantities", "detail": "Sent as f'{qty:g}' (no trailing zeros); SAP answers with 3 decimals (4.000).", "source": _refs(("agent/sap_real.py", r'"ENTRY_QNT": f"'))},
    ]
    stock = {
        "sap": [{"name": "Unrestricted (MARD-LABST, stock type 01)", "lab": "read: MARD via RFC_READ_TABLE (real) or A_MatlStkInAcctMod type 01 (mock)"},
                {"name": "Quality inspection (MARD-INSME)", "lab": "not read"}, {"name": "Blocked (MARD-SPEME)", "lab": "not read"},
                {"name": "Stock in transit after 641", "lab": "not read in SAP; in transit comes from Maximo INVUSE SHIPPED"}],
        "maximo": [{"name": "CURBALTOTAL (physical)", "lab": "read"}, {"name": "RESERVEDQTY", "lab": "read"},
                   {"name": "available", "lab": "computed: curbal - reserved (avblbalance also read)"}],
        "example": None,
        "drift_rule": "Drift compares SAP unrestricted with Maximo curbal + in transit, so quality-inspection or blocked stock in SAP would surface as drift.",
        "source": _refs(("agent/analysis.py", r'"available": cur - res'), ("agent/analysis.py", r"drift = ")),
    }
    try:
        for p in orch.store.load().values():
            to = (p.get("evidence") or {}).get("to") or {}
            if p.get("item") == "BLT-B68" and to.get("curbal") is not None:
                stock["example"] = {"item": "BLT-B68", "storeroom": to.get("storeroom"), "curbal": to.get("curbal"), "reserved": to.get("reserved"),
                                    "available": to.get("available"), "sap_qty": to.get("sap_qty")}
                break
    except Exception:  # noqa: BLE001
        pass
    identity = {"maximo": "Maximo keys are site-scoped: a work order number or storeroom name can repeat across sites, so a cross-system key needs "
                "source system + instance + org + site + object type + id.",
                "lab": "The agent's key is sha256(type, item, from storeroom, to storeroom, qty, date)[:12] and uses storeroom names without SITEID. That is safe here "
                "because the three storerooms have unique names; a production key would add siteid and orgid.",
                "source": _refs(("agent/analysis.py", r"key = idem_key\("))}
    return {"org": org, "fields": fields, "sap": sap_objects, "lab": canonical, "maximo": maximo_objects, "links": links, "material_map": {"active": active, "map": mm},
            "rfc_tables": rfc_tables, "fms": fms, "odata": odata, "maximo_os": mx_os, "conversions": conversions, "stock": stock, "identity": identity,
            "mode": {"sap": cfg.mode("sap"), "maximo": cfg.mode("maximo")}}


def datamap_svg(d):
    """Three-column diagram (SAP | lab | Maximo), sized from the generated data; colours are the console's CSS variables."""
    W, colx, colw = 1060, [10, 396, 728], [300, 266, 322]
    titles = ["SAP S/4HANA", "Lab canonical objects", "IBM Maximo Manage"]
    cols = [d["sap"], d["lab"], d["maximo"]]
    pos, parts, ymax = {}, [], 0
    for ci, objs in enumerate(cols):
        y = 48
        for o in objs:
            fl = o["fields"][:6]
            h = 30 + 15 * len(fl) + (14 if len(o["fields"]) > 6 else 0)
            x, w = colx[ci], colw[ci]
            pos[o["id"]] = (x, y, w, h)
            used = str(o.get("used", ""))
            stroke = "var(--accent)" if ci == 1 else ("var(--ok)" if used.startswith(("live", "written")) else "var(--low)" if "mock" in used else "var(--border)")
            parts.append(f'<rect x="{x}" y="{y}" width="{w}" height="{h}" rx="8" fill="var(--panel)" stroke="{stroke}" stroke-width="1.6"/>'
                         f'<text x="{x + 10}" y="{y + 19}" font-weight="650" font-size="12.5" fill="var(--text)">{html.escape(o["title"])}</text>')
            if used and ci != 1:
                parts.append(f'<text x="{x + w - 8}" y="{y + 19}" text-anchor="end" font-size="10.5" fill="var(--muted)">{html.escape(used)}</text>')
            for i, f in enumerate(fl):
                parts.append(f'<text x="{x + 12}" y="{y + 37 + 15 * i}" font-size="11" font-family="ui-monospace,Consolas,monospace" fill="var(--muted)">{html.escape(str(f)[:42])}</text>')
            if len(o["fields"]) > 6:
                parts.append(f'<text x="{x + 12}" y="{y + 37 + 15 * len(fl)}" font-size="10.5" fill="var(--muted)">+{len(o["fields"]) - 6} more fields</text>')
            y += h + 12
        ymax = max(ymax, y)
    lines = []
    for a, b in d["links"]:
        if a not in pos or b not in pos:
            continue
        ax, ay, aw, ah = pos[a]
        bx, by, bw, bh = pos[b]
        if ax == bx:
            lines.append(f'<path d="M{ax + aw - 24},{ay + ah} L{bx + bw - 24},{by}" stroke="var(--muted)" stroke-dasharray="3 3" fill="none" marker-end="url(#ah)"/>')
            continue
        if ax > bx:
            ax, ay, aw, ah, bx, by, bw, bh = bx, by, bw, bh, ax, ay, aw, ah
        x1, y1, x2, y2 = ax + aw, ay + ah / 2, bx, by + bh / 2
        mx = (x1 + x2) / 2
        lines.append(f'<path d="M{x1},{y1:.0f} C{mx:.0f},{y1:.0f} {mx:.0f},{y2:.0f} {x2},{y2:.0f}" stroke="var(--accent)" stroke-opacity=".5" stroke-width="1.5" fill="none"/>')
    head = "".join(f'<text x="{colx[i]}" y="28" font-size="12.5" font-weight="700" fill="var(--muted)" letter-spacing=".6">{t.upper()}</text>' for i, t in enumerate(titles))
    lg = ymax + 6
    legend = (f'<g font-size="11" fill="var(--muted)"><rect x="10" y="{lg}" width="12" height="12" rx="3" fill="none" stroke="var(--ok)" stroke-width="1.6"/>'
              f'<text x="28" y="{lg + 10}">used live on the S/4 appliance</text><rect x="230" y="{lg}" width="12" height="12" rx="3" fill="none" stroke="var(--low)" stroke-width="1.6"/>'
              f'<text x="248" y="{lg + 10}">proven against the mock</text><rect x="420" y="{lg}" width="12" height="12" rx="3" fill="none" stroke="var(--border)" stroke-width="1.6"/>'
              f'<text x="438" y="{lg + 10}">not read by the agent</text></g>')
    return (f'<svg viewBox="0 0 {W} {lg + 20}" width="100%" role="img" aria-label="SAP, lab and Maximo data map" xmlns="http://www.w3.org/2000/svg" '
            f'font-family="system-ui,Segoe UI,sans-serif"><defs><marker id="ah" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="7" markerHeight="7" orient="auto">'
            f'<path d="M0,0 L8,4 L0,8 z" fill="var(--muted)"/></marker></defs>{head}{"".join(lines)}{"".join(parts)}{legend}</svg>')


# ----------------------------------------------------------------------------------------------------------------- approaches
def _count_calls(orch):
    c = collections.Counter()
    for key in SOURCES:
        p = _source_path(orch, key)
        if not os.path.isfile(p):
            continue
        with open(p, encoding="utf-8", errors="replace") as f:
            for line in f:
                if '"event": "http"' not in line:
                    continue
                m = re.search(r"<urn:(\w+)", line)
                c[(key, m.group(1) if m else "ODATA" if "/sap/opu/odata" in line else "MAXIMO" if "/maximo/" in line else "OTHER")] += 1
    return c


def approaches(orch):
    c = _count_calls(orch)
    live = ("live_sap", "align", "console")
    live_wrap = sum(v for (k, fm), v in c.items() if k in live and fm.startswith("Z_ST_"))
    live_rt = sum(v for (k, fm), v in c.items() if k in live and fm == "RFC_READ_TABLE")
    mock_odata = sum(v for (k, fm), v in c.items() if fm == "ODATA")
    mx_calls = sum(v for (k, fm), v in c.items() if fm == "MAXIMO")
    sap = [
        {"method": "BAPI over SOAP-RFC (/sap/bc/soap/rfc) with Z_ST_* same-LUW wrappers", "status": "live",
         "why": "Synchronous, approval-gated posting with the document number in the reply. The wrapper puts BAPI and COMMIT in one LUW because the endpoint is stateless.",
         "evidence": f"{live_wrap} wrapper calls in the live audits; documents in runtime/live_runs.jsonl", "source": _refs(("agent/sap_real.py", r"^WRAP_GM ="))},
        {"method": "OData v2: API_MATERIAL_DOCUMENT_SRV (A_MaterialDocumentHeader with CSRF) and API_MATERIAL_STOCK_SRV", "status": "mock",
         "why": "The released S/4 API path. The same client code runs against the mock: CSRF fetch, token on the POST, ReferenceDocument duplicate check. Not activated on the lab appliance.",
         "evidence": f"{mock_odata} OData calls in the mock sample", "source": _refs(("agent/clients.py", r"def fetch_csrf"))},
        {"method": "RFC_READ_TABLE", "status": "live-read",
         "why": "Used for reads only, because the OData services are not registered on the appliance: MARD, MKPF/MSEG, EKKO/EKPO/EKET, LIKP/LIPS. Never for writes. "
                "It is not a released API; production reads belong on a released API or CDS view.",
         "evidence": f"{live_rt} calls in the live audits", "source": _refs(("agent/sap_real.py", r"def _read_table_raw"))},
        {"method": "Native RFC (PyRFC / NW RFC SDK)", "status": "no",
         "why": "A stateful session would remove the need for wrappers, but it needs the SAP NW RFC SDK on the agent host and the RFC gateway port open; HTTPS was enough."},
        {"method": "IDoc / ALE", "status": "no",
         "why": "Suits asynchronous master-data and EDI flows; this agent needs a synchronous, approval-gated posting with an immediate document number."},
        {"method": "SLT / CDC replication", "status": "no",
         "why": "Replicates tables for analytics. It cannot post a goods movement, and the agent only needs live balances at decision time."},
        {"method": "Direct table writes (MATDOC, MARD, EKKO)", "status": "never",
         "why": "Bypasses SAP business logic, number ranges, FI postings and authorizations. Unsupported, and it corrupts the books."},
    ]
    maximo = [
        {"method": "REST/OSLC JSON API (/maximo/api/os/mxapi*, apikey header, lean=1)", "status": "mock",
         "why": "Synchronous reads and INVUSE writes that still run through MBO rules (permissions, domains, status). The trial user has no inventory or work-order access, so only the mock proves it.",
         "evidence": f"{mx_calls} Maximo calls in the audits, all against the loopback mock", "source": _refs(("agent/clients.py", r"class Maximo"))},
        {"method": "MIF object structures", "status": "mock",
         "why": "The REST API is served by object structures. The lab uses the REST structures mxapiitem, mxapiinventory, mxapiwodetail and mxapiinvuse; these follow IBM's MXAPI "
                "naming but are not confirmed on a real instance. The connector's own structures are MXITEM, MXINVENTORY, MXINVBAL and the like."},
        {"method": "Enterprise services (inbound, queued)", "status": "no",
         "why": "Asynchronous: the agent would not get the INVUSE number and status back in the same call, and it reconciles immediately after posting."},
        {"method": "Publish channels (outbound, queued)", "status": "no",
         "why": "The lab polls with a scan. In production, a publish channel on inventory and INVUSE changes is the right trigger for a rescan."},
        {"method": "Invocation channels (outbound, synchronous)", "status": "no", "why": "Not needed: the agent drives both systems, and Maximo never calls SAP itself."},
        {"method": "Interface tables MXIN_INTER_TRANS / MXOUT_INTER_TRANS (linked by TRANSID)", "status": "no",
         "why": "Queue-based staging for database-oriented middleware. MIF and MBO validation still run, but it is asynchronous, and the agent has HTTP access."},
        {"method": "IBM Maximo Connector for SAP (formerly Maximo Enterprise Adapter for SAP)", "status": "no",
         "why": "Packaged interfaces such as MXPR_TOSAP05 and MXINVBAL_FRSAP05 over SAP PI/PO (SAP BTP CPI is also supported), with ZBC_* ABAP programs on the SAP side. "
                "It calls the same BAPIs: BAPI_PO_CREATE1, BAPI_GOODSMVT_CREATE, and BAPI_REQUISITION_CREATE for PRs (or BAPI_PR_CREATE when ZBC_SAPMXCONFIG.BAPIME51N = X). "
                "It is the right choice where it is already installed; it is out of scope for a lab agent."},
        {"method": "Direct database writes (INVBALANCES, MATUSETRANS)", "status": "never",
         "why": "Skips MBO validation, status, security and the audit trail, so balances and transactions disagree."},
    ]
    models = [
        {"id": "A", "name": "SAP-centric", "assets": "Maximo", "material": "SAP", "pr": "Maximo -> SAP", "purchasing": "SAP", "receiving": "SAP", "finance": "SAP"},
        {"id": "B", "name": "Hybrid", "assets": "Maximo", "material": "Maximo", "pr": "Maximo -> SAP", "purchasing": "SAP", "receiving": "Maximo / SAP", "finance": "SAP"},
        {"id": "C", "name": "Maximo-centric", "assets": "Maximo", "material": "Maximo", "pr": "Maximo", "purchasing": "Maximo", "receiving": "Maximo", "finance": "SAP"},
        {"id": "D", "name": "Both EAM systems active", "assets": "SAP PM and Maximo", "material": "both", "pr": "both", "purchasing": "SAP", "receiving": "both", "finance": "SAP"},
    ]
    pol = orch.cfg.policy
    evidence = [
        {"fact": "Work orders and their material demand are read from Maximo only (mxapiwodetail).", "source": _refs(("agent/analysis.py", r'query\("mxapiwodetail"'))},
        {"fact": "Detection runs on Maximo inventory: balances, reservations, safety stock and E&O idle months, so MRO inventory is planned in Maximo.",
         "source": _refs(("agent/analysis.py", r'query\("mxapiinventory"'))},
        {"fact": f"Requisitions are created in SAP (policy requisition_system = {pol.get('requisition_system')}); Maximo gets no PR.",
         "source": _refs(("agent/executor.py", r"BAPI_REQUISITION_CREATE \+ commit"))},
        {"fact": "Purchasing is in SAP: the STO is a PO of type UB.", "source": _refs(("agent/executor.py", r"Create STO \(PO type UB\)"))},
        {"fact": "Receiving posts in both systems: SAP 101 goods receipt and Maximo INVUSE COMPLETE, then a reconcile.",
         "source": _refs(("agent/executor.py", r'"SAP_GR_101"'), ("agent/executor.py", r'"MX_INVUSE_COMPLETE"'))},
        {"fact": "Valuation and finance stay in SAP: the agent posts no GL or cost postings.", "source": []},
    ]
    follows = "B" if pol.get("requisition_system") == "SAP" else "C"
    return {"sap": sap, "maximo": maximo, "models": models, "follows": follows, "evidence": evidence,
            "note": "The code follows Model B (Hybrid). Maximo plans work orders and MRO inventory; SAP owns requisitions, purchasing (the STO) and finance; receiving "
                    "posts in both. One difference from the textbook B: the agent creates the requisition in SAP directly, instead of a Maximo PR sent to SAP."}


# ----------------------------------------------------------------------------------------------------------------- gotchas
def gotchas(orch):
    cfg = orch.cfg
    return [
        {"id": "double", "title": "Double posting", "status": "handled",
         "risk": "The same transfer posted twice (retry, double click, replay), or a Maximo issue posted to FI once by the goods movement and again through a separate GL transaction interface.",
         "lab": "An idempotency ledger per proposal key refuses a second execute before anything is sent. Before a 311, SAP is checked for a document with the same reference "
                "(XBLNR / ReferenceDocument). A Maximo INVUSE found by its description 'STO-AGENT <key><attempt>' is reused, not recreated. The agent posts no GL "
                "transactions, so that double-FI path does not exist here.",
         "source": _refs(("agent/executor.py", r"Refused: request key"), ("agent/executor.py", r"dup = self.sap.matdoc_by_ref"), ("agent/executor.py", r'"MX_REUSE"'))},
        {"id": "sequence", "title": "Queue sequencing", "status": "handled",
         "risk": "Material, PO, receipt and issue arriving out of order; one bad message blocking a sequential queue.",
         "lab": "There is no queue. The saga is synchronous and ordered: each leg waits for the previous document number (PO, delivery, 641, 101, then INVUSE). A failure stops the chain at that leg.",
         "source": _refs(("agent/executor.py", r"def _sto_legs"), ("agent/executor.py", r"dl = sap.delivery_create"))},
        {"id": "false", "title": "False success", "status": "handled",
         "risk": "HTTP 200 with an error in RETURN (BAPIRET2 TYPE E or A); a commit sent in a separate stateless call that commits nothing. With IBM's connector in internal "
                 "error-handling mode, a failed BAPI is stored for reprocessing and RETURN is rewritten to success.",
         "lab": "Every reply's RETURN is checked for E and A. Real mode uses the Z_ST_* wrappers, so BAPI and COMMIT share one LUW. After a create, the PO is read back from EKKO "
                "and the 641 is found in MSEG; reconcile then compares both systems' quantities. The Interfaces page shows technical delivery and business commit as separate states.",
         "source": _refs(("agent/clients.py", r"def errors"), ("agent/sap_real.py", r"def _wrapper"), ("agent/sap_real.py", r"not found in EKKO after create"))},
        {"id": "loops", "title": "Integration loops", "status": "n/a",
         "risk": "A bidirectional sync without origin tracking ping-pongs updates between the systems.",
         "lab": "Not applicable to this lab: there is no bidirectional sync. The agent is the only writer for its actions and tags them (REF_DOC_NO, INVUSE description), "
                "so its own postings are recognisable on the next scan.",
         "source": _refs(("agent/executor.py", r'desc = f"STO-AGENT'))},
        {"id": "partial", "title": "Partial failure", "status": "handled",
         "risk": "SAP posted and Maximo refused, or the reverse, so the two systems disagree.",
         "lab": "Compensation runs in reverse order of success: 311 is reversed by 312; an STO by 102, 642 and a PO deletion flag; Maximo by a cancel or a reverse transfer. "
                "Each step is audited. Where an undo needs a person (an open delivery in VL02N, a PO deletion over stateless SOAP), the audit says so. The mock sample "
                "on the Interfaces page shows a 311 reversed after Maximo refused the INVUSE.",
         "source": _refs(("agent/executor.py", r"def _compensate"), ("agent/sap_real.py", r"delete PO %s in ME22N"))},
        {"id": "uom", "title": "UoM conversion", "status": "partial",
         "risk": "1 BOX = 12 EA, so 'issue 2' consumes 2 parts instead of 24.",
         "lab": "Partly handled. The unit comes from cfg.uom(item) (material_map may carry {material, uom}; the default is EA), and the delivery uses the PO line's MEINS. "
                "There is no issue-unit or order-unit conversion: every lab part is EA in both systems.",
         "source": _refs(("agent/config.py", r"def uom"), ("agent/sap_real.py", r"SALES_UNIT"))},
        {"id": "period", "title": "Period close / cost center", "status": "partial",
         "risk": "A closed posting period, an expired GL component or an invalid cost center: connectivity is fine, but the business rejects the posting.",
         "lab": f"The posting date is explicit: SAP_POSTING_DATE (real-mode default 2026-04-30, the open MM period on the appliance; active {cfg.posting_date}). "
                "A closed-period error comes back as BAPIRET2 TYPE E and fails the leg. Cost centers and GL accounts are not applicable: the lab posts transfers and STOs, not consumption.",
         "source": _refs(("agent/config.py", r"SAP_POSTING_DATE"), ("agent/sap_real.py", r"def _gm_header"))},
    ]


# ----------------------------------------------------------------------------------------------------------------- pages
NAV = [("/#/overview", "Network Overview"), ("/#/inbox", "Exceptions Inbox"), ("/#/executions", "Execution Timeline"), ("/#/audit", "Audit Log"),
       ("/#/master-data", "Master Data"), ("/#/value", "Value"), ("/connections", "Connections")]
VIEWS = [("/interfaces", "Interfaces"), ("/datamap", "Data Map"), ("/approaches", "Integration Approaches"), ("/gotchas", "Integration Gotchas"),
         ("/onboarding", "Site Onboarding")]

CSS = """
:root{--bg:#f3f5f9;--panel:#fff;--panel2:#f8fafc;--border:#dde3ec;--text:#1b2433;--muted:#5d6b82;--accent:#2557d6;--accent-bg:#e6edfc;--nav:#1c2740;--navtext:#c9d3e8;
--ok:#1f8a4c;--ok-bg:#dff3e6;--low:#a86300;--low-bg:#fdf0d2;--short:#b42318;--short-bg:#fbdedb;--excess:#1d5fb4;--excess-bg:#dbe8fa;--eo:#6b3fb0;--eo-bg:#ebe1f8;
--none:#8a94a6;--none-bg:#eef1f5;--shadow:0 1px 2px rgba(20,30,50,.06),0 2px 8px rgba(20,30,50,.04)}
@media (prefers-color-scheme:dark){:root{--bg:#0f1521;--panel:#171f2f;--panel2:#1c2639;--border:#2a3650;--text:#e4e9f3;--muted:#93a1ba;--accent:#6e98ff;--accent-bg:#1f2f55;
--nav:#0b101b;--navtext:#aab6cf;--ok:#52c985;--ok-bg:#153524;--low:#f0b64d;--low-bg:#3b2d0e;--short:#ff8a7e;--short-bg:#44191a;--excess:#78aef5;--excess-bg:#16294a;
--eo:#b99af0;--eo-bg:#2d2150;--none:#7f8aa0;--none-bg:#222b3c;--shadow:none}}
*{box-sizing:border-box}html,body{margin:0}
body{font:14px/1.45 system-ui,-apple-system,"Segoe UI",Roboto,Helvetica,Arial,sans-serif;background:var(--bg);color:var(--text);font-variant-numeric:tabular-nums}
a{color:var(--accent)}button,select,input{font:inherit;color:inherit}
.topbar{position:sticky;top:0;z-index:30;display:flex;align-items:center;gap:12px;padding:10px 18px;background:var(--panel);border-bottom:1px solid var(--border)}
.topbar h1{font-size:16px;margin:0;font-weight:650}.sp{flex:1}
.pill{display:inline-block;padding:2px 10px;border-radius:999px;background:var(--accent-bg);color:var(--accent);font-size:12px;font-weight:600}
.shell{display:flex;align-items:flex-start}
nav{position:sticky;top:50px;align-self:flex-start;height:calc(100vh - 50px);width:200px;flex:none;background:var(--nav);padding:14px 8px;overflow:auto}
nav a{display:block;color:var(--navtext);text-decoration:none;padding:9px 12px;border-radius:7px;margin-bottom:2px;font-weight:500}
nav a:hover{background:rgba(255,255,255,.08)}nav a.active{background:var(--accent);color:#fff}
nav .sep{border-top:1px solid rgba(255,255,255,.12);margin:10px 6px 4px;padding-top:8px;color:var(--navtext);opacity:.7;font-size:11px;text-transform:uppercase;letter-spacing:.6px}
main{flex:1;min-width:0;padding:18px 22px 60px}h2{margin:0 0 6px;font-size:20px}
h3{margin:0 0 10px;font-size:13px;text-transform:uppercase;letter-spacing:.5px;color:var(--muted)}
.lead{color:var(--muted);margin:0 0 14px;max-width:1000px}
.card{background:var(--panel);border:1px solid var(--border);border-radius:10px;padding:14px 16px;box-shadow:var(--shadow);margin-bottom:14px}
.row{display:flex;flex-wrap:wrap;gap:8px;align-items:center}.muted{color:var(--muted)}.small{font-size:12px}
.chip{display:inline-block;padding:1px 8px;border-radius:999px;font-size:11.5px;font-weight:600;background:var(--none-bg);color:var(--muted);white-space:nowrap}
.ok{background:var(--ok-bg);color:var(--ok)}.warn{background:var(--low-bg);color:var(--low)}.bad{background:var(--short-bg);color:var(--short)}
.info{background:var(--excess-bg);color:var(--excess)}.acc{background:var(--accent-bg);color:var(--accent)}.eo{background:var(--eo-bg);color:var(--eo)}
table{border-collapse:collapse;width:100%}th,td{text-align:left;padding:6px 8px;border-bottom:1px solid var(--border);vertical-align:top}
th{font-size:11.5px;color:var(--muted);font-weight:600;text-transform:uppercase;letter-spacing:.4px;background:var(--panel2)}
code,.mono{font-family:ui-monospace,Consolas,monospace;font-size:12px}
pre{white-space:pre-wrap;word-break:break-all;background:var(--panel2);border:1px solid var(--border);border-radius:7px;padding:8px;font-size:11.5px;max-height:220px;overflow:auto;margin:6px 0 0}
.grid2{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1fr);gap:14px}
@media (max-width:900px){.grid2{grid-template-columns:1fr}nav{display:none}main{padding:14px 16px}.topbar{flex-wrap:wrap}.card{overflow-x:auto}table{display:block;overflow-x:auto}.row{min-width:0}}
select{border:1px solid var(--border);background:var(--panel);border-radius:7px;padding:5px 8px;max-width:100%}
.btn{border:1px solid var(--border);background:var(--panel);padding:5px 12px;border-radius:7px;cursor:pointer;font-weight:600}
.btn.on{background:var(--accent);color:#fff;border-color:var(--accent)}
.src{font-size:11.5px;color:var(--muted)}.src code{background:var(--panel2);padding:0 4px;border-radius:4px}
.note{font-size:12px;margin-top:6px;padding:6px 8px;border-radius:6px;background:var(--low-bg)}
"""

COMMON_JS = r"""
"use strict";
function esc(s){return String(s==null?"":s).replace(/[&<>"]/g,function(c){return {"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;"}[c];});}
function get(u){return fetch(u,{cache:"no-store"}).then(function(r){if(!r.ok)throw new Error("HTTP "+r.status);return r.json();});}
function srcs(a){return (a&&a.length)?' <span class="src">code: '+a.map(function(x){return "<code>"+esc(x)+"</code>";}).join(" ")+"</span>":"";}
function stat(s){var m={live:["ok","used live"],"live-read":["info","live, reads only"],mock:["warn","mock-proven"],no:["","not used"],never:["bad","never"],
handled:["ok","handled"],partial:["warn","partly handled"],"n/a":["","not applicable"]}[s]||["",s];return '<span class="chip '+m[0]+'">'+esc(m[1])+"</span>";}
function fail(e){document.getElementById("view").innerHTML='<div class="card bad">'+esc(e.message)+"</div>";}
"""

INTERFACES_JS = r"""
var DD={},state={ddic:false,reads:false,source:(new URLSearchParams(location.search)).get("source")||""};
var TCOL={S:"ok",W:"warn",I:"info",E:"bad",A:"bad",X:"bad"};
function fname(k){if(!state.ddic||!DD[k])return esc(k);var d=DD[k];return esc(k)+' <span class="muted">'+(d[0]!=="-"&&d[0]!==k?esc(d[0])+" ":"")+esc(d[1])+"</span>";}
function kv(o){if(o==null||o==="")return '<span class="muted">(empty)</span>';if(typeof o!=="object")return esc(o);
 if(Array.isArray(o)){if(!o.length)return '<span class="muted">(empty table)</span>';var keys=[];
  o.forEach(function(r){if(r&&typeof r==="object")Object.keys(r).forEach(function(k){if(keys.indexOf(k)<0)keys.push(k);});});
  if(!keys.length)return o.map(esc).join(", ");
  return '<div style="overflow:auto"><table class="mono"><tr>'+keys.map(function(k){return "<th>"+fname(k)+"</th>";}).join("")+"</tr>"+o.map(function(r){return "<tr>"+keys.map(function(k){var v=r?r[k]:"";return "<td>"+(v&&typeof v==="object"?kv(v):esc(v))+"</td>";}).join("")+"</tr>";}).join("")+"</table></div>";}
 return '<table class="mono">'+Object.keys(o).map(function(k){return '<tr><td style="width:45%">'+fname(k)+"</td><td>"+(o[k]&&typeof o[k]==="object"?kv(o[k]):esc(o[k]))+"</td></tr>";}).join("")+"</table>";}
function reqHtml(c){var r=c.request;
 if(r.kind==="soap")return r.params.map(function(p){return '<div style="margin:6px 0"><b class="mono">'+esc(p.name)+'</b> <span class="chip">'+esc(p.kind)+"</span> "+(p.ddic?'<span class="small muted">'+esc(p.ddic)+"</span>":"")+"<div>"+kv(p.value)+"</div></div>";}).join("")+(r.truncated?'<div class="small muted">Request trimmed to 1500 characters by the audit logger.</div>':"");
 if(r.kind==="json")return kv(r.body);
 if(c.params)return '<div class="small muted">query parameters</div>'+kv(c.params);return '<span class="muted">no body</span>';}
function respHtml(c){var r=c.response,h="";if(!r.captured)return '<span class="muted">Response not recorded by this audit source.</span>';
 if(r.returns&&r.returns.length)h+='<div class="small muted">RETURN (BAPIRET2)</div><table class="mono"><tr><th>TYPE</th><th>ID</th><th>NUMBER</th><th>MESSAGE</th></tr>'+r.returns.map(function(x){return '<tr><td><span class="chip '+(TCOL[x.TYPE]||"")+'">'+esc(x.TYPE||"-")+"</span></td><td>"+esc(x.ID)+"</td><td>"+esc(x.NUMBER)+"</td><td>"+esc(x.MESSAGE)+"</td></tr>";}).join("")+"</table>";
 else if(r.kind==="soap")h+='<div class="small muted">RETURN (BAPIRET2): no rows'+(r.truncated?" in the captured part":"")+"</div>";
 var d=r.docs||{};if(Object.keys(d).length)h+='<div class="row" style="margin-top:6px">'+Object.keys(d).map(function(k){return '<span class="chip acc mono">'+fname(k)+": "+esc(d[k])+"</span>";}).join(" ")+"</div>";
 if(r.error)h+='<div class="chip bad" style="white-space:normal">'+esc((r.error.reasonCode||r.error.code||"")+" "+(r.error.message||""))+"</div>";
 if(r.fault)h+='<div class="chip bad" style="white-space:normal">SOAP fault: '+esc(r.fault)+"</div>";
 if(r.row_count!=null)h+='<div class="small muted">'+r.row_count+" row(s) returned</div>";
 if(r.rows&&r.rows.length)h+="<pre>"+esc(r.rows.join("\n"))+"</pre>";
 if(r.truncated)h+='<div class="small muted">Response trimmed to 800 characters by the audit logger.</div>';
 if(r.raw)h+='<details><summary class="small">raw</summary><pre>'+esc(r.raw)+"</pre></details>";return h;}
function card(c){var op=c.op||{},name=op.name||op.entity||op.object||"",sub=op.wraps?"wraps <b>"+esc(op.wraps)+"</b>":(op.service?esc(op.service):"");
 return '<div class="card" style="border-left:4px solid '+(c.system==="SAP"?"var(--accent)":"var(--eo)")+'"><div class="row"><span class="chip '+(c.system==="SAP"?"acc":"eo")+'">'+esc(c.system)+'</span><span class="chip">'+esc(c.protocol)+'</span><b class="mono">'+esc(name)+"</b>"+(sub?'<span class="small">'+sub+"</span>":"")+(op.movement?'<span class="chip info">movement '+esc(op.movement)+"</span>":"")+(op.csrf?'<span class="chip warn">CSRF '+esc(op.csrf)+"</span>":"")+(op.override?'<span class="chip warn">'+esc(op.override)+"</span>":"")+(c.simulation?'<span class="chip info">TESTRUN simulation</span>':"")+
 '<span class="sp"></span><span class="chip '+((c.status||0)<400?"ok":"bad")+'">HTTP '+esc(c.status)+'</span><span class="small muted">'+esc(c.ms)+" ms</span></div>"+
 '<div class="small mono muted" style="margin:4px 0">'+esc(c.method)+" "+esc(c.endpoint)+" &middot; "+esc((c.ts||"").replace("T"," ").slice(0,23))+"</div>"+
 (c.correlation.length?'<div class="row small">'+c.correlation.map(function(x){return '<span class="chip">'+esc(x.field)+': <span class="mono">'+esc(x.value)+"</span></span>";}).join("")+"</div>":"")+
 c.notes.map(function(n){return '<div class="note">'+esc(n)+"</div>";}).join("")+
 '<div class="grid2" style="margin-top:8px"><div><h3>Request</h3>'+reqHtml(c)+'</div><div><h3>Response</h3>'+respHtml(c)+"</div></div></div>";}
function st(s){return '<span class="chip '+({ok:"ok",failed:"bad",warn:"warn",info:"info"}[s.state]||"")+'" style="white-space:normal">'+esc(s.label)+"</span>";}
function traceHtml(t){function box(hd,b){return '<div style="flex:1;min-width:160px;border:1px solid var(--border);border-radius:8px;padding:8px;background:var(--panel2)"><div class="small muted">'+hd+'</div><div class="small">'+b+"</div></div>";}
 var ar='<div class="muted" style="align-self:center">&rarr;</div>';
 return '<div class="row" style="align-items:stretch;gap:6px;margin:8px 0">'+box("Maximo record",esc(t.maximo))+ar+box("Adapter",esc(t.adapter))+ar+box("SAP BAPI / API",t.bapis.map(function(b){return '<div class="mono">'+esc(b)+"</div>";}).join("")||"-")+ar+
 box("Documents",t.documents.map(function(b){return '<div class="mono">'+esc(b)+"</div>";}).join("")||"-")+ar+box("Business status",'<div>Technical delivery<br>'+st(t.technical)+'</div><div style="margin-top:4px">Business commit<br>'+st(t.business)+'</div><div style="margin-top:4px">Reconciliation<br>'+st(t.reconcile)+"</div>")+"</div>"+(t.note?'<div class="small muted">'+esc(t.note)+"</div>":"");}
function render(d){DD=d.ddic;document.getElementById("mode").textContent="SAP "+d.mode.sap.toUpperCase()+" / Maximo "+d.mode.maximo.toUpperCase();
 var sel='<select id="src" aria-label="Audit source">'+d.sources.map(function(s){return '<option value="'+s.id+'"'+(s.id===d.source?" selected":"")+(s.available?"":" disabled")+">"+esc(s.label)+(s.available?"":" (no file)")+"</option>";}).join("")+"</select>";
 var h='<div class="card row">'+sel+'<button class="btn'+(state.ddic?" on":"")+'" id="ddic" type="button">DDIC names + meanings</button><button class="btn'+(state.reads?" on":"")+'" id="reads" type="button">Show read calls</button><span class="sp"></span><span class="small muted">'+d.groups.length+" group(s)</span></div>";
 if(!d.groups.length)h+='<div class="card muted">No integration calls in this source yet.</div>';
 else if(!d.groups.some(function(g){return g.write_count>0;}))h+='<div class="card small">This source has read calls only (scans). Write calls with payloads are in the live S/4HANA runs, the stock alignment and the mock run: pick one above.</div>';
 d.groups.forEach(function(g){var m=g.meta||{};
  var title=g.kind==="proposal"?("Proposal "+g.key+" · "+(m.type||"")+" "+(m.item||"")+(m.qty!=null?" x"+m.qty:"")+(m.scope?" ("+m.scope+")":"")):g.key;
  h+='<section class="card"><div class="row"><h2 style="margin:0;font-size:17px">'+esc(title)+"</h2>"+(m.exec_status?'<span class="chip '+({completed:"ok",compensated:"warn",failed:"bad",dry_run:"info"}[m.exec_status]||"")+'">'+esc(m.exec_status)+"</span>":"")+(m.dry_run?'<span class="chip info">dry run</span>':"")+
  '<span class="sp"></span><span class="small muted">'+g.write_count+" write / "+g.read_count+" read call(s)</span></div>";
  if(g.decisions.length)h+='<div class="small muted">'+g.decisions.map(function(x){return esc(x.decision)+" by "+esc(x.actor)+": "+esc(x.reason);}).join("; ")+"</div>";
  h+=traceHtml(g.trace);
  if(g.live_docs&&g.live_docs.length)h+='<div class="small">live_runs.jsonl: '+g.live_docs.map(function(r){return "<b>"+esc(r.flow)+" "+esc(r.material||"")+"</b> "+r.docs.map(function(x){return esc(x.label)+' <span class="mono">'+esc(x.number)+"</span>";}).join(", ");}).join(" | ")+"</div>";
  g.legs.forEach(function(L){h+='<div style="margin-top:12px"><div class="row"><span class="chip acc">'+esc(L.label)+"</span>"+L.steps.map(function(s){return '<span class="chip '+({ok:"ok",failed:"bad",compensated:"warn",dry_run:"info"}[s.status]||"")+'">'+esc(s.step)+" "+esc(s.status)+(s.doc&&s.doc.number?" "+esc(s.doc.number)+(s.doc.year?"/"+esc(s.doc.year):""):"")+"</span>";}).join("")+
   (L.reads.length?'<span class="small muted">reads: '+L.reads.map(function(r){return esc(r.target)+" x"+r.count;}).join(", ")+"</span>":"")+"</div>";
   L.steps.forEach(function(s){if(s.detail)h+='<div class="small muted">'+esc(s.step)+": "+esc(s.detail)+"</div>";});
   h+=L.cards.map(card).join("")+"</div>";});
  h+="</section>";});
 document.getElementById("view").innerHTML=h;
 document.getElementById("src").onchange=function(e){state.source=e.target.value;history.replaceState(null,"","?source="+state.source);load();};
 document.getElementById("ddic").onclick=function(){state.ddic=!state.ddic;render(d);};
 document.getElementById("reads").onclick=function(){state.reads=!state.reads;load();};}
function load(){get("/api/interfaces?source="+encodeURIComponent(state.source||"")+(state.reads?"&reads=1":"")).then(function(d){state.source=d.source;render(d);}).catch(fail);}
load();
"""

DATAMAP_JS = r"""
get("/api/datamap").then(function(d){document.getElementById("mode").textContent="SAP "+d.mode.sap.toUpperCase()+" / Maximo "+d.mode.maximo.toUpperCase();
 function tbl(rows,cols,heads){return "<table><tr>"+heads.map(function(x){return "<th>"+esc(x)+"</th>";}).join("")+"</tr>"+rows.map(function(r){return "<tr>"+cols.map(function(c){return '<td class="'+(c==="note"||c==="lab"?"":"mono")+'">'+esc(r[c])+"</td>";}).join("")+"</tr>";}).join("")+"</table>";}
 var h='<div class="grid2"><div class="card"><h3>Organization mapping (config/mapping.json)</h3>'+tbl(d.org.rows,["sap","maximo","note"],["SAP","Maximo","Meaning"])+
 '<div class="small muted" style="margin-top:6px">Purchasing org '+esc(d.org.purch_org)+", purchasing group "+esc(d.org.pur_group)+", shipping point "+esc(d.org.shipping_point)+". MANDT (client) has no Maximo counterpart in the lab.</div></div>";
 h+='<div class="card"><h3>Field mapping</h3><table><tr><th>SAP</th><th>Maximo</th><th>In the lab</th></tr>'+d.fields.map(function(f){return '<tr><td class="mono">'+esc(f.sap)+'</td><td class="mono">'+esc(f.maximo)+'</td><td class="small">'+esc(f.lab)+' <span class="chip '+(f.used==="yes"?"ok":f.used==="no"?"":"warn")+'">'+esc(f.used)+"</span></td></tr>";}).join("")+"</table></div></div>";
 h+='<div class="card"><h3>Three layers, generated from config and code</h3>'+document.getElementById("svgsrc").innerHTML+"</div>";
 var mm=d.material_map.map,keys=Object.keys(mm),s=d.stock;
 h+='<div class="grid2"><div class="card"><h3>Stock semantics: physical is not available</h3><div class="grid2"><div><b>SAP</b>'+s.sap.map(function(x){return '<div class="small" style="margin-top:4px"><span class="mono">'+esc(x.name)+'</span><br><span class="muted">'+esc(x.lab)+"</span></div>";}).join("")+'</div><div><b>Maximo</b>'+s.maximo.map(function(x){return '<div class="small" style="margin-top:4px"><span class="mono">'+esc(x.name)+'</span><br><span class="muted">'+esc(x.lab)+"</span></div>";}).join("")+"</div></div>"+
 (s.example?'<div style="margin-top:10px" class="row"><span class="chip">'+esc(s.example.item)+" @ "+esc(s.example.storeroom)+'</span>'+(s.example.sap_qty!=null?'<span class="chip acc">SAP unrestricted '+esc(s.example.sap_qty)+"</span>":"")+'<span class="chip info">Maximo physical '+esc(s.example.curbal)+'</span><span class="chip warn">reserved '+esc(s.example.reserved)+'</span><span class="chip bad">available '+esc(s.example.available)+"</span></div>":"")+
 '<div class="small muted" style="margin-top:6px">'+esc(s.drift_rule)+"</div>"+srcs(s.source)+"</div>";
 h+='<div class="card"><h3>Identity is site-scoped</h3><p class="small">'+esc(d.identity.maximo)+'</p><p class="small">'+esc(d.identity.lab)+"</p>"+srcs(d.identity.source)+"</div></div>";
 h+='<div class="grid2"><div class="card"><h3>Material &harr; item (config/material_map.json, '+esc(d.material_map.active)+")</h3>"+(keys.length?'<div style="max-height:300px;overflow:auto"><table><tr><th>Maximo ITEMNUM</th><th>SAP MATNR</th></tr>'+keys.map(function(k){var v=mm[k];return '<tr><td class="mono">'+esc(k)+'</td><td class="mono">'+esc(typeof v==="object"?v.material+" ("+v.uom+")":v)+"</td></tr>";}).join("")+"</table></div>":'<div class="muted">Empty: identity mapping (the mock SAP uses the Maximo item number as the material).</div>')+"</div>";
 h+='<div class="card"><h3>Conversions</h3>'+d.conversions.map(function(c){return '<p class="small"><b>'+esc(c.name)+"</b>: "+esc(c.detail)+srcs(c.source)+"</p>";}).join("")+"</div></div>";
 h+='<div class="card"><h3>Read from the code</h3><table><tr><th>SAP tables read (RFC_READ_TABLE)</th><td class="mono small">'+Object.keys(d.rfc_tables).map(function(t){return "<b>"+esc(t)+"</b> "+d.rfc_tables[t].map(esc).join(", ");}).join("<br>")+'</td></tr><tr><th>RFC function modules</th><td class="mono small">'+d.fms.map(esc).join(", ")+'</td></tr><tr><th>OData services and entities</th><td class="mono small">'+d.odata.services.map(esc).join(", ")+"<br>"+d.odata.entities.map(esc).join(", ")+'</td></tr><tr><th>Maximo object structures</th><td class="mono small">'+d.maximo_os.map(esc).join(", ")+"</td></tr></table></div>";
 document.getElementById("view").innerHTML=h;}).catch(fail);
"""

APPROACHES_JS = r"""
get("/api/approaches").then(function(d){
 function t(rows){return '<table><tr><th style="width:32%">Method</th><th style="width:130px">In this lab</th><th>Why</th></tr>'+rows.map(function(r){return "<tr><td><b>"+esc(r.method)+"</b>"+(r.evidence?'<div class="small muted">'+esc(r.evidence)+"</div>":"")+"</td><td>"+stat(r.status)+'</td><td class="small">'+esc(r.why)+srcs(r.source)+"</td></tr>";}).join("")+"</table>";}
 var h='<div class="card"><h3>SAP side</h3>'+t(d.sap)+'</div><div class="card"><h3>Maximo side</h3>'+t(d.maximo)+"</div>";
 var cols=[["assets","Assets, work orders"],["material","Material master, MRO inventory"],["pr","Requisitions"],["purchasing","Purchasing"],["receiving","Receiving"],["finance","GL, AP, FI-AA"]];
 h+='<div class="card"><h3>Ownership model: who owns each object and posting</h3><table><tr><th>Model</th>'+cols.map(function(c){return "<th>"+esc(c[1])+"</th>";}).join("")+"</tr>"+d.models.map(function(m){var on=m.id===d.follows;return '<tr style="'+(on?"background:var(--accent-bg);font-weight:600;outline:2px solid var(--accent)":"")+'"><td>'+esc(m.id)+": "+esc(m.name)+(on?' <span class="chip acc">this lab</span>':"")+"</td>"+cols.map(function(c){return "<td>"+esc(m[c[0]])+"</td>";}).join("")+"</tr>";}).join("")+"</table>"+
 '<p class="small">'+esc(d.note)+'</p><ul class="small">'+d.evidence.map(function(e){return "<li>"+esc(e.fact)+srcs(e.source)+"</li>";}).join("")+"</ul></div>";
 document.getElementById("view").innerHTML=h;}).catch(fail);
"""

GOTCHAS_JS = r"""
get("/api/gotchas").then(function(d){document.getElementById("view").innerHTML='<div class="grid2">'+d.map(function(g){return '<div class="card"><div class="row"><h2 style="margin:0;font-size:16px">'+esc(g.title)+'</h2><span class="sp"></span>'+stat(g.status)+'</div><p class="small muted">'+esc(g.risk)+'</p><p class="small">'+esc(g.lab)+"</p>"+srcs(g.source)+"</div>";}).join("")+"</div>";}).catch(fail);
"""


def page(title, active, body, script=""):
    nav = "".join(f'<a href="{h}"{" class=active" if h == active else ""}>{html.escape(t)}</a>' for h, t in NAV)
    nav += '<div class="sep">Integration</div>' + "".join(f'<a href="{h}"{" class=active" if h == active else ""}>{html.escape(t)}</a>' for h, t in VIEWS)
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">'
            f'<title>{html.escape(title)}</title><style>{CSS}</style></head><body><header class="topbar"><h1>Torq Console</h1>'
            f'<span class="pill">{html.escape(title)}</span><span class="sp"></span><span class="pill" id="mode">read-only view</span></header>'
            f'<div class="shell"><nav aria-label="Main">{nav}</nav><main>{body}</main></div><script>{COMMON_JS}{script}</script></body></html>').encode()


def inject_nav(raw):
    """Adds the integration links to the console's left navigation when index.html is served (the file on disk is not edited)."""
    links = ('<div style="border-top:1px solid rgba(255,255,255,.12);margin:10px 6px 4px;padding-top:8px;color:var(--navtext);opacity:.7;font-size:11px;'
             'text-transform:uppercase;letter-spacing:.6px">Integration</div>' + "".join(f'<a href="{h}">{html.escape(t)}</a>' for h, t in VIEWS))
    raw = raw.replace(b'href="#/connections"', b'href="/connections"')  # the Connections page (connectors/console_page.py) replaces the SPA link; its view stays at /#/connections
    return raw.replace(b"</nav>", links.encode() + b"\n  </nav>", 1)


PAGES = {
    "/interfaces": ("Interfaces", "Every integration call the agent made, grouped by proposal and leg, from the audit log: payloads as they went out (BAPI structures named), "
                    "responses with RETURN rows coloured by TYPE, document numbers and the correlation reference. Credentials are masked.", INTERFACES_JS),
    "/datamap": ("Data Map", "SAP S/4HANA objects, the lab's canonical objects and Maximo objects, generated from config/*.json and the agent source.", DATAMAP_JS),
    "/approaches": ("Integration Approaches", "Which integration methods the lab uses live, which it proves against the mocks only, and which it deliberately does not use.", APPROACHES_JS),
    "/gotchas": ("Integration Gotchas", "Failure modes seen in real Maximo-SAP integrations, and how this lab handles each one, with the code that does it.", GOTCHAS_JS),
}


def handle(h, orch, path, q):
    """GET routes for the integration views. Returns True when it answered."""
    if path in PAGES:
        title, lead, js = PAGES[path]
        extra = f'<template id="svgsrc">{datamap_svg(datamap(orch))}</template>' if path == "/datamap" else ""
        body = f'<h2>{html.escape(title)}</h2><p class="lead">{html.escape(lead)}</p>{extra}<div id="view"><div class="card muted">Loading...</div></div>'
        h.send(200, page(title, path, body, js), "text/html; charset=utf-8")
        return True
    api = {"/api/interfaces": lambda: interfaces(orch, q.get("source") or "console", q.get("reads") == "1"), "/api/datamap": lambda: datamap(orch),
           "/api/approaches": lambda: approaches(orch), "/api/gotchas": lambda: gotchas(orch)}
    if path in api:
        h.jsend(200, api[path]())
        return True
    return False


# ----------------------------------------------------------------------------------------------------------------- Analyze section (agent/analytics), appended
from agent.analytics import views as _analyze  # noqa: E402

_page_base, _handle_base, _inject_nav_base = page, handle, inject_nav


def page(title, active, body, script=""):  # noqa: F811
    return _analyze.with_nav(_page_base(title, active, body, script), active)


def handle(h, orch, path, q):  # noqa: F811
    return _analyze.handle(h, orch, path, q) or _handle_base(h, orch, path, q)


def inject_nav(raw):  # noqa: F811
    return _analyze.inject_nav(_inject_nav_base(raw))
