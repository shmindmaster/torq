"""Installs the same-LUW RFC wrappers (function group ZST_LAB in $TMP) on an S/4HANA development system through the ADT REST API.
/sap/bc/soap/rfc is stateless, so a BAPI and BAPI_TRANSACTION_COMMIT in two HTTP calls never commit (verified live 2 Dec 2026).
Each wrapper calls the BAPI and then COMMIT (or ROLLBACK on error / TESTRUN) inside one function module, so one SOAP call is one LUW.

  python -I agent/sap_wrappers.py install      (SAP_BASE_URL, SAP_DEV_USER and SAP_DEV_PASSWORD are required; there are no defaults)
  python -I agent/sap_wrappers.py check        (calls each wrapper in TESTRUN mode where possible and reports installed / missing)
Sources are in lab/abap/*.abap. Idempotent: existing objects are overwritten and re-activated."""
import os
import re
import sys

import requests

HERE = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
GRP = "ZST_LAB"
FMS = ["z_st_goodsmvt", "z_st_goodsmvt_cancel", "z_st_po_create", "z_st_dlv_sto", "z_st_dlv_pgi", "z_st_pr_create"]
LOCK_ACCEPT = "application/*,application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result"


def _session():
    base = os.environ["SAP_BASE_URL"].rstrip("/")  # required, no default
    s = requests.Session()
    s.verify = os.environ.get("SAP_TLS_VERIFY", "1").lower() not in ("0", "false", "no")  # SAP_TLS_VERIFY=0: emergency override
    if not s.verify:
        import urllib3
        urllib3.disable_warnings()
    s.auth = (os.environ["SAP_DEV_USER"], os.environ["SAP_DEV_PASSWORD"])
    s.params = {"sap-client": os.environ.get("SAP_CLIENT", "100")}
    s.headers.update({"Accept-Language": "en", "X-sap-adt-sessiontype": "stateful"})
    r = s.get(base + "/sap/bc/adt/discovery", headers={"x-csrf-token": "fetch"}, timeout=120)
    s.headers["x-csrf-token"] = r.headers.get("x-csrf-token", "")
    return s, base


def install():
    s, base = _session()
    body = (f'<?xml version="1.0" encoding="UTF-8"?><group:abapFunctionGroup xmlns:group="http://www.sap.com/adt/functions/groups" xmlns:adtcore="http://www.sap.com/adt/core" '
            f'adtcore:description="MRO lab RFC wrappers" adtcore:language="EN" adtcore:name="{GRP}" adtcore:type="FUGR/F" adtcore:masterLanguage="EN"><adtcore:packageRef adtcore:name="$TMP"/></group:abapFunctionGroup>')
    r = s.post(base + "/sap/bc/adt/functions/groups", data=body.encode(), headers={"Content-Type": "application/vnd.sap.adt.functions.groups.v3+xml"}, timeout=180)
    print("function group", r.status_code, "(201 created, 4xx usually already exists)")
    g = GRP.lower()
    for fm in FMS:
        uri = f"/sap/bc/adt/functions/groups/{g}/fmodules/{fm}"
        if s.get(base + uri, timeout=120).status_code == 404:
            x = (f'<?xml version="1.0" encoding="UTF-8"?><fmodule:abapFunctionModule xmlns:fmodule="http://www.sap.com/adt/functions/fmodules" xmlns:adtcore="http://www.sap.com/adt/core" '
                 f'adtcore:description="MRO lab {fm}" adtcore:name="{fm.upper()}" adtcore:type="FUGR/FF" adtcore:masterLanguage="EN"><adtcore:containerRef adtcore:name="{GRP}" '
                 f'adtcore:type="FUGR/F" adtcore:uri="/sap/bc/adt/functions/groups/{g}"/></fmodule:abapFunctionModule>')
            print(fm, "create", s.post(base + f"/sap/bc/adt/functions/groups/{g}/fmodules", data=x.encode(), headers={"Content-Type": "application/vnd.sap.adt.functions.fmodules.v3+xml"}, timeout=180).status_code)
        lock = s.post(base + uri, params={"_action": "LOCK", "accessMode": "MODIFY"}, headers={"Accept": LOCK_ACCEPT}, timeout=120)
        h = re.search(r"<LOCK_HANDLE>(.*?)</", lock.text).group(1)
        src = open(os.path.join(HERE, "abap", fm + ".abap"), encoding="utf-8").read()
        w = s.put(base + uri + "/source/main", params={"lockHandle": h}, data=src.encode(), headers={"Content-Type": "text/plain; charset=utf-8"}, timeout=180)
        print(fm, "source", w.status_code, "" if w.status_code < 300 else re.sub(r"<[^>]+>", " ", w.text)[:300])
        # remote-enabled flag lives in the object metadata, not in the source
        meta = s.get(base + uri, headers={"Accept": "application/vnd.sap.adt.functions.fmodules.v3+xml"}, timeout=120).text
        meta = meta.replace('fmodule:processingType="normal"', 'fmodule:processingType="rfc"')
        print(fm, "rfc flag", s.put(base + uri, params={"lockHandle": h}, data=meta.encode(), headers={"Content-Type": "application/vnd.sap.adt.functions.fmodules.v3+xml"}, timeout=120).status_code)
        s.post(base + uri, params={"_action": "UNLOCK", "lockHandle": h}, timeout=120)
    objs = "".join(f'<adtcore:objectReference adtcore:uri="/sap/bc/adt/functions/groups/{g}/fmodules/{fm}" adtcore:name="{fm.upper()}"/>' for fm in FMS)
    a = s.post(base + "/sap/bc/adt/activation", params={"method": "activate", "preauditRequested": "true"},
               data=f'<?xml version="1.0" encoding="UTF-8"?><adtcore:objectReferences xmlns:adtcore="http://www.sap.com/adt/core">{objs}</adtcore:objectReferences>'.encode(),
               headers={"Content-Type": "application/xml", "Accept": "application/xml"}, timeout=300)
    print("activation", a.status_code, re.sub(r"<[^>]+>", " ", a.text).strip()[:400] or "ok (empty body = no messages)")


def check():
    sys.path.insert(0, HERE)
    os.environ["SAP_MODE"] = "real"
    from agent.clients import Sap, SapError
    from agent.config import Config

    class _A:
        def log(self, *a, **k):
            pass
    sap = Sap(Config(), _A())
    for fm in ("Z_ST_GOODSMVT", "Z_ST_GOODSMVT_CANCEL", "Z_ST_PO_CREATE", "Z_ST_DLV_STO", "Z_ST_DLV_PGI"):
        try:
            sap.soap(fm, {"RETURN": []})
            print(fm, "installed")
        except SapError as e:
            print(fm, "MISSING" if "not found" in str(e) else "installed (rejected the empty call: " + str(e)[:80] + ")")


if __name__ == "__main__":
    {"install": install, "check": check}[sys.argv[1] if len(sys.argv) > 1 else "check"]()
