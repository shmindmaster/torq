"""HTTP routes for the workflow builder, called by console/server.py before its own routing.

  GET  /workflows                      the console page (visual graph, inspector, JSON editor, Simulate and Replay)
  GET  /api/workflows                  list with validity
  GET  /api/workflows/meta             editor vocabulary: node types, conditions, actions, roles, the active policy
  GET  /api/workflows/<id>             workflow + validation + layout
  POST /api/workflows/validate         {workflow}  -> validation + layout (live editor)
  POST /api/workflows/simulate         {workflow_id|workflow, scope: workflow|library, source: live|store, policy, approvals, fail_nodes}
  POST /api/workflows/replay           {workflow, policy, source, approvals}  before/after diff of stored proposals
  POST /api/workflows/save             {workflow}  validated, then written to config/workflows/<id>.json (audited)

Simulate and replay are read-only: they read the mocks (or the real systems, reads only) and the proposal store, and write nothing but the audit log's read records."""
import re

from ..analysis import analyze
from . import catalog, layout, model, simulator, validator

PAGE_PATH = "/workflows"
ITEM = re.compile(r"^/api/workflows/([^/]+)$")


class Service:
    def __init__(self, orch, store=None):
        self.orch = orch
        self.roles = {p["role"] for p in orch.cfg.profile.people}
        self.store = store or model.WorkflowStore(roles=self.roles)

    # ---- inputs
    def proposals(self, source):
        stored = self.orch.store.load()
        source = source or ("store" if stored else "live")
        if source == "store":
            return source, [stored[k] for k in sorted(stored)]
        if source == "live":
            with self.orch.lock:
                return source, analyze(self.orch.snapshot(), self.orch.cfg)["proposals"]
        raise model.WorkflowError(f"source must be 'live' or 'store' (got {source!r})")

    def resolve(self, body):
        """The workflow a request refers to: an inline (possibly unsaved) workflow, a saved one by id, or None."""
        wf = body.get("workflow")
        if wf is not None:
            result = validator.validate(wf, self.roles)
            if not result["valid"]:
                raise model.WorkflowError("The workflow has errors: " + "; ".join(f"{e['code']} ({e.get('node')})" for e in result["errors"]))
            return wf
        return self.store.get(body["workflow_id"]) if body.get("workflow_id") else None

    # ---- views
    def listing(self):
        rows = []
        for w in self.store.all():
            v = validator.validate(w, self.roles)
            rows.append({"id": w["id"], "name": w.get("name"), "description": w.get("description"), "priority": w.get("priority", 100), "applies_to": w.get("applies_to"),
                         "nodes": len(w["nodes"]), "edges": len(w["edges"]),
                         "actions": [{"action": n["action"], "system": catalog.ACTIONS[n["action"]]["system"]} for n in w["nodes"] if n["type"] == "action"],
                         "valid": v["valid"], "errors": len(v["errors"]), "warnings": len(v["warnings"])})
        return {"workflows": rows, "store_count": len(self.orch.store.load()), "skipped": list(self.store.problems)}

    def detail(self, workflow):
        return {"workflow": workflow, "validation": validator.validate(workflow, self.roles), "layout": self.layout(workflow)}

    @staticmethod
    def layout(workflow):
        try:
            return layout.layout(workflow)
        except (KeyError, TypeError, AttributeError):
            return None  # malformed JSON mid-edit: the validation says what is wrong

    def meta(self):
        return {"node_types": list(catalog.NODE_TYPES), "conditions": catalog.CONDITIONS, "triggers": catalog.TRIGGER_KINDS, "detects": catalog.DETECT_RULES,
                "gates": {k: {"description": d, "policy": k in catalog.POLICY_GATE_KINDS} for k, d in catalog.GATE_KINDS.items()},
                "actions": catalog.ACTIONS, "templates": catalog.NOTIFY_TEMPLATES, "roles": sorted(self.roles), "approval_modes": list(simulator.APPROVAL_MODES),
                "policy": self.orch.cfg.policy, "store_count": len(self.orch.store.load()),
                "people": {p["role"]: p["name"] for p in self.orch.cfg.profile.people}, "template_status": catalog.NOTIFY_STATUS}

    def simulate(self, body):
        wf = self.resolve(body)
        source, props = self.proposals(body.get("source"))
        library = self.store.all()
        flows = [wf] if wf is not None and body.get("scope") != "library" else (model.order([w for w in library if wf is None or w["id"] != wf["id"]] + ([wf] if wf else [])))
        policy = simulator.effective_policy(self.orch.cfg.policy, body.get("policy"))
        out = simulator.simulate(flows, props, policy, self.orch.cfg.profile, body.get("approvals", "approve"), body.get("fail_nodes") or [])
        return {**out, "workflow": wf["id"] if wf else None, "source": source, "caveats": simulator.BASE_CAVEATS + simulator.override_caveats(body.get("policy"))}

    def replay(self, body):
        edited = self.resolve(body)
        source, props = self.proposals(body.get("source"))
        out = simulator.replay(self.store.all(), edited, props, self.orch.cfg.policy, body.get("policy"), self.orch.cfg.profile, body.get("approvals", "approve"))
        return {**out, "workflow": edited["id"] if edited else None, "source": source, "caveats": simulator.BASE_CAVEATS + simulator.override_caveats(body.get("policy"))}

    def save(self, body, who):
        wf = body.get("workflow")
        result = self.store.save(wf)
        self.orch.audit.log("workflow_saved", actor=who, workflow=wf["id"], nodes=len(wf["nodes"]), edges=len(wf["edges"]))
        return {"saved": wf["id"], "validation": result}


def _service(h, orch):
    svc = getattr(h.server, "workflow_service", None)
    if svc is None:
        svc = Service(orch, getattr(h.server, "workflow_store", None))
        h.server.workflow_service = svc
    return svc


def handle(h, orch, method, path, q):
    """Answers /workflows and /api/workflows/*; returns True when it did."""
    if path != PAGE_PATH and not path.startswith("/api/workflows"):
        return False
    svc = _service(h, orch)
    try:
        if method == "GET":
            if path == PAGE_PATH:
                from . import page
                h.send(200, page.render(), "text/html; charset=utf-8")
                return True
            if path == "/api/workflows":
                h.jsend(200, svc.listing())
                return True
            if path == "/api/workflows/meta":
                h.jsend(200, svc.meta())
                return True
            m = ITEM.match(path)
            if m:
                h.jsend(200, svc.detail(svc.store.get(m.group(1))))
                return True
        elif method == "POST" and path.startswith("/api/workflows/"):
            body = h.body()
            if not isinstance(body, dict):
                raise model.WorkflowError("The request body must be a JSON object")
            if path == "/api/workflows/validate":
                wf = body.get("workflow")
                h.jsend(200, {"validation": validator.validate(wf, svc.roles), "layout": svc.layout(wf)})
                return True
            if path == "/api/workflows/simulate":
                h.jsend(200, svc.simulate(body))
                return True
            if path == "/api/workflows/replay":
                h.jsend(200, svc.replay(body))
                return True
            if path == "/api/workflows/save":
                h.jsend(200, svc.save(body, (body.get("approver") or "console-user").strip()))
                return True
    except model.UnknownWorkflow as e:
        h.jsend(404, {"error": str(e)})
        return True
    except model.WorkflowError as e:
        h.jsend(400, {"error": str(e)})
        return True
    return False
