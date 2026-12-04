#!/usr/bin/env python3
"""sto_agent: read stock, propose a plant-to-plant transfer, ask a human, then write.

Flow: read source/target stock (OData) -> propose if target < threshold -> print proposal ->
typed approval ("approve"/"reject") -> write. Default write: 301 transfer posting via
API_MATERIAL_DOCUMENT_SRV. --mode bapi-soap: BAPI_PO_CREATE1 (STO, doc type UB) via /sap/bc/soap/rfc.
Writes are skipped while --dry-run (default on). Every call and decision goes to a JSONL audit log.

Env only: SAP_BASE_URL (https://host:44301), SAP_USER, SAP_PASSWORD, SAP_CLIENT (default 100),
VERIFY_TLS (default true; set false for the appliance's self-signed certificate).
Third-party dependency: requests (imported only when talking to SAP).
Field names marked "check in system" must be confirmed in $metadata or SE37 before relying on them.
"""
import argparse
import datetime as dt
import getpass
import hashlib
import json
import os
import sys
import time
import uuid
import xml.etree.ElementTree as ET

AUDIT_PATH = os.environ.get("AUDIT_LOG", "sto_agent_audit.jsonl")
LEDGER_PATH = os.environ.get("IDEMPOTENCY_LEDGER", "sto_agent_ledger.jsonl")
RUN_ID = uuid.uuid4().hex[:12]
STOCK_SVC = "/sap/opu/odata/sap/API_MATERIAL_STOCK_SRV"
MATDOC_SVC = "/sap/opu/odata/sap/API_MATERIAL_DOCUMENT_SRV"
SOAP_RFC = "/sap/bc/soap/rfc"
RFC_NS = "urn:sap-com:document:sap:rfc:functions"


# ---------- audit + idempotency ----------
def audit(event, **data):
    rec = {"ts": dt.datetime.now(dt.timezone.utc).isoformat(), "run": RUN_ID, "event": event, **data}
    with open(AUDIT_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps(rec, default=str) + "\n")


def idem_key(*parts):
    """16 hex chars (fits ReferenceDocument, 16). Same inputs on the same day give the same key."""
    return hashlib.sha256("|".join(map(str, parts)).encode()).hexdigest()[:16].upper()


def ledger_has(key):
    if not os.path.exists(LEDGER_PATH):
        return None
    with open(LEDGER_PATH, encoding="utf-8") as f:
        for line in f:
            rec = json.loads(line)
            if rec["key"] == key and rec["status"] == "done":
                return rec
    return None


def ledger_add(key, status, **data):
    with open(LEDGER_PATH, "a", encoding="utf-8") as f:
        f.write(json.dumps({"key": key, "status": status, "ts": time.time(), **data}, default=str) + "\n")


# ---------- XML helpers for the SOAP RFC handler ----------
def xml_escape(s):
    return str(s).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")


def to_xml(v):
    """dict -> child elements; list of dicts -> <item> rows (RFC table); scalar -> text."""
    out = []
    for k, val in v.items():
        if isinstance(val, dict):
            out.append(f"<{k}>{to_xml(val)}</{k}>")
        elif isinstance(val, list):
            out.append(f"<{k}>" + "".join(f"<item>{to_xml(row)}</item>" for row in val) + f"</{k}>")
        else:
            out.append(f"<{k}>{xml_escape(val)}</{k}>")
    return "".join(out)


def bapi_errors(root):
    return [(i.findtext("TYPE"), i.findtext("ID"), i.findtext("NUMBER"), i.findtext("MESSAGE"))
            for i in root.findall(".//RETURN/item") if i.findtext("TYPE") in ("E", "A")]


