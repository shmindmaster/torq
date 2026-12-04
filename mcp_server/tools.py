"""Tools of the Torq MCP server. Six read tools and one gated write, request_scan, which only appends a request to the scan queue.
There is deliberately no tool that approves, rejects, executes, posts or reverses anything: those stay with a person in the console.

Every tool returns plain data (dict); the protocol layer wraps it. A ToolError becomes an MCP tool result with isError true."""
import hashlib

from agent.orchestrator import AgentError
from connectors.masking import mask
from connectors.registry import ConnectorRegistry
from connectors.scan_queue import ScanQueue, clean_items

MAX_MATCHES = 10
CLOSED = ("executed", "rejected", "compensated")


class ToolError(Exception):
    pass


def _schema(properties, required=()):
    return {"type": "object", "properties": properties, "required": list(required), "additionalProperties": False}


class ToolBox:
    def __init__(self, orch, registry: ConnectorRegistry, read_only=False):
        self.orch, self.registry, self.read_only = orch, registry, read_only
        self._tools = {
            "list_proposals": (self.list_proposals, "List proposals (transfers, requisitions, merges) with status, value and risk, newest risk first. Summaries only; use get_proposal for one in full.",
                               _schema({"status": {"type": "string", "description": "filter, e.g. proposed, approved, executed, rejected"}, "type": {"type": "string", "description": "transfer, requisition, duplicate_item, ..."},
                                        "limit": {"type": "integer", "minimum": 1, "maximum": 200, "default": 50}}), True),
            "get_proposal": (self.get_proposal, "One proposal in full: reasons, evidence, approval requirements, planned SAP and Maximo documents, decisions and execution state.",
                             _schema({"proposal_id": {"type": "string", "description": "e.g. P-1A2B3C4D"}}, ["proposal_id"]), True),
            "material_lookup": (self.material_lookup, "Find items by text (item number, description, manufacturer, part number) and show Maximo balances per storeroom, SAP unrestricted stock and open proposals.",
                                _schema({"query": {"type": "string", "description": "words to match, e.g. '6205 SKF'"}}, ["query"]), True),
            "execution_trace": (self.execution_trace, "What happened when a proposal ran: each step with system, document numbers and quantities before and after, reconciliation, and the audit events.",
                                _schema({"proposal_id": {"type": "string"}, "include_http": {"type": "boolean", "default": False, "description": "also return the HTTP-level audit rows (credentials masked)"}}, ["proposal_id"]), True),
            "value_summary": (self.value_summary, "Value record: executed and reconciled outcomes next to what was recommended, in four categories.", _schema({}), True),
            "connection_health": (self.connection_health, "Live health of every connector (SAP OData, SAP RFC, Maximo REST, supplier catalog, webhook, notifications) with latency and the last structured error.", _schema({}), True),
            "request_scan": (self.request_scan, "Queue a targeted scan for the given item numbers. This ONLY appends a request to the scan queue: nothing is scanned, approved or executed until a person runs the queue in the console. Requires confirm=true.",
                             _schema({"items": {"type": "array", "items": {"type": "string"}, "minItems": 1, "maxItems": 50, "description": "item numbers to scan"},
                                      "reason": {"type": "string", "description": "why the scan is wanted (recorded in the audit)"},
                                      "confirm": {"type": "boolean", "description": "must be true: acknowledges this queues a scan request"}}, ["items", "reason", "confirm"]), False),
        }
        if read_only:
            del self._tools["request_scan"]

    def definitions(self):
        out = []
        for name, (_, desc, schema, read_only) in self._tools.items():
            ann = {"readOnlyHint": read_only, "openWorldHint": False}
            if not read_only:
                ann.update(destructiveHint=False, idempotentHint=True)
            out.append({"name": name, "title": name.replace("_", " ").capitalize(), "description": desc, "inputSchema": schema, "annotations": ann})
        return out

    def has(self, name):
        return name in self._tools

    def call(self, name, args, client="unknown"):
        fn = self._tools[name][0]
        try:
            return mask(fn(client=client, **args) if name == "request_scan" else fn(**args))
        except AgentError as e:
            raise ToolError(str(e))
        except TypeError as e:
            raise ToolError(f"Bad arguments for {name}: {e}")

    # ---------------------------------------------------------------- reads
    def list_proposals(self, status=None, type=None, limit=50):  # noqa: A002
        data = self.orch.proposals()
        rows = [p for p in data["proposals"] if (not status or p["status"] == status) and (not type or p["type"] == type)]
        keys = ("id", "type", "scope", "item", "description", "qty", "uom", "value", "status", "criticality", "actionable", "created_at")
        out = [{**{k: p.get(k) for k in keys}, "risk_level": (p.get("risk") or {}).get("level"), "approval_required": (p.get("approval") or {}).get("required"),
                "auto_approvable": (p.get("approval") or {}).get("auto_approvable")} for p in rows[:max(1, min(int(limit), 200))]]
        return {"proposals": out, "matched": len(rows), "counts": data["counts"]}

    def get_proposal(self, proposal_id):
        return {"proposal": self.orch.with_chain(self.orch.get(proposal_id))}

    def material_lookup(self, query):
        tokens = [t for t in str(query).lower().split() if t]
        if not tokens:
            raise ToolError("query is empty")
        found = []
        for it in sorted(self.orch.maximo.query("mxapiitem", page_size=200), key=lambda r: r["itemnum"]):
            mfr = (it.get("itemmfr") or [{}])[0]
            hay = " ".join([it["itemnum"], it.get("description", ""), mfr.get("manufacturer", ""), mfr.get("modelnum", "")]).lower()
            if all(t in hay for t in tokens):
                found.append((it, mfr))
        stored = list(self.orch.store.load().values())
        matches = []
        for it, mfr in found[:MAX_MATCHES]:
            item = it["itemnum"]
            inv = self.orch.maximo.query("mxapiinventory", where=f'itemnum="{item}"', page_size=50)
            sap = self.orch.sap.stock(self.orch.cfg.material(item))
            matches.append({"itemnum": item, "description": it.get("description"), "status": it.get("status"), "manufacturer": mfr.get("manufacturer"), "mpn": mfr.get("modelnum"),
                            "maximo_balances": [{"site": r["siteid"], "storeroom": r["location"], "on_hand": r.get("curbaltotal"), "reserved": r.get("reservedqty"), "available": r.get("avblbalance"),
                                                 "in_transit": r.get("intransitqty"), "min": r.get("minlevel"), "max": r.get("maxlevel")} for r in inv],
                            "sap_stock": [{"plant": r["Plant"], "sloc": r["StorageLocation"], "unrestricted": float(r["MatlWrhsStkQtyInMatBaseUnit"])} for r in sap],
                            "open_proposals": [p["id"] for p in stored if p.get("item") == item and p.get("status") not in CLOSED]})
        return {"query": query, "matches": matches, "more_matches_not_shown": max(0, len(found) - MAX_MATCHES)}

    def execution_trace(self, proposal_id, include_http=False):
        p = self.orch.get(proposal_id)
        ex = p.get("execution") or {}
        rows = self.orch.audit.read(100000, proposal=proposal_id)
        if not include_http:
            rows = [r for r in rows if r.get("event") != "http"]
        rows = [r if include_http else {k: v for k, v in r.items() if k not in ("request", "response")} for r in rows]
        return {"proposal_id": proposal_id, "type": p["type"], "item": p["item"], "status": p["status"], "dry_run": ex.get("dry_run"), "attempt": ex.get("attempt"),
                "started_at": ex.get("started_at"), "finished_at": ex.get("finished_at"), "steps": ex.get("steps", []), "reconcile": ex.get("reconcile"), "decisions": p.get("decisions", []),
                "chain": self.orch.chain(p), "audit": rows[-200:]}

    def value_summary(self):
        return self.orch.value()

    def connection_health(self):
        return {"connectors": [{"name": n, **h} for n, h in self.registry.health_all().items()]}

    # ---------------------------------------------------------------- the one gated write
    def request_scan(self, items, reason, confirm=False, client="unknown"):
        if confirm is not True:
            raise ToolError("request_scan queues a scan request and needs confirm=true")
        if not isinstance(items, list):
            raise ToolError("items must be a list of item numbers")
        try:
            clean = clean_items(items)
            key = "mcp:" + hashlib.sha256(("|".join(sorted(clean)) + "|" + str(self.orch.cfg.today)).encode()).hexdigest()[:16]
            entry = self.registry.queue.enqueue(clean, source="mcp", reason=reason, requested_by=f"mcp:{client}", dedupe_key=key, dedupe_pending_only=True)
        except (ValueError, OverflowError) as e:
            raise ToolError(str(e))
        if not entry.get("deduplicated"):
            self.orch.audit.log("scan_requested", actor=f"mcp:{client}", scan=entry["id"], items=entry["items"], reason=entry["reason"], source="mcp")
        return {"scan": entry, "note": "Queued only: nothing was scanned, approved or executed. A person runs the queue from the console (Connections page) or `python -I -m connectors.scan_queue drain`."}
