"""The set of connectors the agent runs with, built from an Orchestrator and environment variables, with the console and MCP views on top:
capability matrix with masked request/response samples, live health, and read-only test calls.

Environment (all optional, defaults point at the local mocks):
  SUPPLIER_CATALOG_URL / SUPPLIER_CATALOG_APIKEY   distributor catalog (default http://127.0.0.1:8703, mock key)
  MAXIMO_WEBHOOK_SECRET                            HMAC secret of the work-order webhook (the lab mock secret applies only while Maximo is the mock;
                                                   otherwise unset means the webhook refuses every event with 503)
  NOTIFY_GRAPH_URL / GRAPH_DRAFTS_TOKEN            create email drafts in a Graph mailbox Drafts folder (default: local drafts only)"""
import os
import threading

from .base import ConnectorError
from .masking import mask
from .maximo import MaximoRestConnector
from .mocks.maximo_events import MOCK_SECRET
from .notifications import NotificationConnector
from .sap import SapODataConnector, SapRfcConnector
from .scan_queue import ScanQueue, default_path
from .supplier import SupplierCatalogConnector
from .webhook import WorkOrderWebhook

MAX_RESPONSE_CHARS = 20000


class ConnectorRegistry:
    def __init__(self, connectors, queue, webhook):
        self._by_name = {c.name: c for c in connectors}
        self.queue, self.webhook = queue, webhook

    def names(self):
        return list(self._by_name)

    def get(self, name):
        if name not in self._by_name:
            raise ConnectorError("CONNECTOR", "CONNECTOR", "UNKNOWN_CONNECTOR", f"No connector named {name!r}", status=404)
        return self._by_name[name]

    def describe(self):
        """Capability matrix with request/response samples, credentials masked."""
        out = []
        for c in self._by_name.values():
            caps = c.capabilities()
            samples = {op["name"]: mask(c.sample(op["name"])) for ops in caps.values() for op in ops}
            out.append({"name": c.name, "system": c.system, "auth_mode": c.auth_mode, "description": c.description, "capabilities": caps, "samples": samples, "problems": c.validate()})
        return out

    def health_all(self):
        results = {}

        def check(c):
            results[c.name] = mask(c.health().as_dict())
        threads = [threading.Thread(target=check, args=(c,)) for c in self._by_name.values()]
        for t in threads:
            t.start()
        for t in threads:
            t.join()
        return {name: results[name] for name in self._by_name}

    def test_call(self, name, operation, params=None):
        """Run one READ operation. Anything else is refused here, whatever the caller passes."""
        c = self.get(name)
        op = c.operation(operation)
        if op.group != "reads":
            raise ConnectorError(c.system, "CONNECTOR", "READ_ONLY", f"{name}.{operation} is a {op.group[:-1]}: test calls run reads only")
        base = {"ok": False, "connector": name, "operation": operation, "request": {"operation": operation, "params": mask(params or {})}}
        try:
            r = c.call(operation, params)
        except ConnectorError as e:
            return {**base, "latency_ms": None, "error": mask(e.as_dict())}
        data = mask(r.data)
        text = repr(data)
        if len(text) > MAX_RESPONSE_CHARS:
            data = {"truncated": True, "chars": len(text), "preview": text[:MAX_RESPONSE_CHARS]}
        return {**base, "ok": True, "latency_ms": r.latency_ms, "response": data}


def build(orch, env=None):
    env = os.environ if env is None else env
    queue = ScanQueue(default_path(orch.cfg.runtime_dir))
    maximo = MaximoRestConnector(orch.maximo)
    # The public mock secret is only ever valid against the mock Maximo; against a real one an unset secret means the webhook refuses everything.
    secret = env.get("MAXIMO_WEBHOOK_SECRET") or (MOCK_SECRET if orch.cfg.mode("maximo") == "mock" else None)
    webhook = WorkOrderWebhook(queue, secret, maximo=maximo)
    graph = env.get("NOTIFY_GRAPH_URL")
    notify = NotificationConnector(orch.cfg.profile, os.path.join(orch.cfg.runtime_dir, "notification_drafts"), proposal_lookup=lambda pid: orch.store.load().get(pid),
                                   graph_url=graph, graph_token=(env.get("GRAPH_DRAFTS_TOKEN") or "graph-mock-token") if graph else None)
    supplier = SupplierCatalogConnector(env.get("SUPPLIER_CATALOG_URL") or "http://127.0.0.1:8703", env.get("SUPPLIER_CATALOG_APIKEY") or "catalog-mock-key")
    return ConnectorRegistry([SapODataConnector(orch.sap), SapRfcConnector(orch.sap), maximo, supplier, webhook, notify], queue, webhook)