# ---------- SAP client ----------
class Sap:
    def __init__(self):
        import requests  # lazy: mock mode does not need it
        env = os.environ
        missing = [k for k in ("SAP_BASE_URL", "SAP_USER", "SAP_PASSWORD") if not env.get(k)]
        if missing:
            sys.exit("Missing env vars: " + ", ".join(missing))
        self.base = env["SAP_BASE_URL"].rstrip("/")
        self.client = env.get("SAP_CLIENT", "100")
        self.s = requests.Session()  # keeps cookies, needed for the CSRF token
        self.s.auth = (env["SAP_USER"], env["SAP_PASSWORD"])  # never logged
        self.s.verify = env.get("VERIFY_TLS", "true").lower() not in ("false", "0", "no")
        if not self.s.verify:
            import urllib3
            urllib3.disable_warnings()
        self.s.params = {"sap-client": self.client}
        self.csrf = None

    def call(self, method, path, **kw):
        headers = kw.pop("headers", {})
        t0 = time.time()
        r = self.s.request(method, self.base + path, headers=headers, timeout=60, **kw)
        body = kw.get("json") if "json" in kw else (kw.get("data") or b"").decode("utf-8", "ignore")[:3000]
        audit("http", method=method, path=path, params=kw.get("params"), status=r.status_code,
              ms=int((time.time() - t0) * 1000), request=body, response=r.text[:2000])
        return r

    def fetch_csrf(self, svc):
        r = self.call("GET", svc + "/", headers={"X-CSRF-Token": "Fetch", "Accept": "application/json"})
        tok = r.headers.get("x-csrf-token")
        if r.status_code >= 400 or not tok:
            raise RuntimeError(f"CSRF fetch failed (HTTP {r.status_code}); is the service active in /IWFND/MAINT_SERVICE?")
        self.csrf = tok
        return tok

    def odata_get(self, svc, entity, params):
        r = self.call("GET", f"{svc}/{entity}", params=params, headers={"Accept": "application/json"})
        if r.status_code >= 400:
            raise RuntimeError(f"GET {entity} -> HTTP {r.status_code}: {r.text[:300]}")
        d = r.json()["d"]
        return d.get("results", d)

    def odata_post(self, svc, entity, payload):
        if not self.csrf:
            self.fetch_csrf(svc)
        r = self.call("POST", f"{svc}/{entity}", json=payload,
                      headers={"X-CSRF-Token": self.csrf, "Accept": "application/json", "Content-Type": "application/json"})
        if r.status_code >= 400:
            raise RuntimeError(f"POST {entity} -> HTTP {r.status_code}: {r.text[:500]}")
        return r.json()["d"]

    def soap(self, fm, params):
        xml = ('<?xml version="1.0"?><soapenv:Envelope xmlns:soapenv="http://schemas.xmlsoap.org/soap/envelope/">'
               f'<soapenv:Body><urn:{fm} xmlns:urn="{RFC_NS}">{to_xml(params)}</urn:{fm}></soapenv:Body></soapenv:Envelope>')
        r = self.call("POST", SOAP_RFC, data=xml.encode("utf-8"),
                      headers={"Content-Type": "text/xml; charset=utf-8", "SOAPAction": ""})
        try:
            root = ET.fromstring(r.content)
        except ET.ParseError:
            raise RuntimeError(f"SOAP {fm} -> HTTP {r.status_code}, non-XML reply (is /sap/bc/soap/rfc active in SICF?): {r.text[:300]}")
        for el in root.iter():
            el.tag = el.tag.split("}")[-1]  # strip namespaces
        if r.status_code >= 400 or root.find(".//Fault") is not None:
            raise RuntimeError(f"SOAP {fm} -> HTTP {r.status_code}: {r.text[:500]}")
        return root


# ---------- SAP reads and writes ----------
def unrestricted_stock(sap, material, plant, sloc=None):
    rows = sap.odata_get(STOCK_SVC, "A_MatlStkInAcctMod",
                         {"$filter": f"Material eq '{material}' and Plant eq '{plant}'", "$format": "json"})
    total = 0.0
    for r in rows:
        if r.get("InventoryStockType") != "01":  # 01 = unrestricted use (check in system)
            continue
        if sloc and r.get("StorageLocation") != sloc:
            continue
        total += float(r["MatlWrhsStkQtyInMatBaseUnit"])  # property name: check in system ($metadata)
    return total


def find_existing_matdoc(sap, key, year):
    rows = sap.odata_get(MATDOC_SVC, "A_MaterialDocumentHeader",
                         {"$filter": f"ReferenceDocument eq '{key}' and MaterialDocumentYear eq '{year}'", "$format": "json"})
    return rows[0] if rows else None


def post_301(sap, a, key, dry):
    today = dt.date.today()
    payload = {
        "GoodsMovementCode": "04",  # transfer posting
        "PostingDate": f"{today}T00:00:00", "DocumentDate": f"{today}T00:00:00",
        "ReferenceDocument": key, "MaterialDocumentHeaderText": f"STO-AGENT {RUN_ID}"[:25],
        "to_MaterialDocumentItem": {"results": [{
            "Material": a.material, "Plant": a.source_plant, "StorageLocation": a.source_sloc,
            "GoodsMovementType": "301", "QuantityInEntryUnit": f"{a.qty:g}", "EntryUnit": a.uom,
            "IssuingOrReceivingPlant": a.target_plant, "IssuingOrReceivingStorageLoc": a.target_sloc}]}}
    dup = find_existing_matdoc(sap, key, today.year)  # server-side duplicate check
    if dup:
        return {"status": "duplicate_on_server", "doc": dup.get("MaterialDocument")}
    sap.fetch_csrf(MATDOC_SVC)  # read-only; proves the write path even in dry-run
    if dry:
        return {"status": "dry_run", "would_post": payload}
    d = sap.odata_post(MATDOC_SVC, "A_MaterialDocumentHeader", payload)
    return {"status": "posted", "doc": d.get("MaterialDocument"), "year": d.get("MaterialDocumentYear")}


