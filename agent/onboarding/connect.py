"""Wizard steps 1 and 2: test the SAP and Maximo connections a site would use and report what was found.

These functions never read the environment: the caller passes the credentials to use. The routes pass the configured ones (from the environment) only when
the URL is the configured SAP_BASE_URL or MAXIMO_BASE_URL, and otherwise only what the same request carried. The URL is checked by netguard first, requests
do not follow redirects, and error messages carry no remote response body and no credential."""
import time

from ..clients import MATDOC_SVC, SOAP_RFC, STOCK_SVC, MaximoError, SapError
from ..config import Config, is_loopback
from . import draft as draft_rules
from . import netguard, probe

MODES = ("mock", "real")
ODATA_SERVICES = (("API_MATERIAL_STOCK_SRV", STOCK_SVC, "Unrestricted stock by material, plant and storage location (A_MatlStkInAcctMod)"),
                  ("API_MATERIAL_DOCUMENT_SRV", MATDOC_SVC, "Material documents: 311, 309, 561 postings and cancellation (A_MaterialDocumentHeader)"))
SOAP_NAME = "SOAP RFC (/sap/bc/soap/rfc)"


def _ms(t0):
    return int((time.time() - t0) * 1000)


def _fail(system, mode, base_url, error, **extra):
    return {"system": system, "ok": False, "mode": mode, "base_url": base_url, "error": error, "services": [], **extra}


def _service(sap, name, path, protocol, note):
    """One probe. Found means the service answered at all: a 401 or 403 still proves it is active, and says the credentials are the problem."""
    t0 = time.time()
    try:
        r = sap.call("GET", path + "/" if protocol == "OData v2" else path, headers={"Accept": "application/json"})
        status = r.status_code
    except Exception as e:  # noqa: BLE001
        return {"name": name, "protocol": protocol, "path": path, "found": False, "status": None, "ms": _ms(t0), "note": probe.generic(e)}
    found = (status < 300 or status in (401, 403, 405))
    why = "A redirect is not followed" if 300 <= status < 400 else "Not active"
    return {"name": name, "protocol": protocol, "path": path, "found": found, "status": status, "ms": _ms(t0),
            "note": note if found else f"{why} (HTTP {status}): check /IWFND/MAINT_SERVICE or SICF"}


def test_sap(base_url, client, mode, runtime_dir, sap_user=None, sap_password=None, allowed_hosts=()):
    """Connect to SAP the way the agent would for `mode` and report the services found, using exactly the credentials passed (none: refused).
    `allowed_hosts` are the configured systems, whose private addresses netguard allows."""
    base_url, client, mode = str(base_url or "").strip().rstrip("/"), str(client or "100").strip(), str(mode or "").strip().lower()
    if mode not in MODES:
        return _fail("SAP", mode, base_url, f"Unknown mode '{mode}': use one of {', '.join(MODES)}.")
    if not base_url.startswith(("http://", "https://")):
        return _fail("SAP", mode, base_url, "The SAP base URL must start with http:// or https://")
    if mode == "mock" and not is_loopback(base_url):
        return _fail("SAP", mode, base_url, "Mock mode only talks to a loopback address (127.0.0.1 or localhost). Choose mode real for a remote system.")
    if not (sap_user and sap_password):
        return _fail("SAP", mode, base_url, draft_rules.SAP_MISSING, client=client)
    try:
        netguard.check(base_url, allowed_hosts)
    except netguard.TargetRefused as e:
        return _fail("SAP", mode, base_url, str(e), client=client)
    cfg = Config(sap_base=base_url, sap_client=client, sap_mode=mode, runtime_dir=runtime_dir)
    cfg.sap_user, cfg.sap_password = str(sap_user), str(sap_password)  # Config would fall back to the environment for anything not passed
    try:
        sap, _ = probe.clients(cfg)
    except SapError:
        return _fail("SAP", mode, base_url, draft_rules.SAP_MISSING, client=client)
    t0 = time.time()
    try:
        services = [_service(sap, n, p, "OData v2", note) for n, p, note in ODATA_SERVICES]
        services.append(_service(sap, SOAP_NAME, SOAP_RFC, "SOAP RFC", "Function modules and BAPIs (BAPI_PO_CREATE1, BAPI_GOODSMVT_CREATE, ...)"))
        health = sap.health()
    except Exception as e:  # noqa: BLE001
        return _fail("SAP", mode, base_url, probe.generic(e), client=client)
    ok = bool(health.get("healthy")) and any(s["found"] and s["status"] is not None and s["status"] < 400 for s in services)
    return {"system": "SAP", "ok": ok, "mode": mode, "base_url": base_url, "client": client, "latency_ms": _ms(t0), "services": services,
            "detail": health["detail"] if ok else probe.generic(health.get("detail", "")),
            "error": None if ok else probe.generic(health.get("detail", ""))}


def test_maximo(base_url, runtime_dir, apikey=None, allowed_hosts=()):
    """Connect to Maximo Manage REST with exactly the API key passed (none: refused), list the sites and storerooms it can see and count what is readable."""
    base_url = str(base_url or "").strip().rstrip("/")
    mode = "mock" if is_loopback(base_url) else "real"
    if not base_url.startswith(("http://", "https://")):
        return _fail("Maximo", mode, base_url, "The Maximo base URL must start with http:// or https://", sites=[], storerooms=[], counts={})
    empty = {"sites": [], "storerooms": [], "counts": {}}
    if not apikey:
        return _fail("Maximo", mode, base_url, draft_rules.MAXIMO_MISSING, **empty)
    try:
        netguard.check(base_url, allowed_hosts)
    except netguard.TargetRefused as e:
        return _fail("Maximo", mode, base_url, str(e), **empty)
    cfg = Config(maximo_base=base_url, runtime_dir=runtime_dir)
    cfg.maximo_apikey = str(apikey)  # Config would fall back to the environment for anything not passed
    try:
        _, mx = probe.clients(cfg)
    except MaximoError:
        return _fail("Maximo", mode, base_url, draft_rules.MAXIMO_MISSING, **empty)
    t0 = time.time()
    try:
        rooms = mx.query("mxapilocations", where='type="STOREROOM"', select="location,siteid,description,status")
        counts = {}
        for key, os_name in (("items", "mxapiitem"), ("inventory", "mxapiinventory"), ("work_orders", "mxapiwodetail"), ("transfers", "mxapiinvuse")):
            page = mx.call("GET", f"/maximo/api/os/{os_name}", params={"lean": 1, "oslc.pageSize": 1}).json()
            counts[key] = int((page.get("responseInfo") or {}).get("totalCount", len(page.get("member", []))))
    except MaximoError as e:
        return _fail("Maximo", mode, base_url, "The API key was rejected." if e.status in (401, 403) else probe.generic(e), **empty)
    except Exception as e:  # noqa: BLE001
        return _fail("Maximo", mode, base_url, probe.generic(e), **empty)
    storerooms = sorted(({"site": r["siteid"], "storeroom": r["location"], "description": r.get("description", ""), "status": r.get("status", "")} for r in rooms),
                        key=lambda r: (r["site"], r["storeroom"]))
    return {"system": "Maximo", "ok": True, "mode": mode, "base_url": base_url, "latency_ms": _ms(t0), "sites": sorted({r["site"] for r in storerooms}),
            "storerooms": storerooms, "counts": counts, "error": None}
