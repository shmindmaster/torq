"""Run detail trace: an execution's steps, each with the HTTP calls it made, built from the audit trail (no second log).

describe() names a call by protocol (SOAP-RFC function module, OData entity, Maximo object structure and action), extracts the SAP message class and number
(or the Maximo reason code) and the reference document (XBLNR), and keeps the request and response bodies for the raw view. mask() hides secrets
(API keys, passwords, tokens, authorization headers) to their last four characters, in JSON, headers and XML alike."""
import json
import re

SECRET_KEY = re.compile(r"pass(word|wd)?|secret|api[-_]?key|authorization|token|cookie", re.I)
SECRET_TAG = re.compile(r"<(PASSWORD|PASSWD|SECRET|TOKEN|APIKEY)>(.*?)</\1>", re.I | re.S)
SECRET_HDR = re.compile(r"((?:x-csrf-token|apikey|authorization|cookie|password)\s*[:=]\s*)([^\s,;\"']+)", re.I)


def _hide(v):
    v = str(v)
    return "****" + v[-4:] if len(v) > 4 else "****"


def mask(x):
    if isinstance(x, dict):
        return {k: (_hide(v) if SECRET_KEY.search(str(k)) and not isinstance(v, (dict, list)) else mask(v)) for k, v in x.items()}
    if isinstance(x, list):
        return [mask(v) for v in x]
    if isinstance(x, str):
        x = SECRET_TAG.sub(lambda m: f"<{m.group(1)}>{_hide(m.group(2))}</{m.group(1)}>", x)
        return SECRET_HDR.sub(lambda m: m.group(1) + _hide(m.group(2)), x)
    return x


def _text(x):
    return x if isinstance(x, str) else ("" if x is None else json.dumps(x, default=str))


def _message(system, response):
    r = _text(response)
    if system == "MAXIMO":
        m = re.search(r'"reasonCode":\s*"([^"]*)"', r)
        t = re.search(r'"message":\s*"([^"]*)"', r)
        return {"type": "E", "id": m.group(1), "number": "", "text": t.group(1) if t else ""} if m else None
    if r.lstrip().startswith("{"):
        m = re.search(r'"code":\s*"([^"/]*)/?([^"]*)"', r)
        t = re.search(r'"value":\s*"([^"]*)"', r)
        return {"type": "E", "id": m.group(1), "number": m.group(2), "text": t.group(1) if t else ""} if m else None
    items = re.findall(r"<item>(.*?)</item>", r, re.S)
    best = None
    for it in items:
        g = lambda tag: (re.search(rf"<{tag}>(.*?)</{tag}>", it, re.S) or [None, ""])[1]  # noqa: E731
        msg = {"type": g("TYPE"), "id": g("ID"), "number": g("NUMBER"), "text": g("MESSAGE")}
        if msg["type"] and (best is None or (msg["type"] in "EAW" and best["type"] not in "EAW")):
            best = msg
    if best:
        return best
    f = re.search(r"<faultstring[^>]*>(.*?)</faultstring>", r, re.S)
    return {"type": "E", "id": "FAULT", "number": "", "text": f.group(1)} if f else None


def describe(e):
    path, system, req, resp = e.get("path", ""), e.get("system"), e.get("request"), e.get("response")
    if path.startswith("/sap/bc/soap/rfc"):
        m = re.search(r"<(?:\w+:)?([A-Z][A-Z0-9_/]{3,})\b[^>]*urn:sap-com:document:sap:rfc:functions", _text(req))
        protocol, name = "SOAP-RFC", m.group(1) if m else "RFC"
    elif path.startswith("/sap/opu/odata"):
        protocol, name = "OData v2", path.split("/sap/opu/odata/sap/", 1)[-1].strip("/")
    else:
        act = (e.get("params") or {}).get("action")
        protocol, name = "Maximo REST", path.split("/maximo/api/os/", 1)[-1] + (f" {act}" if act else "")
    xb = re.search(r"<(?:REF_DOC_NO|XBLNR)>([^<]*)<", _text(req)) or re.search(r'"ReferenceDocument":\s*"([^"]*)"', _text(req))
    return {"system": system, "protocol": protocol, "name": name, "method": e.get("method"), "path": path, "status": e.get("status"), "ms": e.get("ms"),
            "xblnr": xb.group(1) if xb else None, "message": _message(system, resp),
            "request_raw": _text(mask(req)), "response_raw": _text(mask(resp))}


def build(p, rows):
    """rows: the audit events of this proposal in order. Only the latest execution attempt is traced."""
    start = max((i for i, r in enumerate(rows) if r.get("event") == "execution_started"), default=0)
    steps, buf = [], []
    for r in rows[start:]:
        if r.get("event") == "http":
            buf.append(describe(r))
        elif r.get("event") == "step":
            steps.append({**{k: r.get(k) for k in ("n", "step", "system", "action", "status", "doc", "ts", "detail", "runbook_step", "before", "after")}, "calls": buf})
            buf = []
    return {"proposal": p["id"], "item": p["item"], "type": p["type"], "runbook": (p.get("execution") or {}).get("runbook"), "attempt": (p.get("execution") or {}).get("attempt"),
            "steps": steps, "unattached": buf}