def post_sto_soap(sap, a, key, dry):
    due = dt.date.today() + dt.timedelta(days=1)
    q = f"{a.qty:g}"
    po = {"POHEADER": {"COMP_CODE": a.comp_code, "DOC_TYPE": "UB", "PURCH_ORG": a.purch_org,
                       "PUR_GROUP": a.pur_group, "REF_1": key[:12]},
          "POHEADERX": {"COMP_CODE": "X", "DOC_TYPE": "X", "PURCH_ORG": "X", "PUR_GROUP": "X", "REF_1": "X"},
          "POITEM": [{"PO_ITEM": "00010", "MATERIAL": a.material, "PLANT": a.target_plant, "STGE_LOC": a.target_sloc,
                      "QUANTITY": q, "SUPPL_PLNT": a.source_plant}],
          "POITEMX": [{"PO_ITEM": "00010", "PO_ITEMX": "X", "MATERIAL": "X", "PLANT": "X", "STGE_LOC": "X",
                       "QUANTITY": "X", "SUPPL_PLNT": "X"}],
          "POSCHEDULE": [{"PO_ITEM": "00010", "SCHED_LINE": "0001", "DELIVERY_DATE": str(due), "QUANTITY": q}],
          "POSCHEDULEX": [{"PO_ITEM": "00010", "SCHED_LINE": "0001", "PO_ITEMX": "X", "SCHED_LINEX": "X",
                           "DELIVERY_DATE": "X", "QUANTITY": "X"}]}
    if dry:  # TESTRUN simulates inside SAP and writes nothing
        root = sap.soap("BAPI_PO_CREATE1", {**po, "TESTRUN": "X"})
        return {"status": "dry_run_testrun", "errors": bapi_errors(root)}
    root = sap.soap("BAPI_PO_CREATE1", po)
    errs = bapi_errors(root)
    ponum = (root.findtext(".//EXPPURCHASEORDER") or "").strip()
    if errs or not ponum:
        sap.soap("BAPI_TRANSACTION_ROLLBACK", {})
        return {"status": "failed", "errors": errs}
    sap.soap("BAPI_TRANSACTION_COMMIT", {"WAIT": "X"})
    chk = sap.soap("BAPI_PO_GETDETAIL", {"PURCHASEORDER": ponum})
    ok = chk.find(".//POHEADER") is not None and not bapi_errors(chk)
    # not ok => the handler ran each call in its own session; use a Z wrapper FM that calls the BAPI and COMMIT.
    return {"status": "posted" if ok else "created_but_not_persisted", "po": ponum}


# ---------- Maximo mock ----------
def maximo_mock(a):
    with open(a.maximo_mock, encoding="utf-8") as f:
        data = json.load(f)

    def pick(loc):
        return next((m for m in data["member"]
                     if m["itemnum"] == a.item and m["location"] == loc and m["siteid"] == a.site), None)

    src, tgt = pick(a.from_storeroom), pick(a.to_storeroom)
    if not (src and tgt):
        sys.exit("item/storeroom not found in the mock JSON")
    threshold = a.threshold if a.threshold is not None else tgt["minlevel"]
    audit("maximo_read", mock=a.maximo_mock, source=src["location"], target=tgt["location"], item=a.item)
    print(f"[maximo-mock] {a.item} @ {a.site}: {src['location']} avail={src['avblbalance']} (min {src['minlevel']}) | "
          f"{tgt['location']} avail={tgt['avblbalance']} (min {tgt['minlevel']}, max {tgt['maxlevel']})")
    surplus = src["avblbalance"] - src["minlevel"]
    qty = min(tgt["maxlevel"] - tgt["avblbalance"], surplus)
    if tgt["avblbalance"] >= threshold or qty <= 0:
        audit("no_proposal", threshold=threshold, surplus=surplus)
        print("No transfer proposed (target at/above threshold, or source has no surplus above its minimum).")
        return
    key = idem_key("maximo", a.item, a.site, src["location"], tgt["location"], qty, dt.date.today())
    payload = {"description": f"STO-AGENT {key}", "siteid": a.site, "usetype": "TRANSFER",
               "fromstoreloc": src["location"],
               "invuseline": [{"itemnum": a.item, "quantity": qty, "fromstoreloc": src["location"],
                               "tostoreloc": tgt["location"],
                               "frombin": src["invbalances"][0]["binnum"] if src["invbalances"] else None}]}
    proposal = {"item": a.item, "from": src["location"], "to": tgt["location"], "qty": qty, "key": key,
                "reason": f"target available {tgt['avblbalance']} < threshold {threshold}; source keeps {src['minlevel']}"}
    finish(a, proposal, key, lambda dry: {
        "status": "dry_run" if dry else "mock_posted",
        "would_post_to": "POST /maximo/api/os/mxapiinvuse (check in system)", "payload": payload})


