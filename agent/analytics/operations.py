"""Names an audited `http` event by what it called, so latency and error rate can be grouped by operation: the function module for SOAP-RFC
(BAPI_PO_CREATE1), service and entity for OData, object structure for Maximo REST. The audit already records `ms` and `status` for every call, so no
client wrapper is needed."""
import re

_SOAP_FN = re.compile(r"<(?:[\w.-]+:)?Body\s*>\s*<(?:[\w.-]+:)?([\w/]+)")
_BAPI_ERROR = re.compile(r"<TYPE>\s*([EAX])\s*</TYPE>")
_ODATA = re.compile(r"^/sap/opu/odata/sap/([\w]+)/?([^?/]*)")
_MAXIMO = re.compile(r"^/maximo/api/os/([\w]+)")


def _soap_function(request):
    m = _SOAP_FN.search(request) if isinstance(request, str) else None
    return m.group(1) if m else "SOAP-RFC (unparsed)"


def classify(ev):
    """{system, protocol, operation, error, error_kind} for one audit `http` event."""
    path = (ev.get("path") or "").split("?")[0]
    method = (ev.get("method") or "GET").upper()
    status = int(ev.get("status") or 0)
    out = {"system": ev.get("system") or "?", "protocol": "HTTP", "operation": f"{method} {path}", "error": False, "error_kind": ""}
    if path.startswith("/sap/bc/soap/rfc"):
        out.update(protocol="SOAP-RFC", operation=_soap_function(ev.get("request")))
    elif path.startswith("/sap/opu/odata/"):
        m = _ODATA.match(path)
        if m:
            service, entity = m.group(1), re.sub(r"\(.*$", "", m.group(2))
            out.update(protocol="OData", operation=f"{method} {service}/{entity}" if entity else f"{method} {service} (CSRF fetch)")
    elif path.startswith("/maximo/"):
        m = _MAXIMO.match(path)
        out.update(protocol="REST", operation=f"{method} {m.group(1)}" if m else out["operation"])
    if status >= 400:
        out.update(error=True, error_kind=f"HTTP {status}")
    elif out["protocol"] == "SOAP-RFC" and _BAPI_ERROR.search(ev.get("response") or ""):
        out.update(error=True, error_kind="BAPI RETURN E")
    return out
