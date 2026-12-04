"""Routes of the EAM record views. Pages are server-rendered; the same records are JSON.

  GET /eam                              index of work orders, inventory, transfers and assets
  GET /eam/workorder/<wonum>[?site=]    /eam/inventory/<item>    /eam/invuse/<invusenum>    /eam/asset/<tag>[?site=]
  GET /api/eam/workorder/<wonum>[?site=]  /api/eam/inventory/<item>  /api/eam/invuse/<invusenum>  /api/eam/asset/<tag>[?site=]   the record as JSON
  GET /api/eam/links/<proposal-id>      deep links from a proposal or execution to its records and mission control"""
import re
from urllib.parse import unquote

from .. import shell
from . import deeplinks, records, render
from .source import EamSource

KINDS = {"workorder": (records.work_order, render.work_order, True), "inventory": (records.inventory, render.inventory, False),
         "invuse": (records.invuse, render.invuse, False), "asset": (records.asset, render.asset, True)}
ROUTE = re.compile(r"^/(api/)?eam/(workorder|inventory|invuse|asset)/([^/]+)$")
LINKS = re.compile(r"^/api/eam/links/([\w-]+)$")


def _page(h, o, status, title, body, active="/eam"):
    h.send(status, shell.page(title, active, body, "", render.CSS, shell.mode_pill(o)), "text/html; charset=utf-8")


def handle(h, o, method, path, q):
    if method != "GET":
        return False
    m = LINKS.match(path)
    if m:
        r = deeplinks.links(o, m.group(1))
        h.jsend(200 if r else 404, r or {"error": f"Unknown proposal {m.group(1)}"})
        return True
    if path == "/eam":
        eam = EamSource(o)
        profile = o.cfg.profile
        title, body = render.index(sorted(eam.work_orders(), key=lambda w: w["wonum"]), sorted(eam.items(), key=lambda i: i["itemnum"]), eam.invuses(),
                                   [{"tag": t, **a} for t, a in profile.assets.items()])
        _page(h, o, 200, title, body)
        return True
    m = ROUTE.match(path)
    if not m:
        return False
    api, kind, ident = bool(m.group(1)), m.group(2), unquote(m.group(3))
    build, draw, takes_site = KINDS[kind]
    try:
        rec = build(EamSource(o), ident, q.get("site")) if takes_site else build(EamSource(o), ident)
    except ValueError:
        rec = None
    if api:
        h.jsend(200 if rec else 404, rec or {"error": f"No {kind} {ident}"})
    elif rec:
        title, body = draw(rec)
        _page(h, o, 200, title, body)
    else:
        title, body = render.not_found(kind, ident)
        _page(h, o, 404, title, body)
    return True