# ---------- approval gate + execution ----------
def finish(a, proposal, key, execute):
    audit("proposal", proposal=proposal)
    print("\nPROPOSAL\n" + json.dumps(proposal, indent=2))
    prior = ledger_has(key)
    if prior:
        audit("refused_duplicate", key=key, prior=prior)
        print(f"REFUSED: request key {key} was already executed. Nothing sent.")
        return
    try:
        answer = input('Type "approve" to proceed or "reject": ').strip().lower()
    except EOFError:
        answer = "reject"
    audit("decision", decision=answer, operator=getpass.getuser(), key=key)
    if answer != "approve":
        print("Rejected. No write performed.")
        return
    result = execute(a.dry_run)
    audit("result", key=key, dry_run=a.dry_run, result=result)
    print("RESULT\n" + json.dumps(result, indent=2, default=str))
    if result["status"] in ("posted", "mock_posted", "duplicate_on_server") and not a.dry_run:
        ledger_add(key, "done", result=result)


def main():
    p = argparse.ArgumentParser(description="Propose and (with typed approval) post a plant-to-plant stock transfer.")
    p.add_argument("--mode", choices=["odata", "bapi-soap"], default="odata")
    p.add_argument("--dry-run", action=argparse.BooleanOptionalAction, default=True,
                   help="default on; --no-dry-run performs the write after approval")
    p.add_argument("--material")
    p.add_argument("--source-plant")
    p.add_argument("--target-plant")
    p.add_argument("--source-sloc")
    p.add_argument("--target-sloc")
    p.add_argument("--threshold", type=float, help="propose when target stock is below this")
    p.add_argument("--target-level", type=float, help="order-up-to level (default 2x threshold)")
    p.add_argument("--source-keep", type=float, default=0, help="stock to leave at the source")
    p.add_argument("--uom", default="EA", help="entry unit, e.g. EA or PC (check in system)")
    p.add_argument("--comp-code", default="1710")
    p.add_argument("--purch-org", default="1710")
    p.add_argument("--pur-group", default="001")
    p.add_argument("--maximo-mock", help="local JSON shaped like MXAPIINVENTORY; makes no SAP call")
    p.add_argument("--item")
    p.add_argument("--site")
    p.add_argument("--from-storeroom")
    p.add_argument("--to-storeroom")
    a = p.parse_args()
    audit("start", mode="maximo-mock" if a.maximo_mock else a.mode, dry_run=a.dry_run, user=getpass.getuser())

    if a.maximo_mock:
        if not (a.item and a.site and a.from_storeroom and a.to_storeroom):
            sys.exit("--maximo-mock needs --item --site --from-storeroom --to-storeroom")
        return maximo_mock(a)

    if None in (a.material, a.source_plant, a.target_plant, a.threshold):
        sys.exit("Need --material --source-plant --target-plant --threshold")
    sap = Sap()
    src = unrestricted_stock(sap, a.material, a.source_plant, a.source_sloc)
    tgt = unrestricted_stock(sap, a.material, a.target_plant, a.target_sloc)
    audit("stock_read", material=a.material, source=src, target=tgt)
    print(f"Unrestricted stock {a.material}: {a.source_plant}={src:g}  {a.target_plant}={tgt:g}  threshold={a.threshold:g}")
    a.qty = min((a.target_level or 2 * a.threshold) - tgt, src - a.source_keep)
    if tgt >= a.threshold or a.qty <= 0:
        audit("no_proposal", source=src, target=tgt)
        print("No transfer proposed.")
        return
    key = idem_key(a.mode, a.material, a.source_plant, a.source_sloc, a.target_plant, a.target_sloc, a.qty, dt.date.today())
    proposal = {"mode": a.mode, "material": a.material,
                "from": f"{a.source_plant}/{a.source_sloc}", "to": f"{a.target_plant}/{a.target_sloc}", "qty": a.qty,
                "movement": "301 transfer posting" if a.mode == "odata" else "STO UB (delivery, GI 641, GR 101 follow)",
                "key": key, "reason": f"target {tgt:g} < threshold {a.threshold:g}; source keeps {a.source_keep:g}"}
    fn = post_301 if a.mode == "odata" else post_sto_soap
    finish(a, proposal, key, lambda dry: fn(sap, a, key, dry))


if __name__ == "__main__":
    main()
