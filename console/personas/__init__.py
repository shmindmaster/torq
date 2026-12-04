"""JSON API for the persona workspaces. The product UI (a separate Next.js app) calls these routes; this module renders nothing.

  GET  /api/personas                                         people with a workspace, their role and the screen they use
  GET  /api/personas/planner[?person=&days=7]                work orders with material readiness per reserved part (Dana Whitfield)
  GET  /api/personas/approver[?person=]                      approval queue and the headline counts (Marcus Bell)
  POST /api/personas/approver/<proposal>/decide              {person, decision: approve|approve_with_comment|reject, comment}
  GET  /api/personas/storeroom[?person=]                     pick list, delivery documents, inbound receipts (Luis Ortega)
  POST /api/personas/storeroom/<proposal>/confirm            {person}  confirm picked and shipped (only while the step is pending)
  GET  /api/personas/steward[?person=]                       duplicate clusters, merged history, material requests (Tom Brennan)
  GET  /api/personas/steward/cluster/<cluster>[?survivor=]   side-by-side comparison and the merge plan for the chosen survivor
  POST /api/personas/steward/merge                           {cluster, survivor, person, note}  send the merge for approval
  POST /api/personas/steward/check                           {description, manufacturer, mpn, unspsc}  create gate, read-only
  POST /api/personas/steward/request                         {description, manufacturer, mpn, unspsc, person}  submit a material request
  GET  /api/personas/controller[?person=&period=mtd|last30|all]   valuation per executed move, value released and avoided (Elaine Cho)

`person` is a name, id or first name from data/customer_profile.json; each route defaults to the person in that role. Errors are {"error": ...} with
HTTP 400 (the console's AgentError mapping). handle() answers True when it served the request."""
import os
import re
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))
from agent.personas import approver, common, controller, planner, steward, storeroom  # noqa: E402
from agent.orchestrator import AgentError  # noqa: E402

PREFIX = "/api/personas"
ROLE_DEFAULT = {"planner": "maintenance_planner", "approver": "maintenance_manager", "storeroom": "storeroom_lead", "steward": "master_data_steward", "controller": "plant_controller"}


def _who(orch, name, q, body=None):
    """The acting person: body.person, else ?person=, else whoever holds the workspace's role."""
    ref = (body or {}).get("person")
    if ref is None:
        ref = q.get("person")
    return common.default_person(orch.cfg.profile, ROLE_DEFAULT[name])["name"] if ref in (None, "") else ref


def _int(q, key, default):
    try:
        return int(q.get(key, default))
    except ValueError:
        raise AgentError(f"{key} must be a whole number")


def get(orch, path, q):
    """Payload for a GET route, or None when the path is not one of ours."""
    if path == PREFIX:
        return {"personas": common.personas(orch.cfg.profile)}
    if path == PREFIX + "/planner":
        return planner.workspace(orch, _who(orch, "planner", q), _int(q, "days", 7))
    if path == PREFIX + "/approver":
        return approver.queue(orch, _who(orch, "approver", q))
    if path == PREFIX + "/storeroom":
        return storeroom.workspace(orch, _who(orch, "storeroom", q))
    if path == PREFIX + "/steward":
        return steward.workbench(orch, _who(orch, "steward", q))
    m = re.match(r"^" + PREFIX + r"/steward/cluster/([\w-]+)$", path)
    if m:
        return steward.cluster_detail(orch, m.group(1), q.get("survivor") or None)
    if path == PREFIX + "/controller":
        return controller.view(orch, _who(orch, "controller", q), q.get("period", "mtd"))
    return None


def post(orch, path, read_body_raw):
    """Result of a POST route, or None when the path is not one of ours. The body is read only for a route that exists, so an unknown path leaves it
    for the console's own routes. The body must be a JSON object: a list, string or number is a 400."""
    def read_body():
        body = read_body_raw()
        if not isinstance(body, dict):
            raise AgentError("Request body must be a JSON object")
        return body
    m = re.match(r"^" + PREFIX + r"/approver/([\w-]+)/decide$", path)
    if m:
        body = read_body()
        return approver.decide(orch, m.group(1), _who(orch, "approver", {}, body), body.get("decision"), body.get("comment"))
    m = re.match(r"^" + PREFIX + r"/storeroom/([\w-]+)/confirm$", path)
    if m:
        return storeroom.confirm(orch, m.group(1), _who(orch, "storeroom", {}, read_body()))
    if path == PREFIX + "/steward/merge":
        body = read_body()
        return steward.submit_merge(orch, body.get("cluster"), body.get("survivor"), _who(orch, "steward", {}, body), body.get("note"))
    if path == PREFIX + "/steward/check":
        return steward.check_material(orch, read_body())
    if path == PREFIX + "/steward/request":
        body = read_body()
        who = body.get("person")
        return steward.request_material(orch, body, common.default_person(orch.cfg.profile, "reliability_engineer")["name"] if who is None else who)
    return None


def handle(h, orch, method, path, q):
    """Serve one of the routes above on the console handler `h` (jsend and body come from console/server.py). Returns True when answered."""
    if not path.startswith(PREFIX):
        return False
    out = get(orch, path, q) if method == "GET" else post(orch, path, h.body)
    if out is None:
        return False
    h.jsend(200, out)
    return True
